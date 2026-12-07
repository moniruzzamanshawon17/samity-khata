"""Tenant isolation: each samity's admin and collectors only see their own samity.

Shapla (users.admin / users.staff) and Padma (padma_admin) are two separate
customers of the platform. Anything belonging to the other samity must look
as if it doesn't exist (404 or an empty list), never 403, so ids can't be probed.
"""

import pytest

from app.db.session import SessionLocal
from app.integrations.llm.base import ToolCall
from app.modules.auth.models import User
from app.modules.auth.repositories import UserRepository
from app.modules.chat.tools import ChatTools
from tests.api.conftest import PASSWORD, PASSWORD_HASH, make_member, pay_all_deposits


@pytest.fixture
async def padma(client, users) -> dict:
    r = await client.post(
        "/samities",
        json={"name": "Padma Samity", "union": "Charghat", "monthly_deposit_paisa": 50000},
        headers=users.superadmin,
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
async def padma_admin(client, padma) -> dict:
    async with SessionLocal() as session:
        session.add(
            User(name="Padma Secretary", email="padma@example.com", password_hash=PASSWORD_HASH,
                 role="admin", samity_id=padma["id"])
        )
        await session.commit()
    r = await client.post("/auth/login", json={"email": "padma@example.com", "password": PASSWORD})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def padma_member(client, padma, padma_admin) -> dict:
    r = await client.post(
        "/members",
        json={"samity_id": padma["id"], "member_no": "PMS-0001", "name": "Kulsum", "phone": "01712345699",
              "joined_on": "2025-01-01"},
        headers=padma_admin,
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_samities_list_and_get_are_scoped(client, users, samity, padma, padma_admin):
    mine = (await client.get("/samities", headers=users.admin)).json()
    assert [s["id"] for s in mine["items"]] == [samity["id"]]
    assert (await client.get(f"/samities/{padma['id']}", headers=users.admin)).status_code == 404
    assert (await client.patch(f"/samities/{padma['id']}", json={"union": "X"}, headers=users.admin)).status_code == 404

    everything = (await client.get("/samities", headers=users.superadmin)).json()
    assert everything["total"] == 2


async def test_members_are_scoped(client, users, samity, own, padma, padma_member):
    listed = (await client.get("/members", headers=users.staff)).json()
    assert [m["id"] for m in listed["items"]] == [own["id"]]
    # Asking for the other samity explicitly is a 404, not an empty page.
    assert (await client.get("/members", params={"samity_id": padma["id"]}, headers=users.admin)).status_code == 404

    pid = padma_member["id"]
    assert (await client.get(f"/members/{pid}", headers=users.admin)).status_code == 404
    assert (await client.get(f"/members/{pid}/balance", headers=users.staff)).status_code == 404
    assert (await client.patch(f"/members/{pid}", json={"name": "X"}, headers=users.admin)).status_code == 404
    assert (await client.delete(f"/members/{pid}", headers=users.admin)).status_code == 404

    body = {"samity_id": padma["id"], "member_no": "X-1", "name": "Intruder", "phone": "01712345678"}
    assert (await client.post("/members", json=body, headers=users.admin)).status_code == 404

    assert (await client.get("/members", headers=users.superadmin)).json()["total"] == 2


async def test_money_is_scoped(client, users, own, padma_member, padma_admin):
    await pay_all_deposits(client, users, own)
    pid = padma_member["id"]

    # Collectors can't post money into another samity's member.
    deposit = {"member_id": pid, "type": "deposit", "amount_paisa": 50000}
    assert (await client.post("/transactions", json=deposit, headers=users.staff)).status_code == 404
    theirs = await client.post("/transactions", json=deposit, headers=padma_admin)
    assert theirs.status_code == 201

    # ...or reverse it, or list it.
    tid = theirs.json()["id"]
    assert (await client.post(f"/transactions/{tid}/reverse", headers=users.admin)).status_code == 404
    listed = (await client.get("/transactions", headers=users.admin)).json()
    assert {t["member_id"] for t in listed["items"]} == {own["id"]}
    assert (await client.get("/transactions", params={"member_id": pid}, headers=users.admin)).status_code == 404

    # Loans: can't issue one to, or read one of, the other samity.
    loan = {"member_id": pid, "principal_paisa": 100000, "term_months": 12}
    assert (await client.post("/loans", json=loan, headers=users.admin)).status_code == 404


async def test_loans_list_and_get_are_scoped(client, users, own, padma, padma_admin):
    other = await make_member(client, users, {"id": users.samity_id}, "SSR-0099")
    await pay_all_deposits(client, users, other)
    r = await client.post("/loans", json={"member_id": other["id"], "principal_paisa": 100000, "term_months": 12},
                          headers=users.admin)
    assert r.status_code == 201, r.text
    loan_id = r.json()["id"]

    assert (await client.get("/loans", headers=padma_admin)).json()["total"] == 0
    assert (await client.get(f"/loans/{loan_id}", headers=padma_admin)).status_code == 404
    assert (await client.get(f"/loans/{loan_id}/schedule", headers=padma_admin)).status_code == 404
    assert (await client.get("/loans", headers=users.admin)).json()["total"] == 1


async def test_bylaws_are_scoped(client, users, samity, padma, padma_admin, embeddings):
    from tests.api.test_bylaws_chat import ingest

    assert (await ingest(client, users, samity)).status_code == 201
    # Padma has no bylaws of its own and sees none of Shapla's.
    assert (await client.get("/bylaws", headers=padma_admin)).json() == []
    found = (await client.get("/bylaws/search", params={"q": "late monthly deposit fine"}, headers=padma_admin)).json()
    assert found["hits"] == []
    # It also can't search Shapla's by asking for it.
    r = await client.get("/bylaws/search", params={"q": "late deposit", "samity_id": samity["id"]}, headers=padma_admin)
    assert r.status_code == 404


async def test_chat_tools_are_scoped(users, own, padma_member, embeddings):
    async with SessionLocal() as session:
        padma_secretary = await UserRepository(session).get_by_email("padma@example.com")
        assert padma_secretary is not None
        tools = ChatTools(session, padma_secretary)

        found = await tools.execute(ToolCall("find_members", {"query": "Member"}))
        assert found["members"] == []  # Shapla's "Member SSR-0001" is invisible
        balance = await tools.execute(ToolCall("get_balance", {"member_id": own["id"]}))
        assert balance.get("status") == 404
        mine = await tools.execute(ToolCall("get_member", {"member_id": padma_member["id"]}))
        assert mine["name"] == "Kulsum"


async def test_linking_a_customer_sets_their_samity(client, users, own, padma, padma_admin):
    me = (await client.get("/auth/me", headers=users.customer)).json()
    assert me["samity_id"] == users.samity_id
    # The same login can't also become a member of another samity.
    body = {"samity_id": padma["id"], "member_no": "PMS-0009", "name": "Rahima", "phone": "01712345678",
            "user_id": users.customer_id}
    assert (await client.post("/members", json=body, headers=padma_admin)).status_code == 409
