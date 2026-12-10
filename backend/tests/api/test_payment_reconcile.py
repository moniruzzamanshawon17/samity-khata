"""Payments that never came back, refunds, and the API's security headers."""

from datetime import UTC, datetime, timedelta

import httpx

from app.db.session import SessionLocal
from app.integrations.payments.fake import FakePaymentProvider, get_fake_payment
from app.main import app
from app.modules.payments.services import PaymentService
from tests.api.test_phase4_features import api_path, checkout, own_loan


async def start(client, users, loan) -> dict:
    r = await client.post("/payments/intents", json={"loan_id": loan["id"]}, headers=users.customer)
    assert r.status_code == 201, r.text
    return r.json()


async def reconcile(users, minutes_later: int):
    async with SessionLocal() as session:
        return await PaymentService(session, FakePaymentProvider()).reconcile(
            samity_id=users.samity_id, now=datetime.now(UTC) + timedelta(minutes=minutes_later)
        )


async def intent(client, users, started) -> dict:
    return (await client.get(f"/payments/intents/{started['intent_id']}", headers=users.customer)).json()


async def repayments(client, users, member) -> list[dict]:
    items = (await client.get("/transactions", params={"member_id": member["id"]}, headers=users.admin)).json()
    return [t for t in items["items"] if t["type"] == "repayment"]


async def test_approved_but_browser_never_came_back_is_recorded(client, users, samity, own):
    loan = await own_loan(client, users, samity, own)
    started = await start(client, users, loan)
    done = await checkout(client, started["redirect_url"])  # approved with the PIN...
    assert done.status_code == 303  # ...but the browser closed before following this redirect

    too_soon = await reconcile(users, minutes_later=0)  # the normal callback still gets a chance
    assert too_soon.checked == 0
    result = await reconcile(users, minutes_later=3)
    assert (result.checked, result.completed) == (1, 1)
    assert (await intent(client, users, started))["status"] == "completed"

    # If the browser does come back later, nothing is paid twice.
    late = await client.get(api_path(done.headers["location"]), follow_redirects=False)
    assert "payment=success" in late.headers["location"]
    assert len(await repayments(client, users, own)) == 1


async def test_execute_timed_out_but_provider_took_the_money(client, users, samity, own):
    loan = await own_loan(client, users, samity, own)
    started = await start(client, users, loan)
    done = await checkout(client, started["redirect_url"])
    payment_id = started["redirect_url"].rsplit("/", 1)[1]
    await FakePaymentProvider().execute(payment_id)  # bKash executed it; our side never heard back

    result = await reconcile(users, minutes_later=3)
    assert result.completed == 1
    body = await intent(client, users, started)
    assert body["status"] == "completed" and body["provider_trx_id"]
    assert len(await repayments(client, users, own)) == 1
    assert done.status_code == 303


async def test_unapproved_payment_expires(client, users, samity, own):
    loan = await own_loan(client, users, samity, own)
    started = await start(client, users, loan)  # opened the checkout, then walked away

    assert (await reconcile(users, minutes_later=10)).still_pending == 1
    result = await reconcile(users, minutes_later=31)  # PAYMENT_EXPIRE_MINUTES = 30
    assert result.expired == 1
    assert (await intent(client, users, started))["status"] == "expired"
    assert await repayments(client, users, own) == []


async def test_amount_mismatch_needs_refund_and_admin_marks_it_refunded(client, users, samity, own, padma_admin):
    loan = await own_loan(client, users, samity, own)
    started = await start(client, users, loan)
    payment_id = started["redirect_url"].rsplit("/", 1)[1]
    fake = get_fake_payment(payment_id)
    assert fake is not None
    done = await checkout(client, started["redirect_url"])
    fake.amount_paisa += 100  # the provider took a different amount than we asked for

    r = await client.get(api_path(done.headers["location"]), follow_redirects=False)
    assert "payment=refund_due" in r.headers["location"]
    assert await repayments(client, users, own) == []  # not recorded: the secretary must refund it

    waiting = (await client.get("/payments/intents", params={"status": "refund_due"}, headers=users.admin)).json()
    assert waiting["total"] == 1
    row = waiting["items"][0]
    assert row["member_no"] == own["member_no"] and "expected" in row["note"]
    # Only this samity's admin sees it or can act on it.
    assert (await client.get("/payments/intents", headers=users.customer)).status_code == 403
    assert (await client.get("/payments/intents", headers=users.staff)).status_code == 403
    assert (await client.get("/payments/intents", headers=padma_admin)).json()["total"] == 0
    refund = f"/payments/intents/{row['id']}/refund"
    assert (await client.post(refund, json={"note": "x"}, headers=users.admin)).status_code == 422  # note too short
    assert (await client.post(refund, json={"note": "bKash refund TRX9"}, headers=padma_admin)).status_code == 404

    ok = await client.post(refund, json={"note": "bKash refund TRX9"}, headers=users.admin)
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "refunded" and ok.json()["refunded_at"] and "TRX9" in ok.json()["note"]
    again = await client.post(refund, json={"note": "bKash refund TRX9"}, headers=users.admin)
    assert again.status_code == 422
    log = (await client.get("/audit", params={"entity": "payment"}, headers=users.admin)).json()
    assert {e["action"] for e in log["items"]} >= {"refund_due", "refund"}


async def test_reconcile_endpoint_is_admin_only(client, users):
    r = await client.post("/payments/reconcile", headers=users.admin)
    assert r.status_code == 200 and r.json()["checked"] == 0
    assert (await client.post("/payments/reconcile", headers=users.staff)).status_code == 403


async def test_security_headers():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as root:
        r = await root.get("/health")
        docs = await root.get("/docs")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert r.headers["content-security-policy"].startswith("default-src 'none'")
    assert "strict-transport-security" not in r.headers  # tests run with COOKIE_SECURE=false (plain http)
    assert docs.status_code == 200 and "content-security-policy" not in docs.headers  # Swagger needs its CDN


async def test_checkout_page_has_its_own_csp(client, users, samity, own):
    loan = await own_loan(client, users, samity, own)
    started = await start(client, users, loan)
    page = await client.get(api_path(started["redirect_url"]))
    csp = page.headers["content-security-policy"]
    assert "style-src 'unsafe-inline'" in csp and "script-src" not in csp and "form-action 'self'" in csp
