"""The bKash client against a stubbed bKash API (no network, no credentials)."""

import json

import httpx
import pytest

from app.integrations.payments import bkash
from app.integrations.payments.bkash import BkashProvider

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def fake_bkash(monkeypatch):
    calls: list[tuple[str, dict, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        calls.append((request.url.path, dict(request.headers), body))
        path = request.url.path
        if path.endswith("/auth/grant-token"):
            return httpx.Response(200, json={"id_token": "tok-1", "expires_in": 3600, "token_type": "Bearer"})
        if path.endswith("/payment/create"):
            return httpx.Response(200, json={"paymentId": "TR0011abc", "bkashURL": "https://sandbox.example/pay",
                                             "transactionStatus": "Initiated", "statusCode": "0000"})
        if path.endswith("/payment/execute"):
            return httpx.Response(200, json={"paymentId": body["paymentId"], "trxId": "BFT123",
                                             "transactionStatus": "Completed", "amount": "1234.50"})
        return httpx.Response(404)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(bkash.httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(bkash, "_tokens", {})
    return calls


async def test_create_and_execute_use_v2_api_and_one_token(fake_bkash):
    provider = BkashProvider("https://tokenized.sandbox.bka.sh", "key", "secret", "user", "pass")
    created = await provider.create(amount_paisa=123_450, invoice="SK-1", payer_ref="7",
                                    callback_url="http://api/cb?intent=1")
    assert created.provider_payment_id == "TR0011abc"
    assert created.redirect_url == "https://sandbox.example/pay"
    verified = await provider.execute("TR0011abc")
    assert verified.completed and verified.amount_paisa == 123_450 and verified.trx_id == "BFT123"

    paths = [c[0] for c in fake_bkash]
    assert paths == ["/v2/tokenized-checkout/auth/grant-token", "/v2/tokenized-checkout/payment/create",
                     "/v2/tokenized-checkout/payment/execute"]  # token granted once (bKash allows 2/hour)
    grant, create, execute = fake_bkash
    assert grant[1]["username"] == "user" and grant[2] == {"app_key": "key", "app_secret": "secret"}
    assert create[1]["authorization"] == "tok-1" and create[1]["x-app-key"] == "key"
    assert create[2]["amount"] == "1234.50" and create[2]["currency"] == "BDT" and create[2]["intent"] == "sale"
    assert execute[2] == {"paymentId": "TR0011abc"}
