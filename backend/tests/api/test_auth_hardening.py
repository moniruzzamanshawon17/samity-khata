"""Refresh-token rotation, logout, password reset, disabled accounts,
rate limits, user management and the chat plan quota."""

import re
from datetime import date

import pytest
from sqlalchemy import update

from app.core import ratelimit
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.integrations.llm.client import get_chat_model
from app.integrations.notify import EmailMessage, outbox
from app.main import app
from app.modules.chat.models import ChatUsage
from app.modules.samities.models import CHAT_QUOTA, SamityPlan
from tests.api.conftest import PASSWORD
from tests.api.test_bylaws_chat import ScriptedModel

COOKIE = "sk_refresh"


def use_cookie(client, value: str) -> None:
    """Make the client present exactly this refresh cookie (as a thief replaying it would)."""
    client.cookies.clear()
    client.cookies.set(COOKIE, value)


async def login(client, email: str, password: str = PASSWORD):
    return await client.post("/auth/login", json={"email": email, "password": password})


# ---- refresh tokens ------------------------------------------------------------


async def test_login_sets_httponly_refresh_cookie(client, users):
    r = await login(client, "admin@example.com")
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=") and "HttpOnly" in cookie and "Path=/api/v1/auth" in cookie
    assert "refresh" not in r.json()  # never in the JSON body
    assert r.json()["expires_in"] == get_settings().JWT_EXPIRE_MINUTES * 60


async def test_refresh_rotates_and_detects_reuse(client, users):
    await login(client, "admin@example.com")
    first = client.cookies[COOKIE]

    r = await client.post("/auth/refresh")
    assert r.status_code == 200 and r.json()["access_token"]
    second = client.cookies[COOKIE]
    assert second != first  # rotated

    # Replaying the old cookie (as a thief would) kills the whole login...
    use_cookie(client, first)
    assert (await client.post("/auth/refresh")).status_code == 401
    # ...including the newest cookie the real user holds.
    use_cookie(client, second)
    assert (await client.post("/auth/refresh")).status_code == 401


async def test_refresh_without_cookie_is_401(client):
    assert (await client.post("/auth/refresh")).status_code == 401


async def test_logout_revokes_the_refresh_cookie(client, users):
    await login(client, "staff@example.com")
    token = client.cookies[COOKIE]
    assert (await client.post("/auth/logout")).status_code == 204
    use_cookie(client, token)
    assert (await client.post("/auth/refresh")).status_code == 401


# ---- password reset -------------------------------------------------------------


def reset_token_from_outbox(email: str) -> str:
    message = next(m for m in reversed(outbox) if isinstance(m, EmailMessage) and m.to == email)
    match = re.search(r"token=([\w-]+)", message.body)
    assert match
    return match.group(1)


async def test_forgot_and_reset_password(client, users):
    outbox.clear()
    await login(client, "rahima@example.com")
    old_cookie = client.cookies[COOKIE]

    r = await client.post("/auth/password/forgot", json={"email": "Rahima@Example.com"})
    assert r.status_code == 202
    token = reset_token_from_outbox("rahima@example.com")

    weak = await client.post("/auth/password/reset", json={"token": token, "new_password": "short"})
    assert weak.status_code == 422
    ok = await client.post("/auth/password/reset", json={"token": token, "new_password": "a-new-password"})
    assert ok.status_code == 204

    assert (await login(client, "rahima@example.com")).status_code == 401
    assert (await login(client, "rahima@example.com", "a-new-password")).status_code == 200
    # The link works once, and the old sessions were logged out.
    again = await client.post("/auth/password/reset", json={"token": token, "new_password": "another-one"})
    assert again.status_code == 422
    use_cookie(client, old_cookie)
    assert (await client.post("/auth/refresh")).status_code == 401


async def test_forgot_password_does_not_reveal_accounts(client, users):
    outbox.clear()
    r = await client.post("/auth/password/forgot", json={"email": "nobody@example.com"})
    assert r.status_code == 202
    assert outbox == []


async def test_change_password(client, users):
    bad = await client.post(
        "/auth/password/change", json={"current_password": "wrong", "new_password": "new-password-1"},
        headers=users.customer,
    )
    assert bad.status_code == 422
    ok = await client.post(
        "/auth/password/change", json={"current_password": PASSWORD, "new_password": "new-password-1"},
        headers=users.customer,
    )
    assert ok.status_code == 204
    assert (await login(client, "rahima@example.com", "new-password-1")).status_code == 200


# ---- rate limits ------------------------------------------------------------------


@pytest.fixture
def rate_limits(monkeypatch):
    monkeypatch.setattr(get_settings(), "RATE_LIMIT_ENABLED", True)
    ratelimit.window.reset()
    yield
    ratelimit.window.reset()


async def test_login_is_rate_limited(client, users, rate_limits):
    for _ in range(5):
        assert (await login(client, "admin@example.com", "wrong-password")).status_code == 401
    r = await login(client, "admin@example.com")
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) > 0


async def test_chat_is_rate_limited_per_user(client, users, rate_limits):
    app.dependency_overrides[get_chat_model] = lambda: ScriptedModel()
    try:
        codes = [(await client.post("/chat", json={"message": "hi"}, headers=users.staff)).status_code
                 for _ in range(11)]
    finally:
        app.dependency_overrides.pop(get_chat_model, None)
    assert codes[:10] == [200] * 10 and codes[10] == 429


# ---- chat plan quota ----------------------------------------------------------------


async def test_chat_quota_follows_the_plan(client, users, samity):
    quota = CHAT_QUOTA[SamityPlan(samity["plan"])]
    async with SessionLocal() as session:
        session.add(ChatUsage(samity_id=samity["id"], month=date.today().replace(day=1), questions=quota - 1))
        await session.commit()

    app.dependency_overrides[get_chat_model] = lambda: ScriptedModel()
    try:
        last = await client.post("/chat", json={"message": "hi"}, headers=users.staff)
        over = await client.post("/chat", json={"message": "hi"}, headers=users.staff)
    finally:
        app.dependency_overrides.pop(get_chat_model, None)
    assert last.status_code == 200
    assert over.status_code == 429 and "plan" in over.json()["detail"]

    # Only the platform may change the plan; a bigger plan lifts the limit.
    assert (await client.patch(f"/samities/{samity['id']}", json={"plan": "branch"},
                               headers=users.admin)).status_code == 403
    r = await client.patch(f"/samities/{samity['id']}", json={"plan": "branch"}, headers=users.superadmin)
    assert r.status_code == 200 and r.json()["plan"] == "branch"


# ---- user management and disabled accounts --------------------------------------------


async def test_admin_manages_own_samity_logins(client, users):
    r = await client.post(
        "/users",
        json={"name": "New Collector", "email": "new@example.com", "password": "password123", "role": "staff"},
        headers=users.admin,
    )
    assert r.status_code == 201 and r.json()["samity_id"] == users.samity_id
    new_id = r.json()["id"]
    assert (await client.post("/users", json={"name": "x", "email": "new@example.com", "password": "password123"},
                              headers=users.admin)).status_code == 409
    # Staff and customers can't manage logins.
    assert (await client.get("/users", headers=users.staff)).status_code == 403

    listed = (await client.get("/users", headers=users.admin)).json()
    assert {u["email"] for u in listed["items"]} >= {"admin@example.com", "staff@example.com", "new@example.com"}
    assert "platform@example.com" not in {u["email"] for u in listed["items"]}

    promoted = await client.patch(f"/users/{new_id}", json={"role": "admin"}, headers=users.admin)
    assert promoted.status_code == 200 and promoted.json()["role"] == "admin"
    me = (await client.get("/auth/me", headers=users.admin)).json()
    assert (await client.patch(f"/users/{me['id']}", json={"is_active": False}, headers=users.admin)).status_code == 422


async def test_disabled_user_is_locked_out_at_once(client, users):
    staff = (await client.get("/auth/me", headers=users.staff)).json()
    await login(client, "staff@example.com")
    cookie = client.cookies[COOKIE]

    r = await client.patch(f"/users/{staff['id']}", json={"is_active": False}, headers=users.admin)
    assert r.status_code == 200 and r.json()["is_active"] is False

    assert (await client.get("/auth/me", headers=users.staff)).status_code == 401  # existing token
    assert (await login(client, "staff@example.com")).status_code == 401  # same error as a bad password
    use_cookie(client, cookie)
    assert (await client.post("/auth/refresh")).status_code == 401

    await client.patch(f"/users/{staff['id']}", json={"is_active": True}, headers=users.admin)
    assert (await login(client, "staff@example.com")).status_code == 200


async def test_admin_cannot_touch_another_samitys_users(client, users):
    r = await client.post("/samities", json={"name": "Padma", "union": "X", "monthly_deposit_paisa": 50000},
                          headers=users.superadmin)
    padma_id = r.json()["id"]
    r = await client.post(
        "/users",
        json={"name": "P", "email": "p@example.com", "password": "password123", "samity_id": padma_id},
        headers=users.superadmin,
    )
    assert r.status_code == 201 and r.json()["samity_id"] == padma_id
    assert (await client.patch(f"/users/{r.json()['id']}", json={"is_active": False},
                               headers=users.admin)).status_code == 404
    # An admin asking to add a login to another samity is refused.
    r = await client.post(
        "/users",
        json={"name": "Q", "email": "q@example.com", "password": "password123", "samity_id": padma_id},
        headers=users.admin,
    )
    assert r.status_code == 404


async def test_inactive_flag_is_read_from_db(client, users):
    async with SessionLocal() as session:
        from app.modules.auth.models import User

        await session.execute(update(User).where(User.email == "rahima@example.com").values(is_active=False))
        await session.commit()
    assert (await client.get("/auth/me", headers=users.customer)).status_code == 401
