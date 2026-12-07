from collections.abc import Sequence
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.core.schemas import Page
from app.modules.audit.services import audit, changed, snapshot
from app.modules.auth.models import User, UserRole
from app.modules.auth.repositories import UserRepository
from app.modules.auth.scope import ensure_in_scope, in_scope, narrow
from app.modules.loans import bylaw_rules as rules
from app.modules.loans.repositories import LoanRepository
from app.modules.loans.services import position_of
from app.modules.members.models import Member, MemberStatus
from app.modules.members.repositories import MemberRepository
from app.modules.members.schemas import MemberCreate, MemberRead, MemberSummary, MemberUpdate, OpenLoanBrief
from app.modules.samities.repositories import SamityRepository
from app.modules.transactions.repositories import Totals, TransactionRepository

MEMBER_NOT_FOUND = "Member not found"
MEMBER_NO_TAKEN = "This member number is already used in this samity"
HAS_RECORDS = (
    "Member has transactions or loans and cannot be deleted; set status to inactive instead"
)


class MemberService:
    def __init__(
        self,
        repo: MemberRepository,
        samities: SamityRepository,
        users: UserRepository,
    ) -> None:
        self.repo = repo
        self.samities = samities
        self.users = users
        # Read-only helpers for list summaries (same session).
        self.transactions = TransactionRepository(repo.session)
        self.loans = LoanRepository(repo.session)

    async def get(self, member_id: int, user: User) -> Member:
        member = await self.repo.get(member_id)
        if member is None or not in_scope(user, member.samity_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, MEMBER_NOT_FOUND)
        return member

    async def list(
        self,
        user: User,
        *,
        samity_id: int | None,
        member_status: MemberStatus | None,
        q: str | None,
        page: int,
        size: int,
        include_summary: bool = False,
    ) -> Page[MemberRead]:
        items, total = await self.repo.list(
            samity_id=narrow(user, samity_id),
            status=member_status,
            q=q,
            offset=(page - 1) * size,
            limit=size,
        )
        reads = [MemberRead.model_validate(m) for m in items]
        if include_summary:
            summaries = await self.summaries(items)
            reads = [r.model_copy(update={"summary": summaries[r.id]}) for r in reads]
        return Page(
            items=reads,
            total=total,
            page=page,
            size=size,
        )

    async def summaries(self, members: Sequence[Member]) -> dict[int, MemberSummary]:
        """Savings, deposits due and open loan for many members, in a fixed
        number of queries (not one per member)."""
        ids = [m.id for m in members]
        totals = await self.transactions.totals_for(ids)
        deposit_by_samity: dict[int, int] = {}
        for samity_id in {m.samity_id for m in members}:
            samity = await self.samities.get(samity_id)
            deposit_by_samity[samity_id] = samity.monthly_deposit_paisa if samity else 0
        loans = await self.loans.open_loans(ids)
        payments = await self.loans.payments([loan.id for loan in loans])
        loan_by_member = {loan.member_id: loan for loan in loans}

        today = date.today()
        out: dict[int, MemberSummary] = {}
        for m in members:
            t = totals.get(m.id, Totals(0, 0, 0))
            unpaid = rules.unpaid_deposits(m.joined_on, today, t.deposits, deposit_by_samity[m.samity_id])
            loan = loan_by_member.get(m.id)
            brief = None
            if loan is not None:
                pos = position_of(loan, payments.get(loan.id, []))
                brief = OpenLoanBrief(
                    id=loan.id,
                    status=pos.status,
                    principal_outstanding_paisa=pos.principal_outstanding_paisa,
                    due_now_paisa=pos.due_now_paisa,
                )
            out[m.id] = MemberSummary(
                savings_balance_paisa=t.savings,
                unpaid_deposits=unpaid,
                bylaw_status=rules.member_status(unpaid),
                open_loan=brief,
            )
        return out

    async def create(self, data: MemberCreate, user: User) -> Member:
        ensure_in_scope(user, data.samity_id, "Samity")
        if await self.samities.get(data.samity_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Samity not found")
        if data.user_id is not None:
            await self._link_user(data.user_id, data.samity_id)
        if await self.repo.get_by_member_no(data.samity_id, data.member_no) is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, MEMBER_NO_TAKEN)

        member = await self._save(Member(**data.model_dump()))
        audit(self.repo.session, actor_id=user.id, samity_id=member.samity_id, entity="member",
              entity_id=member.id, action="create", after=snapshot(member))
        return member

    async def update(self, member_id: int, data: MemberUpdate, user: User) -> Member:
        member = await self.get(member_id, user)
        before = snapshot(member)
        changes = data.model_dump(exclude_unset=True)

        new_no = changes.get("member_no")
        if new_no and new_no != member.member_no:
            if await self.repo.get_by_member_no(member.samity_id, new_no) is not None:
                raise HTTPException(status.HTTP_409_CONFLICT, MEMBER_NO_TAKEN)
        if changes.get("user_id") is not None:
            await self._link_user(changes["user_id"], member.samity_id)

        for field, value in changes.items():
            setattr(member, field, value)
        old, new = changed(before, snapshot(member))
        if new:  # added before saving, so the edit and its audit row commit together
            audit(self.repo.session, actor_id=user.id, samity_id=member.samity_id, entity="member",
                  entity_id=member.id, action="update", before=old, after=new)
        return await self._save(member)

    async def delete(self, member_id: int, user: User) -> None:
        member = await self.get(member_id, user)
        audit(self.repo.session, actor_id=user.id, samity_id=member.samity_id, entity="member",
              entity_id=member.id, action="delete", before=snapshot(member))
        try:
            await self.repo.delete(member)
        except IntegrityError:
            # Transactions and loans reference members with ON DELETE RESTRICT.
            raise HTTPException(status.HTTP_409_CONFLICT, HAS_RECORDS) from None

    async def _link_user(self, user_id: int, samity_id: int) -> None:
        """Check a customer account can be linked to a member of this samity,
        and give it that samity as its tenant. Saved with the member."""
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
        if user.role != UserRole.CUSTOMER:
            raise HTTPException(
                422,
                "Only customer accounts can be linked to a member",
            )
        if user.samity_id is not None and user.samity_id != samity_id:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This account already belongs to another samity",
            )
        user.samity_id = samity_id

    async def _save(self, member: Member) -> Member:
        try:
            return await self.repo.save(member)
        except IntegrityError:
            # Another request took the same member number at the same moment.
            raise HTTPException(status.HTTP_409_CONFLICT, MEMBER_NO_TAKEN) from None