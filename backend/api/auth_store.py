"""Shared authentication transaction and session persistence."""

from __future__ import annotations

import json
import secrets
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path
from time import time
from typing import Any, Protocol

from starlette.concurrency import run_in_threadpool


class StoreUnavailableError(RuntimeError):
    """Raised when the shared authentication store cannot be reached."""


class TransactionRejectedError(RuntimeError):
    """Raised when an auth transaction is missing, expired, or consumed."""


@dataclass(frozen=True)
class AuthTransaction:
    """Minimum material needed to complete an OIDC callback."""

    browser_binding: str
    state: str
    nonce: str
    pkce_verifier: str
    expires_at: float
    consumed_at: float | None = None


@dataclass(frozen=True)
class SessionRecord:
    """Persisted application session without provider tokens."""

    session_id: str
    issuer: str
    subject: str
    created_at: float
    idle_expires_at: float
    absolute_expires_at: float
    last_seen_at: float


class AuthStore(Protocol):
    """Persistence operations required by auth routes and guards."""

    async def create_transaction(
        self,
        transaction: AuthTransaction,
    ) -> None:
        """Persist a browser-bound authorization transaction."""

    async def consume_transaction(
        self,
        state: str,
        browser_binding: str,
        now: float | None = None,
    ) -> AuthTransaction:
        """Atomically consume a matching transaction exactly once."""

    async def create_session(self, session: SessionRecord) -> None:
        """Persist a validated application session."""

    async def validate_session(
        self,
        session_id: str,
        idle_seconds: int,
        now: float | None = None,
    ) -> SessionRecord | None:
        """Return and renew a valid session or return None."""


class SQLiteAuthStore:
    """Local fallback store used when Redis is not configured."""

    def __init__(self, database_path: str) -> None:
        self.database_path = database_path

    async def create_transaction(
        self,
        transaction: AuthTransaction,
    ) -> None:
        await run_in_threadpool(self._create_transaction, transaction)

    async def consume_transaction(
        self,
        state: str,
        browser_binding: str,
        now: float | None = None,
    ) -> AuthTransaction:
        return await run_in_threadpool(
            self._consume_transaction,
            state,
            browser_binding,
            now or time(),
        )

    async def create_session(self, session: SessionRecord) -> None:
        await run_in_threadpool(self._create_session, session)

    async def validate_session(
        self,
        session_id: str,
        idle_seconds: int,
        now: float | None = None,
    ) -> SessionRecord | None:
        return await run_in_threadpool(
            self._validate_session,
            session_id,
            idle_seconds,
            now or time(),
        )

    def _connect(self) -> sqlite3.Connection:
        try:
            path = Path(self.database_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.database_path)
            connection.row_factory = sqlite3.Row
            self._ensure_schema(connection)
        except sqlite3.Error as exc:
            raise StoreUnavailableError("auth store unavailable") from exc
        return connection

    def _ensure_schema(self, connection: sqlite3.Connection) -> None:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS auth_transaction (
                state TEXT PRIMARY KEY,
                browser_binding TEXT NOT NULL,
                nonce TEXT NOT NULL,
                pkce_verifier TEXT NOT NULL,
                expires_at REAL NOT NULL,
                consumed_at REAL
            )
            """,
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS auth_session (
                session_id TEXT PRIMARY KEY,
                issuer TEXT NOT NULL,
                subject TEXT NOT NULL,
                created_at REAL NOT NULL,
                idle_expires_at REAL NOT NULL,
                absolute_expires_at REAL NOT NULL,
                last_seen_at REAL NOT NULL
            )
            """,
        )
        connection.commit()

    def _create_transaction(self, transaction: AuthTransaction) -> None:
        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    INSERT OR REPLACE INTO auth_transaction (
                        state,
                        browser_binding,
                        nonce,
                        pkce_verifier,
                        expires_at,
                        consumed_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        transaction.state,
                        transaction.browser_binding,
                        transaction.nonce,
                        transaction.pkce_verifier,
                        transaction.expires_at,
                        transaction.consumed_at,
                    ),
                )
        except sqlite3.Error as exc:
            raise StoreUnavailableError("auth store unavailable") from exc

    def _consume_transaction(
        self,
        state: str,
        browser_binding: str,
        now: float,
    ) -> AuthTransaction:
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    """
                    SELECT state, browser_binding, nonce, pkce_verifier,
                           expires_at, consumed_at
                    FROM auth_transaction
                    WHERE state = ?
                    """,
                    (state,),
                ).fetchone()
                if row is None:
                    raise TransactionRejectedError("transaction missing")
                if row["browser_binding"] != browser_binding:
                    raise TransactionRejectedError("transaction mismatch")
                if row["consumed_at"] is not None:
                    raise TransactionRejectedError("transaction consumed")
                if float(row["expires_at"]) <= now:
                    connection.execute(
                        "DELETE FROM auth_transaction WHERE state = ?",
                        (state,),
                    )
                    raise TransactionRejectedError("transaction expired")
                consumed_at = now
                connection.execute(
                    """
                    UPDATE auth_transaction
                    SET consumed_at = ?
                    WHERE state = ? AND consumed_at IS NULL
                    """,
                    (consumed_at, state),
                )
                return AuthTransaction(
                    browser_binding=row["browser_binding"],
                    state=row["state"],
                    nonce=row["nonce"],
                    pkce_verifier=row["pkce_verifier"],
                    expires_at=float(row["expires_at"]),
                    consumed_at=consumed_at,
                )
        except TransactionRejectedError:
            raise
        except sqlite3.Error as exc:
            raise StoreUnavailableError("auth store unavailable") from exc

    def _create_session(self, session: SessionRecord) -> None:
        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    INSERT INTO auth_session (
                        session_id,
                        issuer,
                        subject,
                        created_at,
                        idle_expires_at,
                        absolute_expires_at,
                        last_seen_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session.session_id,
                        session.issuer,
                        session.subject,
                        session.created_at,
                        session.idle_expires_at,
                        session.absolute_expires_at,
                        session.last_seen_at,
                    ),
                )
        except sqlite3.Error as exc:
            raise StoreUnavailableError("auth store unavailable") from exc

    def _validate_session(
        self,
        session_id: str,
        idle_seconds: int,
        now: float,
    ) -> SessionRecord | None:
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    """
                    SELECT session_id, issuer, subject, created_at,
                           idle_expires_at, absolute_expires_at, last_seen_at
                    FROM auth_session
                    WHERE session_id = ?
                    """,
                    (session_id,),
                ).fetchone()
                if row is None:
                    return None
                if (
                    float(row["idle_expires_at"]) <= now
                    or float(row["absolute_expires_at"]) <= now
                ):
                    connection.execute(
                        "DELETE FROM auth_session WHERE session_id = ?",
                        (session_id,),
                    )
                    return None

                absolute_expires_at = float(row["absolute_expires_at"])
                idle_expires_at = min(now + idle_seconds, absolute_expires_at)
                connection.execute(
                    """
                    UPDATE auth_session
                    SET idle_expires_at = ?, last_seen_at = ?
                    WHERE session_id = ?
                    """,
                    (idle_expires_at, now, session_id),
                )
                return SessionRecord(
                    session_id=row["session_id"],
                    issuer=row["issuer"],
                    subject=row["subject"],
                    created_at=float(row["created_at"]),
                    idle_expires_at=idle_expires_at,
                    absolute_expires_at=absolute_expires_at,
                    last_seen_at=now,
                )
        except sqlite3.Error as exc:
            raise StoreUnavailableError("auth store unavailable") from exc


class RedisAuthStore:
    """Redis-backed shared auth store for hosted environments."""

    _CONSUME_SCRIPT = """
    local raw = redis.call('GET', KEYS[1])
    if not raw then
        return {'missing'}
    end
    local item = cjson.decode(raw)
    if item['browser_binding'] ~= ARGV[1] then
        return {'mismatch'}
    end
    if tonumber(item['expires_at']) <= tonumber(ARGV[2]) then
        redis.call('DEL', KEYS[1])
        return {'expired'}
    end
    redis.call('DEL', KEYS[1])
    return {'ok', raw}
    """

    _VALIDATE_SCRIPT = """
    local raw = redis.call('GET', KEYS[1])
    if not raw then
        return {'missing'}
    end
    local item = cjson.decode(raw)
    local now = tonumber(ARGV[1])
    if tonumber(item['idle_expires_at']) <= now
        or tonumber(item['absolute_expires_at']) <= now then
        redis.call('DEL', KEYS[1])
        return {'expired'}
    end
    local idle_expires_at = now + tonumber(ARGV[2])
    if idle_expires_at > tonumber(item['absolute_expires_at']) then
        idle_expires_at = tonumber(item['absolute_expires_at'])
    end
    item['idle_expires_at'] = idle_expires_at
    item['last_seen_at'] = now
    redis.call('SET', KEYS[1], cjson.encode(item), 'EXAT',
        math.ceil(tonumber(item['absolute_expires_at'])))
    return {'ok', cjson.encode(item)}
    """

    def __init__(self, redis_url: str) -> None:
        self.redis_url = redis_url
        self._client: Any | None = None

    async def create_transaction(
        self,
        transaction: AuthTransaction,
    ) -> None:
        client = await self._get_client()
        ttl = max(1, int(transaction.expires_at - time()))
        await self._redis_call(
            client.set,
            self._transaction_key(transaction.state),
            json.dumps(asdict(transaction)),
            ex=ttl,
        )

    async def consume_transaction(
        self,
        state: str,
        browser_binding: str,
        now: float | None = None,
    ) -> AuthTransaction:
        client = await self._get_client()
        result = await self._redis_call(
            client.eval,
            self._CONSUME_SCRIPT,
            1,
            self._transaction_key(state),
            browser_binding,
            str(now or time()),
        )
        status = self._decode_status(result[0])
        if status != "ok":
            raise TransactionRejectedError(f"transaction {status}")
        data = json.loads(self._decode_status(result[1]))
        return AuthTransaction(**data)

    async def create_session(self, session: SessionRecord) -> None:
        client = await self._get_client()
        ttl = max(1, int(session.absolute_expires_at - time()))
        await self._redis_call(
            client.set,
            self._session_key(session.session_id),
            json.dumps(asdict(session)),
            ex=ttl,
        )

    async def validate_session(
        self,
        session_id: str,
        idle_seconds: int,
        now: float | None = None,
    ) -> SessionRecord | None:
        client = await self._get_client()
        result = await self._redis_call(
            client.eval,
            self._VALIDATE_SCRIPT,
            1,
            self._session_key(session_id),
            str(now or time()),
            str(idle_seconds),
        )
        status = self._decode_status(result[0])
        if status != "ok":
            return None
        data = json.loads(self._decode_status(result[1]))
        return SessionRecord(**data)

    async def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from redis.asyncio import from_url
        except ImportError as exc:
            raise StoreUnavailableError(
                "redis client dependency is unavailable",
            ) from exc
        try:
            self._client = from_url(
                self.redis_url,
                decode_responses=False,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            await self._client.ping()
        except Exception as exc:
            self._client = None
            raise StoreUnavailableError("auth store unavailable") from exc
        return self._client

    async def _redis_call(
        self,
        operation: Any,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        try:
            return await operation(*args, **kwargs)
        except Exception as exc:
            raise StoreUnavailableError("auth store unavailable") from exc

    def _transaction_key(self, state: str) -> str:
        return f"auth:transaction:{state}"

    def _session_key(self, session_id: str) -> str:
        return f"auth:session:{session_id}"

    def _decode_status(self, value: Any) -> str:
        if isinstance(value, bytes):
            return value.decode("utf-8")
        return str(value)


def get_default_auth_store(
    redis_url: str | None = None,
    sqlite_path: str = "backend_auth_store.sqlite3",
) -> AuthStore:
    """Return Redis storage when configured, else local SQLite fallback."""
    if redis_url:
        return RedisAuthStore(redis_url)
    return SQLiteAuthStore(sqlite_path)


def new_opaque_value() -> str:
    """Create an opaque identifier for auth state and sessions."""
    return secrets.token_urlsafe(32)
