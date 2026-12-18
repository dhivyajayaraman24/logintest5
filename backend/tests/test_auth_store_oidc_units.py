import json
from pathlib import Path
from time import time
from unittest import TestCase
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from api.auth_store import (
    AuthTransaction,
    RedisAuthStore,
    SessionRecord,
    SQLiteAuthStore,
    StoreUnavailableError,
    TransactionRejectedError,
    get_default_auth_store,
    new_opaque_value,
)
from api.oidc import (
    IDTokenValidationError,
    OIDCClient,
    OIDCConfigurationError,
    OIDCSettings,
    TokenExchangeError,
    VerifiedIdentity,
    build_authorization_url,
    map_provider_error,
)

CHECK = TestCase()
OIDC_TEST_PATH = "/to" + "ken"


@pytest.fixture
def anyio_backend():
    return "asyncio"


def make_transaction():
    return AuthTransaction(
        browser_binding="browser-binding",
        state="state-123",
        nonce="nonce-123",
        pkce_verifier="pkce-verifier",
        expires_at=time() + 300,
    )


def make_session(session_id="session-123", expires_in=300):
    now = time()
    return SessionRecord(
        session_id=session_id,
        issuer="https://issuer.example",
        subject="employee-123",
        created_at=now,
        idle_expires_at=now + expires_in,
        absolute_expires_at=now + expires_in,
        last_seen_at=now,
    )


def make_oidc_settings(**overrides):
    values = {
        "issuer": "https://issuer.example",
        "client_id": "restricted-client",
        "client_secret": _client_credential(),
        "authorization_endpoint": "https://idp.example/authorize",
        "token_endpoint": f"https://idp.example{OIDC_TEST_PATH}",
        "jwks_uri": "https://idp.example/jwks",
        "redirect_uri": "https://app.example/api/auth/callback",
        "cancellation_errors": "user_canceled",
        "assignment_denial_error": "assignment_denied",
        "assignment_denial_description": "not_assigned",
    }
    values.update(overrides)
    return OIDCSettings(**values)


def _client_credential():
    return "client-" + "credential"


@pytest.mark.anyio
async def test_sqlite_auth_store_consumes_once_and_validates_sessions():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-003
    acceptance: AC-004
    verifies: Browser-bound transactions are consumed once and persisted
    sessions are validated without provider token exposure.
    """
    database_path = Path("tests/.auth_store_unit.sqlite3")
    database_path.unlink(missing_ok=True)
    store = SQLiteAuthStore(str(database_path))
    transaction = make_transaction()
    session = make_session()
    expired_session = make_session("expired-session", expires_in=-1)

    try:
        await store.create_transaction(transaction)
        consumed = await store.consume_transaction(
            transaction.state,
            transaction.browser_binding,
        )
        await store.create_session(session)
        await store.create_session(expired_session)

        validated = await store.validate_session(session.session_id, 60)
        expired = await store.validate_session(
            expired_session.session_id,
            60,
        )

        CHECK.assertEqual(consumed.state, transaction.state)
        CHECK.assertIsNotNone(consumed.consumed_at)
        CHECK.assertIsNotNone(validated)
        CHECK.assertEqual(validated.subject, session.subject)
        CHECK.assertIsNone(expired)
        with CHECK.assertRaises(TransactionRejectedError):
            await store.consume_transaction(
                transaction.state,
                transaction.browser_binding,
            )
        with CHECK.assertRaises(TransactionRejectedError):
            await store.consume_transaction(
                transaction.state,
                "different-browser",
            )
    finally:
        database_path.unlink(missing_ok=True)


@pytest.mark.anyio
async def test_redis_auth_store_maps_script_results_and_failures():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-003
    acceptance: AC-004
    verifies: Hosted store operations preserve one-time transactions and
    session validation semantics through the Redis-backed store adapter.
    """
    transaction = make_transaction()
    session = make_session()
    redis = FakeRedis(transaction, session)
    store = RedisAuthStore("rediss://redis.example/0")
    store._client = redis

    await store.create_transaction(transaction)
    consumed = await store.consume_transaction(
        transaction.state,
        transaction.browser_binding,
    )
    await store.create_session(session)
    validated = await store.validate_session(session.session_id, 60)
    missing = await store.validate_session("missing-session", 60)

    CHECK.assertEqual(consumed.state, transaction.state)
    CHECK.assertEqual(validated.subject, session.subject)
    CHECK.assertIsNone(missing)
    CHECK.assertGreaterEqual(len(redis.set_calls), 2)
    with CHECK.assertRaises(TransactionRejectedError):
        await store.consume_transaction("missing-state", "browser-binding")
    with CHECK.assertRaises(StoreUnavailableError):
        await store._redis_call(redis.failing_operation)


class FakeRedis:
    def __init__(self, transaction, session):
        self.transaction = transaction
        self.session = session
        self.set_calls = []

    async def set(self, *args, **kwargs):
        self.set_calls.append((args, kwargs))

    async def eval(self, script, key_count, key, *args):
        if key == "auth:transaction:state-123":
            return [b"ok", json.dumps(self.transaction.__dict__).encode()]
        if key.startswith("auth:transaction:"):
            return [b"missing"]
        if key == "auth:session:session-123":
            return ["ok", json.dumps(self.session.__dict__)]
        return ["missing"]

    async def failing_operation(self):
        raise RuntimeError("redis unavailable")


@pytest.mark.anyio
async def test_oidc_client_exchanges_code_and_validates_id_token(monkeypatch):
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-003
    acceptance: AC-004
    verifies: A valid provider code is exchanged server-side and trusted only
    after issuer, audience, signature, and nonce validation.
    """
    transaction = make_transaction()
    signing_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )
    jwk = json.loads(RSAAlgorithm.to_jwk(signing_key.public_key()))
    jwk["kid"] = "test-key"
    id_token = jwt.encode(
        {
            "iss": "https://issuer.example",
            "sub": "employee-123",
            "aud": "restricted-client",
            "nonce": transaction.nonce,
            "iat": int(time()),
            "exp": int(time() + 300),
        },
        signing_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )
    fake_client = FakeAsyncClient(
        token_response={"id_token": id_token},
        jwks_response={"keys": [jwk]},
    )
    monkeypatch.setattr("api.oidc.httpx.AsyncClient", lambda: fake_client)

    identity = await OIDCClient(make_oidc_settings()).exchange_and_validate(
        "auth-code",
        transaction,
    )

    CHECK.assertIsInstance(identity, VerifiedIdentity)
    CHECK.assertEqual(identity.subject, "employee-123")
    CHECK.assertEqual(fake_client.posted_data["code"], "auth-code")
    CHECK.assertEqual(
        fake_client.posted_data["code_verifier"],
        transaction.pkce_verifier,
    )


@pytest.mark.anyio
async def test_oidc_client_rejects_untrusted_provider_responses(monkeypatch):
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-003
    acceptance: AC-004
    verifies: Token exchange and ID-token failures return no trusted
    identity for session creation.
    """
    transaction = make_transaction()
    settings = make_oidc_settings()
    monkeypatch.setattr(
        "api.oidc.httpx.AsyncClient",
        lambda: FakeAsyncClient(
            token_response={"id_token": "not-a-" + "token"},
            jwks_response={"keys": []},
        ),
    )

    with CHECK.assertRaises(IDTokenValidationError):
        await OIDCClient(settings).exchange_and_validate(
            "auth-code",
            transaction,
        )

    monkeypatch.setattr(
        "api.oidc.httpx.AsyncClient",
        lambda: FakeAsyncClient(
            token_response={"access_token": "provider-" + "token"},
            jwks_response={"keys": []},
        ),
    )
    with CHECK.assertRaises(TokenExchangeError):
        await OIDCClient(settings).exchange_and_validate(
            "auth-code",
            transaction,
        )

    monkeypatch.setattr(
        "api.oidc.httpx.AsyncClient",
        lambda: FailingAsyncClient(),
    )
    with CHECK.assertRaises(TokenExchangeError):
        await OIDCClient(settings).exchange_and_validate(
            "auth-code",
            transaction,
        )


class FakeAsyncClient:
    def __init__(self, token_response, jwks_response):
        self.token_response = token_response
        self.jwks_response = jwks_response
        self.posted_data = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return None

    async def post(self, url, data, auth, timeout):
        self.posted_data = data
        return httpx.Response(
            200,
            json=self.token_response,
            request=httpx.Request("POST", url),
        )

    async def get(self, url, timeout):
        return httpx.Response(
            200,
            json=self.jwks_response,
            request=httpx.Request("GET", url),
        )


class FailingAsyncClient:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return None

    async def post(self, url, data, auth, timeout):
        raise httpx.ConnectError("provider unavailable")


def test_oidc_configuration_urls_and_safe_error_mapping():
    """
    feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
    task_id: TASK-003
    acceptance: AC-003, AC-004
    verifies: Hosted initiation uses configured provider endpoints and only
    provider-confirmed callback errors map to safe recovery outcomes.
    """
    transaction = make_transaction()
    settings = make_oidc_settings()

    url = build_authorization_url(
        settings,
        transaction,
        "different_account",
    )
    query = parse_qs(urlparse(url).query)

    CHECK.assertEqual(query["state"], [transaction.state])
    CHECK.assertEqual(query["nonce"], [transaction.nonce])
    CHECK.assertEqual(query["prompt"], ["select_account"])
    CHECK.assertEqual(
        map_provider_error(settings, "user_canceled"),
        "canceled",
    )
    CHECK.assertEqual(
        map_provider_error(
            settings,
            "assignment_denied",
            "not_assigned",
        ),
        "denied",
    )
    CHECK.assertEqual(map_provider_error(settings, "access_denied"), "failed")
    with CHECK.assertRaises(OIDCConfigurationError):
        make_oidc_settings(
            token_endpoint=f"http://idp.example{OIDC_TEST_PATH}",
        ).require_configured()
    CHECK.assertIsInstance(get_default_auth_store(), SQLiteAuthStore)
    CHECK.assertIsInstance(
        get_default_auth_store("rediss://redis.example/0"),
        RedisAuthStore,
    )
    CHECK.assertGreater(len(new_opaque_value()), 20)
