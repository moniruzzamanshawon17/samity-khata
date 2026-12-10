from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PaymentStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"  # never approved; nothing was taken
    REFUND_DUE = "refund_due"  # the provider took the money but we could not record it
    REFUNDED = "refunded"  # the secretary refunded it (in the bKash merchant portal)


STATUS_VALUES = ", ".join(f"'{s.value}'" for s in PaymentStatus)


class PaymentIntent(Base):
    """A member paying an instalment online (bKash). The repayment is only
    recorded after the provider confirms the payment server to server."""

    __tablename__ = "payment_intents"
    __table_args__ = (
        CheckConstraint("amount_paisa > 0", name="ck_payment_intents_amount_positive"),
        CheckConstraint(f"status IN ({STATUS_VALUES})", name="ck_payment_intents_status"),
        UniqueConstraint("provider", "provider_payment_id", name="uq_payment_intents_provider_payment"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id", ondelete="RESTRICT"), index=True)
    loan_id: Mapped[int] = mapped_column(ForeignKey("loans.id", ondelete="RESTRICT"))
    amount_paisa: Mapped[int] = mapped_column(BigInteger)
    provider: Mapped[str] = mapped_column(String(20))
    provider_payment_id: Mapped[str | None] = mapped_column(String(100))
    provider_trx_id: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), server_default=PaymentStatus.PENDING.value, index=True)
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id", ondelete="RESTRICT"))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Why a paid intent needs a refund, or what the secretary noted when refunding.
    note: Mapped[str | None] = mapped_column(Text)
    refunded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
