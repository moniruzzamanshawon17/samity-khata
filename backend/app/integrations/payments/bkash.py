"""bKash Tokenized Checkout (merchant API, v2).

Flow: grant token -> create payment (member is redirected to bKash, enters
wallet number, OTP and PIN) -> bKash redirects back to callbackURL with
?paymentID=..&status=success|failure|cancel -> we call execute, server to
server, and only trust what execute returns.

Endpoints and fields follow developer.bka.sh (grant-token, create-payment,
execute-payment pages). NOT VERIFIED against the live sandbox in this project:
the sandbox app key/secret and username/password come from bKash merchant
onboarding and are not public.
"""

import asyncio
import time
from decimal import Decimal

import httpx

from app.integrations.payments.base import CreatedPayment, PaymentError, PaymentState, VerifiedPayment

SANDBOX_URL = "https://tokenized.sandbox.bka.sh"
API = "/v2/tokenized-checkout"

# bKash allows only 2 grant-token calls an hour (more blocks the app for an
# hour), and the token lives 3600 s. So share one token per app key and
# renew it a little before it expires.
_tokens: dict[str, tuple[str, float]] = {}
_token_lock = asyncio.Lock()
RENEW_BEFORE_SECONDS = 300


class BkashProvider:
    name = "bkash"

    def __init__(self, base_url: str, app_key: str, app_secret: str, username: str, password: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.app_key, self.app_secret = app_key, app_secret
        self.username, self.password = username, password

    async def _token(self, client: httpx.AsyncClient) -> str:
        async with _token_lock:
            cached = _tokens.get(self.app_key)
            if cached and cached[1] > time.monotonic():
                return cached[0]
            r = await client.post(
                f"{self.base_url}{API}/auth/grant-token",
                headers={"username": self.username, "password": self.password, "Accept": "application/json"},
                json={"app_key": self.app_key, "app_secret": self.app_secret},
            )
            data = self._json(r)
            token = data.get("id_token")
            if not token:
                raise PaymentError(f"bKash token grant failed: {data.get('statusMessage') or data}")
            lifetime = int(data.get("expires_in") or 3600)
            _tokens[self.app_key] = (str(token), time.monotonic() + max(lifetime - RENEW_BEFORE_SECONDS, 60))
            return str(token)

    def _headers(self, token: str) -> dict[str, str]:
        return {"Authorization": token, "X-App-Key": self.app_key, "Accept": "application/json"}

    @staticmethod
    def _json(r: httpx.Response) -> dict:
        try:
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PaymentError(f"bKash request failed: {exc}") from exc

    async def _post(self, path: str, body: dict) -> dict:
        async with httpx.AsyncClient(timeout=30) as client:
            token = await self._token(client)
            r = await client.post(f"{self.base_url}{API}{path}", headers=self._headers(token), json=body)
        if r.status_code in (401, 403):  # token rejected: forget it so the next call grants a new one
            _tokens.pop(self.app_key, None)
        return self._json(r)

    async def create(self, *, amount_paisa: int, invoice: str, payer_ref: str, callback_url: str) -> CreatedPayment:
        data = await self._post("/payment/create", {
            "payerReference": payer_ref,
            "callbackURL": callback_url,
            "amount": f"{Decimal(amount_paisa) / 100:.2f}",
            "currency": "BDT",
            "intent": "sale",
            "merchantInvoiceNumber": invoice,
        })
        payment_id = data.get("paymentId") or data.get("paymentID")  # v2 docs: paymentId; older APIs: paymentID
        if not payment_id or not data.get("bkashURL"):
            raise PaymentError(f"bKash create failed: {data.get('statusMessage') or data}")
        return CreatedPayment(str(payment_id), str(data["bkashURL"]))

    async def execute(self, provider_payment_id: str) -> VerifiedPayment:
        data = await self._post("/payment/execute", {"paymentId": provider_payment_id})
        completed = data.get("transactionStatus") == "Completed"
        amount = round(Decimal(str(data.get("amount") or "0")) * 100)
        trx = data.get("trxId") or data.get("trxID")
        return VerifiedPayment(completed=completed, amount_paisa=int(amount), trx_id=str(trx) if trx else None)

    async def query(self, provider_payment_id: str) -> PaymentState:
        """bKash's documented fallback when execute times out. transactionStatus is
        "Completed" once executed, otherwise "Initiated"; verificationStatus
        "Complete" means the member got through the wallet/OTP/PIN steps."""
        data = await self._post("/query/payment", {"paymentId": provider_payment_id})
        amount = round(Decimal(str(data.get("amount") or "0")) * 100)
        trx = data.get("trxId") or data.get("trxID")
        if data.get("transactionStatus") == "Completed":
            return PaymentState("completed", amount, str(trx) if trx else None)
        if data.get("verificationStatus") == "Complete":
            return PaymentState("approved", amount)
        return PaymentState("pending", amount)
