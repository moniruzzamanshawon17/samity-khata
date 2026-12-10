from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PaymentIntentCreate(BaseModel):
    loan_id: int = Field(gt=0)
    amount_paisa: int | None = Field(
        default=None, gt=0, description="Defaults to what is due now, or one instalment"
    )


class PaymentIntentStarted(BaseModel):
    intent_id: int
    amount_paisa: int
    redirect_url: str = Field(description="Open this to approve the payment in bKash")


class PaymentIntentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    member_id: int
    loan_id: int
    amount_paisa: int
    provider: str
    provider_trx_id: str | None
    status: str
    transaction_id: int | None
    created_at: datetime
    completed_at: datetime | None
    note: str | None = None


class PaymentIntentAdminRead(PaymentIntentRead):
    member_name: str | None = None
    member_no: str | None = None
    refunded_at: datetime | None = None


class RefundRecord(BaseModel):
    note: str = Field(min_length=3, max_length=500, description="e.g. the bKash refund transaction ID")


class ReconcileSummary(BaseModel):
    checked: int
    completed: int
    expired: int
    refund_due: int
    still_pending: int
    errors: int
