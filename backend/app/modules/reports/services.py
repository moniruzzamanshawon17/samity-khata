from datetime import date

from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, UnprocessableError
from app.modules.auth.models import User
from app.modules.auth.scope import narrow
from app.modules.loans import bylaw_rules as rules
from app.modules.loans.models import Loan
from app.modules.loans.repositories import LoanRepository
from app.modules.loans.services import position_of
from app.modules.members.models import Member
from app.modules.reports.excel import add_sheet, taka, to_bytes
from app.modules.samities.models import Samity
from app.modules.transactions.models import Transaction
from app.modules.transactions.repositories import Totals, TransactionRepository

TX_LABEL = {"deposit": "Deposit", "withdrawal": "Withdrawal", "repayment": "Loan repayment", "reversal": "Reversal"}


def parse_month(value: str | None) -> date:
    if value is None:
        return date.today().replace(day=1)
    try:
        return date.fromisoformat(f"{value}-01")
    except ValueError:
        raise UnprocessableError("month must look like 2026-07") from None


class ReportService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.transactions = TransactionRepository(session)
        self.loans = LoanRepository(session)

    async def khata(self, user: User, month_start: date, samity_id: int | None) -> tuple[str, bytes]:
        """The monthly khata: every member's position, and the month's entries."""
        samity_id = narrow(user, samity_id)
        if samity_id is None:
            raise UnprocessableError("Choose a samity: ?samity_id=")
        samity = await self.session.get(Samity, samity_id)
        if samity is None:
            raise NotFoundError("Samity not found")
        month_end = rules.add_months(month_start, 1)

        members = (
            await self.session.execute(
                select(Member).where(Member.samity_id == samity_id).order_by(Member.member_no)
            )
        ).scalars().all()
        ids = [m.id for m in members]
        totals = await self.transactions.totals_for(ids)
        loans = await self.loans.open_loans(ids)
        payments = await self.loans.payments([loan.id for loan in loans])
        loan_by_member = {loan.member_id: loan for loan in loans}
        entries = (
            await self.session.execute(
                select(Transaction, Member)
                .join(Member, Member.id == Transaction.member_id)
                .where(
                    Member.samity_id == samity_id,
                    Transaction.occurred_on >= month_start,
                    Transaction.occurred_on < month_end,
                )
                .order_by(Transaction.occurred_on, Transaction.id)
            )
        ).all()
        deposited = {m.id: 0 for m in members}
        for tx, m in entries:
            if tx.type == "deposit":
                deposited[m.id] += tx.amount_paisa

        as_of = min(date.today(), month_end)
        member_rows = []
        for m in members:
            t = totals.get(m.id, Totals(0, 0, 0))
            loan = loan_by_member.get(m.id)
            outstanding = position_of(loan, payments.get(loan.id, [])).outstanding_paisa if loan else 0
            member_rows.append(
                [
                    m.member_no, m.name, m.phone, m.status,
                    taka(deposited[m.id]), taka(t.savings),
                    rules.unpaid_deposits(m.joined_on, as_of, t.deposits, samity.monthly_deposit_paisa),
                    taka(outstanding), loan.status if loan else "",
                ]
            )

        wb = Workbook()
        label = month_start.strftime("%B %Y")
        add_sheet(
            wb, f"Members {month_start:%Y-%m}",
            ["Member no.", "Name", "Phone", "Status", f"Deposited in {label}", "Savings (total)",
             "Unpaid deposits", "Loan outstanding", "Loan status"],
            member_rows, money_columns=(5, 6, 8), first=True,
        )
        add_sheet(
            wb, "Entries",
            ["Date", "Member no.", "Name", "Type", "Amount", "Loan", "Entry id", "Reverses"],
            [
                [tx.occurred_on, m.member_no, m.name, TX_LABEL.get(tx.type, tx.type), taka(tx.amount_paisa),
                 tx.loan_id or "", tx.id, tx.reverses_id or ""]
                for tx, m in entries
            ],
            money_columns=(5,),
        )
        safe = "".join(ch if ch.isalnum() else "-" for ch in samity.name).strip("-").lower()
        return f"khata-{safe}-{month_start:%Y-%m}.xlsx", to_bytes(wb)

    async def statement(self, member: Member) -> tuple[str, bytes]:
        """One member's full statement: every entry with a running savings balance, and loans."""
        entries = (
            await self.session.execute(
                select(Transaction).where(Transaction.member_id == member.id).order_by(Transaction.occurred_on, Transaction.id)
            )
        ).scalars().all()
        by_id = {tx.id: tx for tx in entries}
        running, rows = 0, []
        for tx in entries:
            effective = by_id[tx.reverses_id].type if tx.reverses_id in by_id else tx.type
            sign = -1 if tx.type == "reversal" else 1
            if effective == "deposit":
                running += sign * tx.amount_paisa
            elif effective == "withdrawal":
                running -= sign * tx.amount_paisa
            rows.append([tx.occurred_on, TX_LABEL.get(tx.type, tx.type), taka(tx.amount_paisa),
                         tx.loan_id or "", tx.reverses_id or "", taka(running)])

        loans = (
            await self.session.execute(select(Loan).where(Loan.member_id == member.id).order_by(Loan.id))
        ).scalars().all()
        payments = await self.loans.payments([loan.id for loan in loans])
        loan_rows = []
        for loan in loans:
            pos = position_of(loan, payments.get(loan.id, []))
            loan_rows.append([loan.id, loan.start_on, taka(loan.principal_paisa), loan.term_months,
                              taka(loan.instalment_paisa), taka(pos.repaid_paisa), taka(pos.outstanding_paisa),
                              pos.status])

        wb = Workbook()
        add_sheet(wb, "Statement", ["Date", "Type", "Amount", "Loan", "Reverses entry", "Savings after"],
                  rows, money_columns=(3, 6), first=True)
        add_sheet(wb, "Loans", ["Loan", "Issued", "Principal", "Months", "Instalment", "Repaid", "Outstanding",
                                "Status"], loan_rows, money_columns=(3, 5, 6, 7))
        return f"statement-{member.member_no}-{date.today():%Y-%m-%d}.xlsx", to_bytes(wb)
