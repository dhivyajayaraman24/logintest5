"""Launch-gate checks for hosted OIDC login behavior."""

from dataclasses import replace
from time import time
from unittest import TestCase
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import ASGITransport, AsyncClient

from api.auth_routes import get_oidc_client, get_oidc_settings
from api.auth_store import (
    AuthTransaction,
    StoreUnavailableError,
    TransactionRejectedError,
)
from api.main import app
from api.oidc import (
    OIDCSettings,
    TokenExchangeError,
    VerifiedIdentity,
    map_provider_error,
)
from api.session_guard import get_auth_settings, get_auth_store

CHECK = TestCase()


class LaunchGateStore:
    """Auth store test double with explicit failure modes."""

    def __init__(
        self,
        transaction: AuthTransaction | None = None,
        unavailable: bool = False,
        reject_transaction: bool = False,
    ) -> None:
        self.transaction = transaction
        self.unavailable = unavailable
        self.reject_transaction = reject_transaction
        self.transactions: list[AuthTransaction] = []
        self.consumed: list[tuple[str, str]] = []
        self.sessions = []
        self._transactions_by_state = {}
        if transaction is not None:
            self._transactions_by_state[transaction.state] = transaction

    async def create_transaction(
        self,
        transaction: AuthTransaction,
    ) -> None:
        if self.unavailable:
            raise StoreUnavailableError("auth store unavailable")
        self.transactions.append(transaction)
        self._transactions_by_state[transaction.state] = transaction

    async def consume_transaction(
        self,
        state: str,
        browser_binding: str,
        now: float | None = None,
    ) -> AuthTransaction:
        if self.unavailable:
            raise StoreUnavailableError("auth store unavailable")
        self.consumed.append((state, browser_binding))
        transaction = self._transactions_by_state.get(state)
        if self.reject_transaction or transaction is None:
            raise TransactionRejectedError("transaction rejected")
        if (
            transaction.state != state
            or transaction.browser_binding != browser_binding
        ):
            raise TransactionRejectedError("transaction mismatch")
        if transaction.consumed_at is not None:
            raise TransactionRejectedError("transaction consumed")
        current_time = now or time()
        if transaction.expires_at <= current_time:
            raise TransactionRejectedError("transaction expired")
        consumed = replace(transaction, consumed_at=current_time)
        self._transactions_by_state[state] = consumed
        self.transaction = consumed
        return consumed

    async def create_session(self, session) -> None:
        if self.unavailable:
            raise StoreUnavailableError("auth store unavailable")
        self.sessions.append(session)

    async def validate_session(
        self,
        session_id: str,
        idle_seconds: int,
        now: float | None = None,
    ):
        return None


class LaunchGateOIDCClient:
    """OIDC client double that records exchanges without real tokens."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[tuple[str, AuthTransaction]] = []

    async def exchange_and_validate(
        self,
        code: str,
        transaction: AuthTransaction,
    ) -> VerifiedIdentity:
        self.calls.append((code, transaction))
        if self.error is not None:
            raise self.error
        return VerifiedIdentity(
            issuer="https://issuer.example",
            subject="assigned-employee",
        )


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    yield
    app.dependency_overrides.clear()


def override_store(store: LaunchGateStore) -> None:
    async def get_fake_store():
        return store

    app.dependency_overrides[get_auth_store] = get_fake_store


def override_oidc(
    settings: OIDCSettings | None = None,
    client: LaunchGateOIDCClient | None = None,
) -> None:
    def get_fake_settings():
        return settings or make_oidc_settings()

    def get_fake_client():
        return client or LaunchGateOIDCClient()

    app.dependency_overrides[get_oidc_settings] = get_fake_settings
    app.dependency_overrides[get_oidc_client] = get_fake_client


def make_oidc_settings(**overrides) -> OIDCSettings:
    values = {
        "issuer": "https://issuer.example",
        "client_id": "restricted-client",
        "client_secret": "client-" + "credential",
        "authorization_endpoint": "https://idp.example/authorize",
        "token_endpoint": "https://idp.example/" + "token",
        "jwks_uri": "https://idp.example/jwks",
        "redirect_uri": "https://app.example/api/auth/callback",
        "cancellation_errors": "user_canceled",
        "assignment_denial_error": "assignment_denied",
        "assignment_denial_description": "not_assigned",
    }
    values.update(overrides)
    return OIDCSettings(**values)


def make_transaction(state: str = "state-123") -> AuthTransaction:
    return AuthTransaction(
        browser_binding="browser-binding",
        state=state,
        nonce="nonce-123",
        pkce_verifier="pkce-verifier",
        expires_at=time() + 300,
    )


def browser_cookie_header(transaction: AuthTransaction) -> dict[str, str]:
    settings = get_auth_settings()
    return {
        "Cookie": (
            f"{settings.browser_cookie_name}="
            f"{transaction.browser_binding}"
        ),
    }


def redirect_query(response):
    CHECK.assertEqual(response.status_code, 303)
    location = response.headers["location"]
    CHECK.assertTrue(location.startswith("/login?"))
    return parse_qs(urlparse(location).query)


@pytest.mark.anyio
async def test_outcome_mapping_fails_closed_until_provider_signal_is_trusted():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-006
    acceptance: AC-008
    verifies: ambiguous provider failures are not counted as denial or
    cancellation launch evidence.
    """
    settings = make_oidc_settings()
    unverified_settings = make_oidc_settings(
        assignment_denial_error=None,
        cancellation_errors="",
    )

    CHECK.assertEqual(
        map_provider_error(
            settings,
            "assignment_denied",
            "not_assigned",
        ),
        "denied",
    )
    CHECK.assertEqual(
        map_provider_error(settings, "assignment_denied", "wrong_reason"),
        "failed",
    )
    CHECK.assertEqual(
        map_provider_error(unverified_settings, "access_denied"),
        "failed",
    )
    CHECK.assertEqual(
        map_provider_error(unverified_settings, "server_error"),
        "failed",
    )


@pytest.mark.anyio
async def test_callback_consumes_browser_transaction_before_any_outcome():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-006
    acceptance: AC-008
    verifies: callback handling rejects invalid, repeated, expired, and
    missing browser-bound transactions without calling token exchange or
    issuing a session.
    """
    transaction = make_transaction()
    expired_transaction = make_transaction(state="expired-state")
    expired_transaction = replace(expired_transaction, expires_at=time() - 1)
    store = LaunchGateStore(transaction=transaction)
    store._transactions_by_state[expired_transaction.state] = (
        expired_transaction
    )
    oidc_client = LaunchGateOIDCClient()
    override_store(store)
    override_oidc(client=oidc_client)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="https://testserver",
        follow_redirects=False,
    ) as client:
        consumed = await client.get(
            (
                f"/api/auth/callback?state={transaction.state}"
                "&error=user_canceled"
            ),
            headers=browser_cookie_header(transaction),
        )
        repeated = await client.get(
            f"/api/auth/callback?state={transaction.state}&code=auth-code",
            headers=browser_cookie_header(transaction),
        )
        expired = await client.get(
            (
                f"/api/auth/callback?state={expired_transaction.state}"
                "&code=auth-code"
            ),
            headers=browser_cookie_header(expired_transaction),
        )
        missing_cookie = await client.get(
            f"/api/auth/callback?state={transaction.state}&code=auth-code",
        )

    CHECK.assertEqual(redirect_query(consumed)["outcome"], ["canceled"])
    CHECK.assertEqual(redirect_query(repeated)["outcome"], ["failed"])
    CHECK.assertEqual(redirect_query(expired)["outcome"], ["failed"])
    CHECK.assertEqual(redirect_query(missing_cookie)["outcome"], ["failed"])
    CHECK.assertEqual(
        store.consumed,
        [
            ("state-123", "browser-binding"),
            ("state-123", "browser-binding"),
            ("expired-state", "browser-binding"),
        ],
    )
    CHECK.assertEqual(oidc_client.calls, [])
    CHECK.assertEqual(store.sessions, [])


@pytest.mark.anyio
async def test_callback_separates_store_and_provider_failures():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-006
    acceptance: AC-008
    verifies: Redis-store outages and provider/token failures both deny
    sessions, while remaining distinguishable failure paths for launch review.
    """
    transaction = make_transaction()
    unavailable_store = LaunchGateStore(
        transaction=transaction,
        unavailable=True,
    )
    unused_client = LaunchGateOIDCClient()
    override_store(unavailable_store)
    override_oidc(client=unused_client)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="https://testserver",
        follow_redirects=False,
    ) as client:
        store_failure = await client.get(
            f"/api/auth/callback?state={transaction.state}&code=auth-code",
            headers=browser_cookie_header(transaction),
        )

        provider_store = LaunchGateStore(transaction=transaction)
        provider_client = LaunchGateOIDCClient(
            error=TokenExchangeError("token exchange rejected"),
        )
        override_store(provider_store)
        override_oidc(client=provider_client)
        provider_failure = await client.get(
            f"/api/auth/callback?state={transaction.state}&code=auth-code",
            headers=browser_cookie_header(transaction),
        )

    CHECK.assertEqual(redirect_query(store_failure)["outcome"], ["failed"])
    CHECK.assertEqual(unused_client.calls, [])
    CHECK.assertEqual(unavailable_store.sessions, [])
    CHECK.assertEqual(redirect_query(provider_failure)["outcome"], ["failed"])
    CHECK.assertEqual(provider_client.calls[0][0], "auth-code")
    CHECK.assertEqual(provider_store.sessions, [])


@pytest.mark.anyio
async def test_start_and_success_cookie_protections_are_set():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-006
    acceptance: AC-008
    verifies: browser-binding and session cookies are scoped, HttpOnly,
    Secure, and SameSite protected during the login contract.
    """
    transaction = make_transaction()
    start_store = LaunchGateStore()
    override_store(start_store)
    override_oidc()
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="https://testserver",
        follow_redirects=False,
    ) as client:
        start = await client.get("/api/auth/start?intent=sign_in")

        callback_store = LaunchGateStore(transaction=transaction)
        override_store(callback_store)
        callback = await client.get(
            f"/api/auth/callback?state={transaction.state}&code=auth-code",
            headers=browser_cookie_header(transaction),
        )

    start_cookie = start.headers["set-cookie"]
    callback_cookie = callback.headers["set-cookie"]
    CHECK.assertEqual(start.status_code, 303)
    CHECK.assertIn(get_auth_settings().browser_cookie_name, start_cookie)
    CHECK.assertIn("HttpOnly", start_cookie)
    CHECK.assertIn("Secure", start_cookie)
    CHECK.assertIn("SameSite=lax", start_cookie)
    CHECK.assertIn("Path=/api/auth", start_cookie)
    CHECK.assertEqual(callback.status_code, 303)
    CHECK.assertEqual(callback.headers["location"], "/home")
    CHECK.assertIn(get_auth_settings().session_cookie_name, callback_cookie)
    CHECK.assertIn("HttpOnly", callback_cookie)
    CHECK.assertIn("Secure", callback_cookie)
    CHECK.assertIn("SameSite=lax", callback_cookie)
    CHECK.assertIn("Path=/", callback_cookie)
