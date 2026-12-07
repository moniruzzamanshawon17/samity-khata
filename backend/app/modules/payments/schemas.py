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
