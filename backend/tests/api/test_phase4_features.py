"""Excel reports, member import, SMS reminders and online (bKash) payments."""

from datetime import date, timedelta
from io import BytesIO

from openpyxl import Workbook, load_workbook

from app.db.session import SessionLocal
from app.integrations.notify import SmsMessage, outbox
from app.integrations.payments import get_payment_provider
from app.integrations.payments.base import PaymentError
from app.main import app
from app.modules.reminders.services import ReminderService
from tests.api.conftest import make_member, months_ago, pay_all_deposits


def xlsx(rows: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# ---- reports -------------------------------------------------------------------------


async def test_khata_report(client, users, samity, own):
    await client.post("/transactions", json={"member_id": own["id"], "type": "deposit", "amount_paisa": 50_000},
                      headers=users.staff)
    r = await client.get("/reports/khata.xlsx", headers=users.admin)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "attachment" in r.headers["content-disposition"]
    wb = load_workbook(BytesIO(r.content))
    members = wb.worksheets[0]
    assert members["A2"].value == own["member_no"] and members["E2"].value == 500  # taka deposited this month
    assert wb["Entries"].max_row == 2
    assert (await client.get("/reports/khata.xlsx", headers=users.staff)).status_code == 403
    assert (await client.get("/reports/khata.xlsx", params={"month": "2026-13"}, headers=users.admin)).status_code == 422


async def test_member_statement(client, users, own, other):
    for amount in (50_000, 50_000):
        await client.post("/transactions", json={"member_id": own["id"], "type": "deposit", "amount_paisa": amount},
                          headers=users.staff)
    r = await client.get(f"/members/{own['id']}/statement.xlsx", headers=users.customer)  # own statement
    assert r.status_code == 200
    sheet = load_workbook(BytesIO(r.content))["Statement"]
    assert [sheet.cell(row=i, column=6).value for i in (2, 3)] == [500, 1000]  # running savings
    assert (await client.get(f"/members/{other['id']}/statement.xlsx", headers=users.customer)).status_code == 403


# ---- import ---------------------------------------------------------------------------------


GOOD = [
    ["member_no", "name", "phone", "joined_on", "opening_savings_taka"],
    ["IMP-001", "Amena Khatun", 1712000001, "2024-01-01", 12000],  # Excel ate the leading 0
    ["IMP-002", "Rashida Begum", "01812000002", date(2024, 3, 1), None],
]


async def test_import_dry_run_then_save(client, users, samity):
    files = {"file": ("members.xlsx", xlsx(GOOD))}
    dry = await client.post("/imports/members", files=files, data={"dry_run": "true"}, headers=users.admin)
    assert dry.status_code == 200, dry.text
    assert dry.json()["valid_rows"] == 2 and dry.json()["created"] == 0
    assert (await client.get("/members", headers=users.admin)).json()["total"] == 0  # nothing saved

    saved = await client.post("/imports/members", files=files, data={"dry_run": "false"}, headers=users.admin)
    assert saved.status_code == 200 and saved.json()["created"] == 2
    members = (await client.get("/members", params={"include": "summary"}, headers=users.admin)).json()["items"]
    by_no = {m["member_no"]: m for m in members}
    assert by_no["IMP-001"]["phone"] == "01712000001"
    assert by_no["IMP-001"]["summary"]["savings_balance_paisa"] == 1_200_000
    assert by_no["IMP-002"]["summary"]["savings_balance_paisa"] == 0

    logs = (await client.get("/audit", params={"entity": "import"}, headers=users.admin)).json()["items"]
    assert logs[0]["after"]["created"] == 2


async def test_import_reports_every_problem_and_saves_nothing(client, users, samity, own):
    rows = [
        GOOD[0],
        [own["member_no"], "Already here", "01712000003", "2024-01-01", 0],  # exists in the samity
        ["IMP-010", "", "123", "2099-01-01", "abc"],  # no name, bad phone, future date, bad money
        ["IMP-011", "Ok Person", "01712000004", "2024-01-01", 0],
        ["IMP-011", "Duplicate", "01712000005", "2024-01-01", 0],  # repeated in the file
    ]
    files = {"file": ("members.xlsx", xlsx(rows))}
    dry = (await client.post("/imports/members", files=files, data={"dry_run": "true"}, headers=users.admin)).json()
    by_row = {r["row"]: r["errors"] for r in dry["rows"]}
    assert any("already exists" in e for e in by_row[2])
    assert len(by_row[3]) >= 4
    assert by_row[4] == [] and any("repeated" in e for e in by_row[5])

    save = await client.post("/imports/members", files=files, data={"dry_run": "false"}, headers=users.admin)
    assert save.status_code == 422
    assert (await client.get("/members", headers=users.admin)).json()["total"] == 1  # still only `own`


async def test_import_rejects_bad_files(client, users, samity):
    bad = await client.post("/imports/members", files={"file": ("x.xlsx", b"not a spreadsheet")}, headers=users.admin)
    assert bad.status_code == 422
    wrong_header = xlsx([["a", "b"], [1, 2]])
    r = await client.post("/imports/members", files={"file": ("x.xlsx", wrong_header)}, headers=users.admin)
    assert r.status_code == 422 and "Missing column" in r.json()["detail"]
    template = await client.get("/imports/members/template.xlsx", headers=users.admin)
    assert template.status_code == 200 and load_workbook(BytesIO(template.content)).worksheets[0]["A1"].value == "member_no"


# ---- reminders --------------------------------------------------------------------------------


async def test_reminders_for_due_and_overdue_instalments(client, users, samity):
    member = await make_member(client, users, samity, "REM-0001", joined=months_ago(14))
    await pay_all_deposits(client, users, member)
    # Issued ~3 months ago: the first instalments are well past the grace period.
    start = (date.today() - timedelta(days=95)).isoformat()
    await client.post("/loans", json={"member_id": member["id"], "principal_paisa": 300_000, "term_months": 6,
                                     "start_on": start}, headers=users.admin)

    pending = (await client.get("/reminders", headers=users.admin)).json()
    assert [p["kind"] for p in pending] == ["instalment_overdue"]
    assert "বকেয়া" in pending[0]["body"] and pending[0]["phone"] == member["phone"]

    outbox.clear()
    first = (await client.post("/reminders/send", headers=users.admin)).json()
    again = (await client.post("/reminders/send", headers=users.admin)).json()
    assert first == {"sent": 1, "failed": 0} and again == {"sent": 0, "failed": 0}  # never twice
    assert [m.to for m in outbox if isinstance(m, SmsMessage)] == [member["phone"]]
    assert (await client.get("/reminders", headers=users.staff)).status_code == 403


async def test_reminder_due_soon_uses_today(users, samity, client):
    """Upcoming instalments get a reminder only within 3 days of the due date."""
    member = await make_member(client, users, samity, "REM-0002", joined=months_ago(14))
    await pay_all_deposits(client, users, member)
    r = await client.post("/loans", json={"member_id": member["id"], "principal_paisa": 300_000, "term_months": 6},
                          headers=users.admin)
    from app.modules.loans import bylaw_rules as rules

    first_due = rules.first_instalment_due(date.fromisoformat(r.json()["start_on"]))
    async with SessionLocal() as session:
        service = ReminderService(session)
        assert await service.pending(users.samity_id, today=first_due - timedelta(days=5)) == []
        soon = await service.pending(users.samity_id, today=first_due - timedelta(days=2))
    assert [x.kind for x in soon] == ["instalment_due"]


# ---- payments ---------------------------------------------------------------------------------


async def own_loan(client, users, samity, own) -> dict:
    await pay_all_deposits(client, users, own)
    r = await client.post("/loans", json={"member_id": own["id"], "principal_paisa": 300_000, "term_months": 6},
                          headers=users.admin)
    assert r.status_code == 201, r.text
    return r.json()


def api_path(url: str) -> str:
    return url.split("/api/v1", 1)[1]


async def checkout(client, redirect_url: str, wallet="01712345678", otp="123456", pin="12121"):
    """Walk the test checkout page like a member would; returns the last response."""
    page = api_path(redirect_url)
    assert (await client.get(page)).status_code == 200
    r = await client.post(page, data={"step": "wallet", "wallet": wallet})
    if r.status_code != 200 or "Verification code" not in r.text:
        return r
    r = await client.post(page, data={"step": "otp", "wallet": wallet, "otp": otp})
    if r.status_code != 200 or "PIN for" not in r.text:
        return r
    return await client.post(page, data={"step": "pin", "wallet": wallet, "otp": otp, "pin": pin},
                             follow_redirects=False)


async def test_online_payment_records_repayment_once(client, users, samity, own):
    loan = await own_loan(client, users, samity, own)
    started = await client.post("/payments/intents", json={"loan_id": loan["id"]}, headers=users.customer)
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["amount_paisa"] == loan["instalment_paisa"]
    assert "/payments/test-checkout/" in body["redirect_url"]

    # Wallet number -> OTP -> PIN, then the checkout sends the browser to our callback.
    done = await checkout(client, body["redirect_url"])
    assert done.status_code == 303 and "status=success" in done.headers["location"]
    callback = api_path(done.headers["location"])
    r = await client.get(callback, follow_redirects=False)
    assert r.status_code == 303 and "payment=success" in r.headers["location"]
    # A refresh of the same page must not pay twice.
    again = await client.get(callback, follow_redirects=False)
    assert "payment=success" in again.headers["location"]
    # The finished checkout page can't be used again.
    assert (await client.get(api_path(body["redirect_url"]))).status_code == 404

    intent = (await client.get(f"/payments/intents/{body['intent_id']}", headers=users.customer)).json()
    assert intent["status"] == "completed" and intent["transaction_id"] and intent["provider_trx_id"]
    repayments = (await client.get("/transactions", params={"member_id": own["id"]}, headers=users.admin)).json()
    assert [t["type"] for t in repayments["items"]].count("repayment") == 1


async def test_checkout_rejects_bad_wallet_otp_and_pin(client, users, samity, own):
    loan = await own_loan(client, users, samity, own)
    started = (await client.post("/payments/intents", json={"loan_id": loan["id"]}, headers=users.customer)).json()
    page = api_path(started["redirect_url"])

    bad_wallet = await client.post(page, data={"step": "wallet", "wallet": "12345"})
    assert bad_wallet.status_code == 200 and "11-digit wallet number" in bad_wallet.text
    bad_otp = await client.post(page, data={"step": "otp", "wallet": "01712345678", "otp": "000000"})
    assert "Wrong verification code" in bad_otp.text
    # Skipping the OTP step by posting the PIN directly doesn't work either.
    skip = await client.post(page, data={"step": "pin", "wallet": "01712345678", "pin": "12121"})
    assert "Wrong verification code" in skip.text

    pin = {"step": "pin", "wallet": "01712345678", "otp": "123456", "pin": "99999"}
    assert "2 tries left" in (await client.post(page, data=pin)).text
    assert "1 try left" in (await client.post(page, data=pin)).text
    third = await client.post(page, data=pin, follow_redirects=False)
    assert third.status_code == 303 and "status=failure" in third.headers["location"]
    r = await client.get(api_path(third.headers["location"]), follow_redirects=False)
    assert "payment=failed" in r.headers["location"]


async def test_checkout_cancel_and_insufficient_balance(client, users, samity, own):
    loan = await own_loan(client, users, samity, own)
    for form, expected in (({"action": "cancel"}, "payment=cancelled"), (None, "payment=failed")):
        started = (await client.post("/payments/intents", json={"loan_id": loan["id"]},
                                     headers=users.customer)).json()
        if form:
            done = await client.post(api_path(started["redirect_url"]), data=form, follow_redirects=False)
        else:
            done = await checkout(client, started["redirect_url"], wallet="01700000000")  # no balance
        assert done.status_code == 303
        r = await client.get(api_path(done.headers["location"]), follow_redirects=False)
        assert expected in r.headers["location"], r.headers["location"]
    items = (await client.get("/transactions", params={"member_id": own["id"]}, headers=users.admin)).json()["items"]
    assert [t for t in items if t["type"] == "repayment"] == []


async def test_callback_without_approval_does_not_pay(client, users, samity, own):
    """Faking ?status=success in the URL is not enough: execute() must confirm."""
    loan = await own_loan(client, users, samity, own)
    started = (await client.post("/payments/intents", json={"loan_id": loan["id"]}, headers=users.customer)).json()
    payment_id = started["redirect_url"].rsplit("/", 1)[1]
    r = await client.get(f"/payments/callback?intent={started['intent_id']}&paymentID={payment_id}&status=success",
                         follow_redirects=False)
    assert "payment=failed" in r.headers["location"]


async def test_payment_cancelled_or_tampered(client, users, samity, own, other):
    loan = await own_loan(client, users, samity, own)
    started = (await client.post("/payments/intents", json={"loan_id": loan["id"]}, headers=users.customer)).json()
    intent_id = started["intent_id"]
    r = await client.get(f"/payments/callback?intent={intent_id}&paymentID=FAKE-wrong&status=success",
                         follow_redirects=False)
    assert "payment=failed" in r.headers["location"]  # paymentID didn't match what we created

    # Another member can't pay (or see) this loan, and can't overpay.
    assert (await client.post("/payments/intents", json={"loan_id": loan["id"]},
                              headers=users.customer2)).status_code == 403
    too_much = await client.post("/payments/intents", json={"loan_id": loan["id"], "amount_paisa": 10_000_000},
                                 headers=users.customer)
    assert too_much.status_code == 422


class DownProvider:
    name = "fake"

    async def create(self, **_):
        raise PaymentError("down")

    async def execute(self, _):
        raise PaymentError("down")


async def test_payment_provider_down_is_503(client, users, samity, own):
    loan = await own_loan(client, users, samity, own)
    app.dependency_overrides[get_payment_provider] = lambda: DownProvider()
    try:
        r = await client.post("/payments/intents", json={"loan_id": loan["id"]}, headers=users.customer)
    finally:
        app.dependency_overrides.pop(get_payment_provider, None)
    assert r.status_code == 503
