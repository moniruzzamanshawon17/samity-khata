from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import User
from app.modules.auth.scope import samity_scope
from app.modules.dashboard.schemas import (
    DashboardSummary,
    MonthCollected,
    MyAccount,
    MyMembership,
    ThisMonth,
    UnpaidMember,
)
from app.modules.loans import bylaw_rules as rules
from app.modules.loans.models import LoanStatus
from app.modules.loans.repositories import LoanRepository
from app.modules.loans.services import LoanService, position_of
from app.modules.members.models import Member, MemberStatus
from app.modules.members.repositories import MemberRepository
from app.modules.members.schemas import MemberRead
from app.modules.samities.models import Samity
from app.modules.samities.repositories import SamityRepository
from app.modules.samities.schemas import SamityRead
from app.modules.transactions.models import TransactionType
from app.modules.transactions.repositories import Totals, TransactionRepository
from app.modules.transactions.services import TransactionService

MONTHS_SHOWN = 6
UNPAID_SHOWN = 8


class DashboardService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.members = MemberRepository(session)
        self.samities = SamityRepository(session)
        self.transactions = TransactionRepository(session)
        self.loan_repo = LoanRepository(session)
        self.loans = LoanService(self.loan_repo, self.members, self.samities, self.transactions)
        self.transaction_service = TransactionService(
            self.transactions, self.members, self.loan_repo, self.samities
        )

    async def summary(self, user: User) -> DashboardSummary:
        scope = samity_scope(user)
        await self.loans.refresh_statuses()

        member_q = select(Member)
        if scope is not None:
            member_q = member_q.where(Member.samity_id == scope)
        members = (await self.session.execute(member_q.order_by(Member.id))).scalars().all()
        ids = [m.id for m in members]

        samity_rows = select(Samity)
        if scope is not None:
            samity_rows = samity_rows.where(Samity.id == scope)
        samities = {s.id: s for s in (await self.session.execute(samity_rows)).scalars().all()}

        today = date.today()
        totals = await self.transactions.totals_for(ids)
        unpaid_by_member: dict[int, int] = {}
        for m in members:
            deposit = samities[m.samity_id].monthly_deposit_paisa if m.samity_id in samities else 0
            unpaid_by_member[m.id] = rules.unpaid_deposits(
                m.joined_on, today, totals.get(m.id, Totals(0, 0, 0)).deposits, deposit
            )

        open_loans = await self.loan_repo.open_loans(ids)
        payments = await self.loan_repo.payments([loan.id for loan in open_loans])
        positions = [position_of(loan, payments.get(loan.id, [])) for loan in open_loans]
        overdue = [p for p in positions if p.status == LoanStatus.OVERDUE]

        month_start = today.replace(day=1)
        monthly = await self.transactions.monthly_net(scope, rules.add_months(month_start, -(MONTHS_SHOWN - 1)))
        months = []
        for i in range(MONTHS_SHOWN):
            key = rules.add_months(month_start, i - (MONTHS_SHOWN - 1)).strftime("%Y-%m")
            t = monthly.get(key, Totals(0, 0, 0))
            months.append(MonthCollected(month=key, collected_paisa=t.deposits + t.repayments))
        current = monthly.get(month_start.strftime("%Y-%m"), Totals(0, 0, 0))

        active = [m for m in members if m.status == MemberStatus.ACTIVE]
        unpaid = sorted(
            (m for m in active if 0 < unpaid_by_member[m.id] < rules.INACTIVE_AFTER_UNPAID_DEPOSITS),
            key=lambda m: -unpaid_by_member[m.id],
        )[:UNPAID_SHOWN]
        recent = await self.transaction_service.list(
            user, member_id=None, date_from=None, date_to=None, page=1, size=6
        )
        first_samity = samities[min(samities)] if samities else None

        return DashboardSummary(
            samity=SamityRead.model_validate(first_samity) if first_samity else None,
            members_total=len(members),
            members_active=len(active),
            members_inactive_by_bylaw=sum(
                1 for m in members if rules.member_status(unpaid_by_member[m.id]) == "inactive"
            ),
            savings_paisa=sum(t.savings for t in totals.values()),
            open_loans=len(open_loans),
            overdue_loans=len(overdue),
            outstanding_principal_paisa=sum(p.principal_outstanding_paisa for p in positions),
            overdue_due_now_paisa=sum(p.due_now_paisa for p in overdue),
            this_month=ThisMonth(
                deposits_paisa=current.deposits,
                deposits_expected_paisa=sum(
                    samities[m.samity_id].monthly_deposit_paisa for m in active if m.samity_id in samities
                ),
                members_paid=await self.transactions.payers_since(scope, month_start, TransactionType.DEPOSIT),
                members_expected=len(active),
                repayments_paisa=current.repayments,
                repayments_expected_paisa=sum(loan.instalment_paisa for loan in open_loans),
                loans_paid=await self.transactions.payers_since(scope, month_start, TransactionType.REPAYMENT),
                loans_open=len(open_loans),
            ),
            months=months,
            unpaid=[
                UnpaidMember(member_id=m.id, member_no=m.member_no, name=m.name, unpaid_deposits=unpaid_by_member[m.id])
                for m in unpaid
            ],
            recent=recent.items,
        )

    async def my_account(self, user: User) -> MyAccount:
        own = (
            await self.session.execute(select(Member).where(Member.user_id == user.id).order_by(Member.id))
        ).scalars().all()
        memberships = []
        for member in own:
            balance = await self.transaction_service.balance(member)
            loans = await self.loans.list(user, loan_status=None, member_id=member.id, page=1, size=50)
            memberships.append(MyMembership(member=MemberRead.model_validate(member), balance=balance, loans=loans.items))
        return MyAccount(memberships=memberships)

