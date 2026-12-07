"""Endpoints that let the frontend stop re-implementing bylaw money math:
loan preview, schedule row states, member summaries, ledger totals,
the dashboard summary and the member's own account."""

from datetime import date, timedelta

from app.modules.loans.services import row_states
from tests.api.conftest import make_member, months_ago, pay_all_deposits


async def eligible_member(client, users, samity, no="SSR-0101", joined_months_ago=8):
    member = await make_member(client, users, samity, no, joined=months_ago(joined_months_ago))
    savings = await pay_all_deposits(client, users, member)
    return member, savings


# ---- loan preview -------------------------------------------------------------------


async def test_preview_matches_what_create_issues(client, users, samity):
    member, savings = await eligible_member(client, users, samity)
    body = {"member_id": member["id"], "principal_paisa": 1_000_000, "term_months": 12}
    preview = (await client.post("/loans/preview", json=body, headers=users.admin)).json()
    assert preview["eligible"] is True and preview["problems"] == []
    assert preview["savings_paisa"] == savings
    assert preview["ceiling_paisa"] == min(3 * savings, 5_000_000)
    assert len(preview["rows"]) == 12 and preview["rows"][-1]["balance_after_paisa"] == 0

    issued = (await client.post("/loans", json=body, headers=users.admin)).json()
    schedule = (await client.get(f"/loans/{issued['id']}/schedule", headers=users.admin)).json()
    assert issued["instalment_paisa"] == preview["instalment_paisa"]
    assert schedule["total_interest_paisa"] == preview["total_interest_paisa"]
    assert [r["due_on"] for r in schedule["rows"]] == [r["due_on"] for r in preview["rows"]]


async def test_preview_lists_every_problem(client, users, samity):
    newcomer = await make_member(client, users, samity, "SSR-0102", joined=months_ago(2))
    body = {"member_id": newcomer["id"], "principal_paisa": 9_000_000, "term_months": 12}
    preview = (await client.post("/loans/preview", json=body, headers=users.staff)).json()
    assert preview["eligible"] is False
    text = " ".join(preview["problems"])
    assert "4.1a" in text and "4.1b" in text and "4.2" in text  # membership, deposits, ceiling
    # Customers can't preview loans.
    assert (await client.post("/loans/preview", json=body, headers=users.customer)).status_code == 403


# ---- schedule row states -------------------------------------------------------------


async def test_row_states_follow_the_grace_period():
    today = date(2026, 6, 30)
    due = [date(2026, 5, 10), date(2026, 6, 10), date(2026, 6, 20), date(2026, 7, 10)]
    # One instalment paid; June 10 is 20 days late (overdue), June 20 is 10 days (due, in grace).
    assert row_states([100] * 4, due, 100, closed=False, today=today) == ["paid", "overdue", "due", "upcoming"]
    # Exactly 15 days late is still within grace (Clause 5.1: more than 15 days).
    assert row_states([100], [today - timedelta(days=15)], 0, closed=False, today=today) == ["due"]
    assert row_states([100], [today - timedelta(days=16)], 0, closed=False, today=today) == ["overdue"]
    assert row_states([100, 100], due[:2], 0, closed=True, today=today) == ["paid", "paid"]


async def test_issued_schedule_has_states(client, users, samity):
    # Joined a year ago, so it had the 6 months of membership 80 days ago too.
    member, _ = await eligible_member(client, users, samity, joined_months_ago=12)
    start = (date.today() - timedelta(days=80)).isoformat()
    issued = (await client.post("/loans", json={"member_id": member["id"], "principal_paisa": 600_000,
                                               "term_months": 6, "start_on": start}, headers=users.admin)).json()
    rows = (await client.get(f"/loans/{issued['id']}/schedule", headers=users.admin)).json()["rows"]
    assert all(r["state"] in ("paid", "due", "overdue", "upcoming") for r in rows)
    assert rows[-1]["state"] == "upcoming"


# ---- member summaries ------------------------------------------------------------------


async def test_member_list_summary(client, users, samity, own):
    member, savings = await eligible_member(client, users, samity)
    await client.post("/loans", json={"member_id": member["id"], "principal_paisa": 500_000, "term_months": 6},
                      headers=users.admin)
    plain = (await client.get("/members", headers=users.staff)).json()["items"]
    assert all(m["summary"] is None for m in plain)

    items = (await client.get("/members", params={"include": "summary"}, headers=users.staff)).json()["items"]
    by_no = {m["member_no"]: m["summary"] for m in items}
    assert by_no["SSR-0101"]["savings_balance_paisa"] == savings
    assert by_no["SSR-0101"]["unpaid_deposits"] == 0
    assert by_no["SSR-0101"]["open_loan"]["principal_outstanding_paisa"] == 500_000
    assert by_no["SSR-0001"]["unpaid_deposits"] > 0 and by_no["SSR-0001"]["open_loan"] is None


# ---- ledger totals and recorded_by ----------------------------------------------------------


async def test_transaction_totals_cover_all_pages_and_reversals(client, users, own):
    for _ in range(3):
        await client.post("/transactions", json={"member_id": own["id"], "type": "deposit", "amount_paisa": 50_000},
                          headers=users.staff)
    r = await client.post("/transactions", json={"member_id": own["id"], "type": "deposit", "amount_paisa": 20_000},
                          headers=users.admin)
    await client.post(f"/transactions/{r.json()['id']}/reverse", headers=users.admin)

    page = (await client.get("/transactions", params={"size": 1}, headers=users.admin)).json()
    assert len(page["items"]) == 1
    assert page["totals"]["deposits_paisa"] == 150_000  # the reversed 200 taka nets out
    assert page["totals"]["in_paisa"] == 150_000 and page["totals"]["out_paisa"] == 0

    staff_id = (await client.get("/auth/me", headers=users.staff)).json()["id"]
    mine = (await client.get("/transactions", params={"recorded_by": staff_id}, headers=users.staff)).json()
    assert mine["total"] == 3 and {t["recorded_by"] for t in mine["items"]} == {staff_id}


# ---- dashboard and my account -----------------------------------------------------------------


async def test_dashboard_summary(client, users, samity, own):
    member, savings = await eligible_member(client, users, samity)
    summary = (await client.get("/dashboard/summary", headers=users.staff)).json()
    assert summary["samity"]["id"] == samity["id"]
    assert summary["members_total"] == 2 and summary["members_active"] == 2
    assert summary["savings_paisa"] == savings
    assert len(summary["months"]) == 6 and summary["months"][-1]["month"] == date.today().strftime("%Y-%m")
    assert summary["this_month"]["members_expected"] == 2
    assert summary["recent"] and summary["recent"][0]["member_id"] == member["id"]
    assert (await client.get("/dashboard/summary", headers=users.customer)).status_code == 403


async def test_my_account(client, users, own, other):
    await client.post("/transactions", json={"member_id": own["id"], "type": "deposit", "amount_paisa": 50_000},
                      headers=users.staff)
    mine = (await client.get("/me/account", headers=users.customer)).json()["memberships"]
    assert [m["member"]["id"] for m in mine] == [own["id"]]
    assert mine[0]["balance"]["savings_balance_paisa"] == 50_000 and mine[0]["loans"] == []
