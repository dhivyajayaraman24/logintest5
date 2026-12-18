"""Launch-gate checks for protected session access."""

from pathlib import Path
from time import time
from unittest import TestCase

import pytest
from httpx import ASGITransport, AsyncClient

from api.auth_store import (
    SessionRecord,
    SQLiteAuthStore,
    StoreUnavailableError,
)
from api.main import app
from api.session_guard import get_auth_settings, get_auth_store

CHECK = TestCase()


class SessionGateStore:
    """Store double for protected route access decisions."""

    def __init__(
        self,
        session: SessionRecord | None = None,
        unavailable: bool = False,
    ) -> None:
        self.session = session
        self.unavailable = unavailable
        self.validations: list[str] = []

    async def validate_session(
        self,
        session_id: str,
        idle_seconds: int,
        now: float | None = None,
    ) -> SessionRecord | None:
        if self.unavailable:
            raise StoreUnavailableError("auth store unavailable")
        self.validations.append(session_id)
        if self.session is None or self.session.session_id != session_id:
            return None
        return self.session


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    yield
    app.dependency_overrides.clear()


def override_store(store: SessionGateStore) -> None:
    async def get_fake_store():
        return store

    app.dependency_overrides[get_auth_store] = get_fake_store


def make_session(
    session_id: str = "valid-session",
    expires_in: int = 300,
) -> SessionRecord:
    now = time()
    return SessionRecord(
        session_id=session_id,
        issuer="https://issuer.example",
        subject="assigned-user",
        created_at=now,
        idle_expires_at=now + expires_in,
        absolute_expires_at=now + expires_in,
        last_seen_at=now,
    )


def session_cookie(session_id: str = "valid-session") -> dict[str, str]:
    return {
        "Cookie": (
            f"{get_auth_settings().session_cookie_name}={session_id}"
        ),
    }


@pytest.mark.anyio
async def test_protected_routes_require_verified_session():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-006
    acceptance: AC-008
    verifies: direct unauthenticated protected requests are denied, while a
    verified same-home session can access Home and protected data.
    """
    store = SessionGateStore(session=make_session())
    override_store(store)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="https://testserver",
        follow_redirects=False,
    ) as client:
        denied_home = await client.get("/home")
        denied_data = await client.get("/api/home")
        allowed_home = await client.get("/home", headers=session_cookie())
        allowed_data = await client.get("/api/home", headers=session_cookie())

    CHECK.assertEqual(denied_home.status_code, 303)
    CHECK.assertEqual(denied_home.headers["location"], "/login")
    CHECK.assertNotIn("Shared Home", denied_home.text)
    CHECK.assertEqual(denied_data.status_code, 401)
    CHECK.assertNotIn("Shared Home", denied_data.text)
    CHECK.assertEqual(allowed_home.status_code, 200)
    CHECK.assertIn("Shared Home", allowed_home.text)
    CHECK.assertEqual(allowed_data.status_code, 200)
    CHECK.assertEqual(allowed_data.json()["subject"], "assigned-user")


@pytest.mark.anyio
async def test_session_verification_outage_fails_closed_without_content():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-006
    acceptance: AC-008
    verifies: Redis/session-store outage blocks protected content instead of
    redirecting as a normal unauthenticated request.
    """
    override_store(SessionGateStore(unavailable=True))
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="https://testserver",
        follow_redirects=False,
    ) as client:
        home = await client.get("/home", headers=session_cookie())
        data = await client.get("/api/home", headers=session_cookie())

    CHECK.assertEqual(home.status_code, 503)
    CHECK.assertNotEqual(home.headers.get("location"), "/login")
    CHECK.assertNotIn("Signed in as", home.text)
    CHECK.assertEqual(data.status_code, 503)
    CHECK.assertNotIn("assigned-user", data.text)


@pytest.mark.anyio
async def test_session_expiry_boundaries_deny_at_idle_or_absolute_limit():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-006
    acceptance: AC-008
    verifies: sessions are invalid at idle and absolute expiry boundaries
    and do not rely on a live provider call for protected requests.
    """
    database_path = Path("tests/.session_access.sqlite3")
    database_path.unlink(missing_ok=True)
    store = SQLiteAuthStore(str(database_path))
    active = make_session("active-session", expires_in=120)
    idle_expired = make_session("idle-expired", expires_in=120)
    absolute_expired = make_session("absolute-expired", expires_in=120)
    now = time()
    idle_expired = SessionRecord(
        **{
            **idle_expired.__dict__,
            "idle_expires_at": now,
            "absolute_expires_at": now + 120,
        },
    )
    absolute_expired = SessionRecord(
        **{
            **absolute_expired.__dict__,
            "idle_expires_at": now + 120,
            "absolute_expires_at": now,
        },
    )

    try:
        await store.create_session(active)
        await store.create_session(idle_expired)
        await store.create_session(absolute_expired)

        CHECK.assertIsNotNone(
            await store.validate_session("active-session", 60, now=now),
        )
        CHECK.assertIsNone(
            await store.validate_session("idle-expired", 60, now=now),
        )
        CHECK.assertIsNone(
            await store.validate_session("absolute-expired", 60, now=now),
        )
    finally:
        database_path.unlink(missing_ok=True)
