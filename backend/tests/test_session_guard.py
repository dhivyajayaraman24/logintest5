from time import time
from unittest import TestCase

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from api.auth_store import SessionRecord, StoreUnavailableError
from api.main import app
from api.session_guard import AuthSettings, get_auth_settings, get_auth_store

CHECK = TestCase()


class FakeAuthStore:
    def __init__(self, session=None, unavailable=False):
        self.session = session
        self.unavailable = unavailable

    async def validate_session(self, session_id, idle_seconds, now=None):
        if self.unavailable:
            raise StoreUnavailableError("auth store unavailable")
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


def override_store(store):
    async def get_fake_auth_store():
        return store

    app.dependency_overrides[get_auth_store] = get_fake_auth_store


def make_session():
    now = time()
    return SessionRecord(
        session_id="verified-session",
        issuer="https://issuer.example",
        subject="user-123",
        created_at=now,
        idle_expires_at=now + 300,
        absolute_expires_at=now + 3600,
        last_seen_at=now,
    )


def session_cookie_header():
    settings = get_auth_settings()
    return {"Cookie": f"{settings.session_cookie_name}=verified-session"}


@pytest.mark.anyio
async def test_verified_session_permits_home_and_protected_data():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-002
    acceptance: AC-002
    verifies: A verified session permits shared Home and protected data.
    """
    override_store(FakeAuthStore(session=make_session()))
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
    ) as client:
        headers = session_cookie_header()

        home_response = await client.get("/home", headers=headers)
        data_response = await client.get("/api/home", headers=headers)

    CHECK.assertEqual(home_response.status_code, 200)
    CHECK.assertIn("Shared Home", home_response.text)
    CHECK.assertEqual(data_response.status_code, 200)
    CHECK.assertEqual(
        data_response.json(),
        {
            "title": "Shared Home",
            "subject": "user-123",
        },
    )


@pytest.mark.anyio
async def test_unauthenticated_or_expired_requests_get_no_protected_content():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-002
    acceptance: AC-002
    verifies: Missing or expired sessions receive no protected content.
    """
    override_store(FakeAuthStore(session=None))
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
    ) as client:
        home_response = await client.get("/home")
        data_response = await client.get("/api/home")

    CHECK.assertEqual(home_response.status_code, 303)
    CHECK.assertEqual(home_response.headers["location"], "/login")
    CHECK.assertNotIn("Shared Home", home_response.text)
    CHECK.assertEqual(data_response.status_code, 401)
    CHECK.assertNotIn("Shared Home", data_response.text)


@pytest.mark.anyio
async def test_store_unavailability_returns_unavailable_without_content():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-002
    acceptance: AC-002
    verifies: Store failures return unavailable instead of sign-in restart.
    """
    override_store(FakeAuthStore(unavailable=True))
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
    ) as client:
        headers = session_cookie_header()
        home_response = await client.get("/home", headers=headers)
        data_response = await client.get("/api/home", headers=headers)

    CHECK.assertEqual(home_response.status_code, 503)
    CHECK.assertNotEqual(home_response.headers.get("location"), "/login")
    CHECK.assertNotIn("Shared Home", home_response.text)
    CHECK.assertEqual(data_response.status_code, 503)
    CHECK.assertNotIn("Shared Home", data_response.text)


def test_outcome_signing_secret_required_outside_local_preview():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-003
    acceptance: AC-004
    verifies: Hosted recovery-state tokens require stable configured
    signing material instead of a process-local random fallback.
    """
    with CHECK.assertRaises(ValidationError):
        AuthSettings(AUTH_APP_ENVIRONMENT="staging")

    signing_material = "stable-" + "signing-material"
    settings = AuthSettings(
        AUTH_APP_ENVIRONMENT="staging",
        AUTH_OUTCOME_SIGNING_SECRET=signing_material,
    )

    CHECK.assertEqual(
        settings.outcome_signing_secret,
        signing_material,
    )
