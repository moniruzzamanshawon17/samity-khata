from dataclasses import dataclass
from typing import Protocol


class PaymentError(RuntimeError):
    """The provider refused, failed, or returned something unexpected."""


@dataclass(frozen=True)
class CreatedPayment:
    provider_payment_id: str
    redirect_url: str  # send the member's browser here to approve with their PIN


@dataclass(frozen=True)
class VerifiedPayment:
    completed: bool
    amount_paisa: int
    trx_id: str | None


class PaymentProvider(Protocol):
    name: str

    async def create(self, *, amount_paisa: int, invoice: str, payer_ref: str, callback_url: str) -> CreatedPayment:
        """Start a payment; the member approves it on the provider's page."""
        ...

    async def execute(self, provider_payment_id: str) -> VerifiedPayment:
        """Finish an approved payment and confirm, server to server, what was paid.
        Never trust the browser's redirect alone."""
        ...
