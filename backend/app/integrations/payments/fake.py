"""A stand-in for bKash in development, demos and tests.

create() sends the member to our own test checkout page
(app/modules/payments/test_checkout.py), which asks for a wallet number, OTP
and PIN the way bKash does. Only a payment approved there is "completed" by
execute(), so the server-to-server check works the same as with the real
provider. No real money moves.
"""

import uuid
from dataclasses import dataclass
from urllib.parse import urlencode

from app.integrations.payments.base import CreatedPayment, PaymentState, VerifiedPayment

# Test values shown on the checkout page.
TEST_OTP = "123456"
TEST_PIN = "12121"
NO_BALANCE_WALLET = "01700000000"  # always "insufficient balance"
MAX_PIN_TRIES = 3


@dataclass
class FakePayment:
    amount_paisa: int
    invoice: str
    callback_url: str
    approved: bool = False
    pin_tries: int = 0
    wallet: str | None = None
    trx_id: str | None = None  # set once executed


# In memory: a restart forgets pending test payments (they then fail safely).
_payments: dict[str, FakePayment] = {}


def get_fake_payment(payment_id: str) -> FakePayment | None:
    return _payments.get(payment_id)


def outcome_url(payment: FakePayment, payment_id: str, status: str) -> str:
    """Where the checkout page sends the browser back, like bKash does."""
    query = urlencode({"paymentID": payment_id, "status": status})
    sep = "&" if "?" in payment.callback_url else "?"
    return f"{payment.callback_url}{sep}{query}"


class FakePaymentProvider:
    name = "fake"

    def __init__(self, checkout_base: str = "http://localhost:8002/api/v1/payments/test-checkout") -> None:
        self.checkout_base = checkout_base.rstrip("/")

    async def create(self, *, amount_paisa: int, invoice: str, payer_ref: str, callback_url: str) -> CreatedPayment:
        payment_id = f"FAKE-{uuid.uuid4().hex[:12]}"
        _payments[payment_id] = FakePayment(amount_paisa, invoice, callback_url)
        return CreatedPayment(payment_id, f"{self.checkout_base}/{payment_id}")

    async def execute(self, provider_payment_id: str) -> VerifiedPayment:
        payment = _payments.get(provider_payment_id)
        if payment is None or not payment.approved or payment.trx_id:
            return VerifiedPayment(completed=False, amount_paisa=0, trx_id=None)  # bKash also refuses a re-execute
        payment.trx_id = f"TRX{uuid.uuid4().hex[:10].upper()}"
        return VerifiedPayment(completed=True, amount_paisa=payment.amount_paisa, trx_id=payment.trx_id)

    async def query(self, provider_payment_id: str) -> PaymentState:
        payment = _payments.get(provider_payment_id)
        if payment is None:
            return PaymentState("pending")
        if payment.trx_id:
            return PaymentState("completed", payment.amount_paisa, payment.trx_id)
        return PaymentState("approved" if payment.approved else "pending", payment.amount_paisa)
