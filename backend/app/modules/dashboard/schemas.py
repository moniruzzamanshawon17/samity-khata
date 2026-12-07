from pydantic import BaseModel, Field

from app.modules.loans.schemas import LoanRead
from app.modules.members.schemas import MemberRead
from app.modules.samities.schemas import SamityRead
from app.modules.transactions.schemas import BalanceRead, TransactionRead


class MonthCollected(BaseModel):
    month: str = Field(description="YYYY-MM")
    collected_paisa: int = Field(description="Deposits plus repayments, net of reversals")


class UnpaidMember(BaseModel):
    member_id: int
    member_no: str
    name: str
    unpaid_deposits: int


class ThisMonth(BaseModel):
    deposits_paisa: int
    deposits_expected_paisa: int
    members_paid: int
    members_expected: int
    repayments_paisa: int
    repayments_expected_paisa: int
    loans_paid: int
    loans_open: int


class DashboardSummary(BaseModel):
    """Everything the secretary's dashboard shows, computed in the database."""

    samity: SamityRead | None
    members_total: int
    members_active: int
    members_inactive_by_bylaw: int
    savings_paisa: int
    open_loans: int
    overdue_loans: int
    outstanding_principal_paisa: int
    overdue_due_now_paisa: int
    this_month: ThisMonth
    months: list[MonthCollected]
    unpaid: list[UnpaidMember]
    recent: list[TransactionRead]


class MyMembership(BaseModel):
    member: MemberRead
    balance: BalanceRead
    loans: list[LoanRead]


class MyAccount(BaseModel):
    """A member's own records, in one call (the member app's home screen)."""

    memberships: list[MyMembership]
