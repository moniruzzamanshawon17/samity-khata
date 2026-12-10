from dataclasses import dataclass
from typing import Literal, Protocol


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


@dataclass(frozen=True)
class PaymentState:
    """What the provider says about a payment we lost track of.
    completed: executed, money taken. approved: the member approved it but we
    never executed it (their browser didn't come back). pending: neither."""

    state: Literal["completed", "approved", "pending"]
    amount_paisa: int = 0
    trx_id: str | None = None


class PaymentProvider(Protocol):
    name: str

    async def create(self, *, amount_paisa: int, invoice: str, payer_ref: str, callback_url: str) -> CreatedPayment:
        """Start a payment; the member approves it on the provider's page."""
        ...

    async def execute(self, provider_payment_id: str) -> VerifiedPayment:
        """Finish an approved payment and confirm, server to server, what was paid.
        Never trust the browser's redirect alone."""
        ...

    async def query(self, provider_payment_id: str) -> PaymentState:
        """Look a payment up, for reconciling ones that never came back."""
        ...
