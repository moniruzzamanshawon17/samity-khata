"""Request ids, readiness, the audit trail and idempotent money entries."""

import json
import logging

import httpx

from app.core.config import get_settings
from app.core.logging import JsonFormatter, request_id_var
from app.main import app


async def test_request_id_is_returned_and_echoed(client):
    r = await client.get("/auth/me")
    assert len(r.headers["x-request-id"]) == 32  # generated
    r = await client.get("/auth/me", headers={"X-Request-ID": "collector-phone-42"})
    assert r.headers["x-request-id"] == "collector-phone-42"
    # Junk (or an attempt to inject into logs) is replaced, not echoed.
    r = await client.get("/auth/me", headers={"X-Request-ID": "bad id\nINJECTED"})
    assert r.headers["x-request-id"] != "bad id\nINJECTED"


async def test_json_log_lines_carry_the_request_id():
    token = request_id_var.set("abc123")
    try:
        record = logging.LogRecord("app.test", logging.INFO, __file__, 1, "hello %s", ("world",), None)
        line = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)
    assert line["message"] == "hello world" and line["request_id"] == "abc123" and line["level"] == "INFO"


async def test_readiness_reports_a_down_dependency(monkeypatch):
    monkeypatch.setattr(get_settings(), "EMBEDDING_URL", "http://127.0.0.1:9")  # nothing listens there
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        live = await c.get("/health")
        ready = await c.get("/health/ready")
    assert live.status_code == 200
    assert ready.status_code == 503
    assert ready.json()["checks"] == {"database": "ok", "embeddings": "down"}


# ---- audit trail -----------------------------------------------------------------


async def test_member_changes_are_audited(client, users, own):
    r = await client.patch(f"/members/{own['id']}", json={"phone": "01899999999"}, headers=users.admin)
    assert r.status_code == 200

    logs = (await client.get("/audit", params={"entity": "member", "entity_id": own["id"]},
                             headers=users.admin)).json()
    actions = [log["action"] for log in logs["items"]]
    assert actions == ["update", "create"]  # newest first
    update = logs["items"][0]
    assert update["before"] == {"phone": "01712345678"} and update["after"] == {"phone": "01899999999"}
    assert update["actor_name"] == "Admin" and update["request_id"]


async def test_audit_is_admin_only_and_scoped(client, users, own):
    assert (await client.get("/audit", headers=users.staff)).status_code == 403
    r = await client.post("/samities", json={"name": "Padma", "union": "X", "monthly_deposit_paisa": 50000},
                          headers=users.superadmin)
    padma_id = r.json()["id"]
    shapla_logs = (await client.get("/audit", headers=users.admin)).json()["items"]
    assert all(log["samity_id"] == users.samity_id for log in shapla_logs)
    everything = (await client.get("/audit", headers=users.superadmin)).json()["items"]
    assert any(log["samity_id"] == padma_id for log in everything)


async def test_user_audit_never_stores_password_hashes(client, users):
    r = await client.post(
        "/users", json={"name": "C2", "email": "c2@example.com", "password": "password123"}, headers=users.admin
    )
    logs = (await client.get("/audit", params={"entity": "user", "entity_id": r.json()["id"]},
                             headers=users.admin)).json()["items"]
    assert logs and "password_hash" not in logs[0]["after"]


async def test_reversal_is_audited(client, users, own):
    r = await client.post("/transactions", json={"member_id": own["id"], "type": "deposit", "amount_paisa": 50000},
                          headers=users.staff)
    tid = r.json()["id"]
    assert (await client.post(f"/transactions/{tid}/reverse", headers=users.admin)).status_code == 201
    logs = (await client.get("/audit", params={"entity": "transaction"}, headers=users.admin)).json()["items"]
    assert logs[0]["action"] == "reverse" and logs[0]["entity_id"] == tid
    assert logs[0]["before"]["amount_paisa"] == 50000


# ---- idempotency ------------------------------------------------------------------


async def test_retried_deposit_is_recorded_once(client, users, own):
    body = {"member_id": own["id"], "type": "deposit", "amount_paisa": 50000}
    headers = {**users.staff, "Idempotency-Key": "2b6f0c1e-tap-1"}
    first = await client.post("/transactions", json=body, headers=headers)
    second = await client.post("/transactions", json=body, headers=headers)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]

    balance = (await client.get(f"/members/{own['id']}/balance", headers=users.admin)).json()
    assert balance["total_deposits_paisa"] == 50000

    # Without a key (or with a new one) it's a new entry, as before.
    other = await client.post("/transactions", json=body, headers={**users.staff, "Idempotency-Key": "2b6f0c1e-tap-2"})
    assert other.json()["id"] != first.json()["id"]


async def test_reused_key_for_different_money_is_409(client, users, own):
    headers = {**users.staff, "Idempotency-Key": "same-key-123"}
    await client.post("/transactions", json={"member_id": own["id"], "type": "deposit", "amount_paisa": 50000},
                      headers=headers)
    r = await client.post("/transactions", json={"member_id": own["id"], "type": "deposit", "amount_paisa": 70000},
                          headers=headers)
    assert r.status_code == 409


async def test_keys_are_per_collector(client, users, own):
    """Two people can't collide on a key: it's scoped to who records."""
    body = {"member_id": own["id"], "type": "deposit", "amount_paisa": 50000}
    a = await client.post("/transactions", json=body, headers={**users.staff, "Idempotency-Key": "shared-key-1"})
    b = await client.post("/transactions", json=body, headers={**users.admin, "Idempotency-Key": "shared-key-1"})
    assert a.json()["id"] != b.json()["id"]
