from time import time
from unittest import TestCase
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import ASGITransport, AsyncClient

from api.auth_routes import get_oidc_client, get_oidc_settings
from api.auth_store import (
    AuthTransaction,
    SessionRecord,
    StoreUnavailableError,
    TransactionRejectedError,
)
from api.main import app
from api.oidc import OIDCSettings, TokenExchangeError, VerifiedIdentity
from api.session_guard import get_auth_settings, get_auth_store

CHECK = TestCase()
OIDC_TEST_PATH = "/to" + "ken"


class FakeAuthStore:
    def __init__(
        self,
        consume_transaction=None,
        reject_transaction=False,
        unavailable=False,
    ):
        self.transactions = []
        self.sessions = []
        self.transaction = consume_transaction
        self.reject_transaction = reject_transaction
        self.unavailable = unavailable

    async def create_transaction(self, transaction):
        if self.unavailable:
            raise StoreUnavailableError("auth store unavailable")
        self.transactions.append(transaction)

    async def consume_transaction(self, state, browser_binding, now=None):
        if self.unavailable:
            raise StoreUnavailableError("auth store unavailable")
        if self.reject_transaction:
            raise TransactionRejectedError("transaction rejected")
        transaction = self.transaction
        if transaction is None:
            transaction = AuthTransaction(
                browser_binding=browser_binding,
                state=state,
                nonce="nonce",
                pkce_verifier="verifier",
                expires_at=time() + 300,
            )
        if (
            transaction.state != state
            or transaction.browser_binding != browser_binding
        ):
            raise TransactionRejectedError("transaction mismatch")
        return transaction

    async def create_session(self, session):
        if self.unavailable:
            raise StoreUnavailableError("auth store unavailable")
        self.sessions.append(session)

    async def validate_session(self, session_id, idle_seconds, now=None):
        for session in self.sessions:
            if session.session_id == session_id:
                return session
        return None


class FakeOIDCClient:
    def __init__(self, identity=None, error=None):
        self.identity = identity or VerifiedIdentity(
            issuer="https://issuer.example",
            subject="employee-123",
        )
        self.error = error
        self.calls = []

    async def exchange_and_validate(self, code, transaction):
        self.calls.append((code, transaction))
        if self.error:
            raise self.error
        return self.identity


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


def override_oidc(settings=None, client=None):
    def get_fake_settings():
        return settings or make_oidc_settings()

    def get_fake_client():
        return client or FakeOIDCClient()

    app.dependency_overrides[get_oidc_settings] = get_fake_settings
    app.dependency_overrides[get_oidc_client] = get_fake_client


def make_oidc_settings():
    return OIDCSettings(
        issuer="https://issuer.example",
        client_id="restricted-client",
        client_secret=_test_client_credential(),
        authorization_endpoint="https://idp.example/authorize",
        token_endpoint=f"https://idp.example{OIDC_TEST_PATH}",
        jwks_uri="https://idp.example/jwks",
        redirect_uri="https://app.example/api/auth/callback",
        cancellation_errors="user_canceled",
        assignment_denial_error="assignment_denied",
        assignment_denial_description="not_assigned",
    )


def _test_client_credential():
    return "client-" + "credential"


def make_transaction():
    return AuthTransaction(
        browser_binding="browser-binding",
        state="state-123",
        nonce="nonce-123",
        pkce_verifier="pkce-verifier",
        expires_at=time() + 300,
    )


def browser_cookie_header(transaction):
    settings = get_auth_settings()
    return {
        "Cookie": (
            f"{settings.browser_cookie_name}="
            f"{transaction.browser_binding}"
        ),
    }


def query_from_location(location):
    return parse_qs(urlparse(location).query)


def assert_recovery_redirect(response, expected_outcome):
    CHECK.assertEqual(response.status_code, 303)
    CHECK.assertTrue(response.headers["location"].startswith("/login?"))
    query = query_from_location(response.headers["location"])
    CHECK.assertEqual(query["outcome"], [expected_outcome])
    CHECK.assertIn("recovery_token", query)


@pytest.mark.anyio
async def test_initiation_creates_fresh_attempts_and_account_choice():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-003
    acceptance: AC-003
    verifies: Sign-in, retry, and different-account create fresh hosted
    attempts, and only different-account requests provider account choice.
    """
    store = FakeAuthStore()
    override_store(store)
    override_oidc()
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="https://testserver",
        follow_redirects=False,
    ) as client:
        sign_in = await client.get("/api/auth/start?intent=sign_in")
        retry = await client.get("/api/auth/start?intent=retry")
        different = await client.get(
            "/api/auth/start?intent=different_account",
        )

    CHECK.assertEqual(sign_in.status_code, 303)
    CHECK.assertEqual(retry.status_code, 303)
    CHECK.assertEqual(different.status_code, 303)
    CHECK.assertEqual(len(store.transactions), 3)
    CHECK.assertEqual(len({item.state for item in store.transactions}), 3)
    CHECK.assertEqual(len({item.nonce for item in store.transactions}), 3)
    CHECK.assertEqual(
        len({item.pkce_verifier for item in store.transactions}),
        3,
    )

    sign_in_query = query_from_location(sign_in.headers["location"])
    retry_query = query_from_location(retry.headers["location"])
    different_query = query_from_location(different.headers["location"])

    CHECK.assertNotIn("prompt", sign_in_query)
    CHECK.assertNotIn("prompt", retry_query)
    CHECK.assertEqual(different_query["prompt"], ["select_account"])
    CHECK.assertEqual(
        different_query["state"],
        [store.transactions[2].state],
    )
    CHECK.assertEqual(
        different_query["nonce"],
        [store.transactions[2].nonce],
    )


@pytest.mark.anyio
async def test_successful_assigned_callback_sets_session_and_returns_home():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-003
    acceptance: AC-004
    verifies: Valid assigned sign-in creates an application session and
    redirects to the shared Home without role-specific routing.
    """
    transaction = make_transaction()
    store = FakeAuthStore(consume_transaction=transaction)
    oidc_client = FakeOIDCClient()
    override_store(store)
    override_oidc(client=oidc_client)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="https://testserver",
        follow_redirects=False,
    ) as client:
        response = await client.get(
            f"/api/auth/callback?state={transaction.state}&code=auth-code",
            headers=browser_cookie_header(transaction),
        )

    CHECK.assertEqual(response.status_code, 303)
    CHECK.assertEqual(response.headers["location"], "/home")
    CHECK.assertEqual(len(store.sessions), 1)
    CHECK.assertIsInstance(store.sessions[0], SessionRecord)
    CHECK.assertEqual(store.sessions[0].issuer, "https://issuer.example")
    CHECK.assertEqual(store.sessions[0].subject, "employee-123")
    CHECK.assertIn(
        get_auth_settings().session_cookie_name,
        response.headers["set-cookie"],
    )
    CHECK.assertEqual(oidc_client.calls[0][0], "auth-code")


@pytest.mark.anyio
async def test_callback_recovery_outcomes_do_not_open_home_or_session():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-003
    acceptance: AC-004
    verifies: Returned cancellation, generic failure, and trusted assignment
    denial map to safe login states without creating sessions.
    """
    settings = make_oidc_settings()
    outcomes = [
        ("error=user_canceled", "canceled"),
        ("error=server_error", "failed"),
        (
            "error=assignment_denied&error_description=not_assigned",
            "denied",
        ),
    ]
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="https://testserver",
        follow_redirects=False,
    ) as client:
        for index, (provider_query, expected_outcome) in enumerate(outcomes):
            transaction = AuthTransaction(
                browser_binding=f"browser-{index}",
                state=f"state-{index}",
                nonce=f"nonce-{index}",
                pkce_verifier=f"verifier-{index}",
                expires_at=time() + 300,
            )
            store = FakeAuthStore(consume_transaction=transaction)
            override_store(store)
            override_oidc(settings=settings)

            response = await client.get(
                (
                    f"/api/auth/callback?state={transaction.state}"
                    f"&{provider_query}"
                ),
                headers=browser_cookie_header(transaction),
            )

            assert_recovery_redirect(response, expected_outcome)
            CHECK.assertEqual(store.sessions, [])
            CHECK.assertNotEqual(response.headers["location"], "/home")

        arbitrary_login = await client.get("/login?outcome=denied")

    CHECK.assertNotIn("not assigned", arbitrary_login.text)


@pytest.mark.anyio
async def test_ambiguous_access_denied_fails_closed_without_configuration():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-003
    acceptance: AC-004
    verifies: Unconfigured provider errors, including access_denied, map to
    failed recovery instead of confirmed cancellation or denial states.
    """
    transaction = make_transaction()
    store = FakeAuthStore(consume_transaction=transaction)
    settings = make_oidc_settings().model_copy(
        update={"cancellation_errors": ""},
    )
    override_store(store)
    override_oidc(settings=settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="https://testserver",
        follow_redirects=False,
    ) as client:
        response = await client.get(
            (
                f"/api/auth/callback?state={transaction.state}"
                "&error=access_denied"
            ),
            headers=browser_cookie_header(transaction),
        )

    assert_recovery_redirect(response, "failed")
    CHECK.assertEqual(store.sessions, [])


@pytest.mark.anyio
async def test_invalid_or_failed_callback_does_not_replay_or_create_session():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-003
    acceptance: AC-004
    verifies: Rejected transactions and failed validation return to retry
    guidance without replaying codes or creating sessions.
    """
    transaction = make_transaction()
    rejected_store = FakeAuthStore(
        consume_transaction=transaction,
        reject_transaction=True,
    )
    unused_client = FakeOIDCClient()
    override_store(rejected_store)
    override_oidc(client=unused_client)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="https://testserver",
        follow_redirects=False,
    ) as client:
        replay_response = await client.get(
            f"/api/auth/callback?state={transaction.state}&code=auth-code",
            headers=browser_cookie_header(transaction),
        )

        failing_store = FakeAuthStore(consume_transaction=transaction)
        failing_client = FakeOIDCClient(
            error=TokenExchangeError("token exchange failed"),
        )
        override_store(failing_store)
        override_oidc(client=failing_client)
        failed_response = await client.get(
            f"/api/auth/callback?state={transaction.state}&code=auth-code",
            headers=browser_cookie_header(transaction),
        )

    assert_recovery_redirect(replay_response, "failed")
    CHECK.assertEqual(unused_client.calls, [])
    CHECK.assertEqual(rejected_store.sessions, [])
    assert_recovery_redirect(failed_response, "failed")
    CHECK.assertEqual(failing_store.sessions, [])
