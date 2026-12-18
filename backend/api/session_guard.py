"""FastAPI session guards for protected application content."""

from __future__ import annotations

import secrets
from functools import lru_cache
from time import time
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Request, Response, status
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from api.auth_store import (
    AuthStore,
    SessionRecord,
    StoreUnavailableError,
    get_default_auth_store,
)
from api.auth_telemetry import emit_auth_event, emit_dependency_failure

_DEFAULT_OUTCOME_SIGNING_SECRET = secrets.token_urlsafe(32)


class AuthSettings(BaseSettings):
    """Runtime authentication settings."""

    model_config = SettingsConfigDict(extra="ignore")

    session_cookie_name: str = Field(
        "internal_app_session",
        validation_alias="SESSION_COOKIE_NAME",
    )
    browser_cookie_name: str = Field(
        "internal_auth_browser",
        validation_alias="AUTH_BROWSER_COOKIE_NAME",
    )
    session_idle_seconds: int = Field(
        1800,
        gt=0,
        validation_alias="SESSION_IDLE_SECONDS",
    )
    session_absolute_seconds: int = Field(
        28800,
        gt=0,
        validation_alias="SESSION_ABSOLUTE_SECONDS",
    )
    transaction_ttl_seconds: int = Field(
        300,
        gt=0,
        validation_alias="AUTH_TRANSACTION_TTL_SECONDS",
    )
    cookie_secure: bool = Field(
        True,
        validation_alias="AUTH_COOKIE_SECURE",
    )
    cookie_same_site: Literal["lax", "strict", "none"] = Field(
        "lax",
        validation_alias="AUTH_COOKIE_SAMESITE",
    )
    store_redis_url: str | None = Field(
        None,
        validation_alias="AUTH_STORE_REDIS_URL",
    )
    store_sqlite_path: str = Field(
        "backend_auth_store.sqlite3",
        validation_alias="AUTH_STORE_SQLITE_PATH",
    )
    app_environment: str = Field(
        "local",
        validation_alias="AUTH_APP_ENVIRONMENT",
    )
    outcome_signing_secret: str | None = Field(
        None,
        validation_alias="AUTH_OUTCOME_SIGNING_SECRET",
    )

    @field_validator(
        "session_cookie_name",
        "browser_cookie_name",
        "store_sqlite_path",
        "app_environment",
    )
    @classmethod
    def require_non_empty_text(cls, value: str) -> str:
        """Reject empty auth setting values."""
        if not value.strip():
            raise ValueError("must not be empty")
        return value

    @field_validator("outcome_signing_secret")
    @classmethod
    def reject_blank_optional_text(cls, value: str | None) -> str | None:
        """Treat blank optional secret values as missing configuration."""
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("session_absolute_seconds")
    @classmethod
    def require_absolute_limit_at_least_idle(
        cls,
        value: int,
        info,
    ) -> int:
        """Ensure idle renewal cannot exceed the absolute deadline."""
        idle_limit = info.data.get("session_idle_seconds")
        if idle_limit is not None and value < idle_limit:
            raise ValueError(
                "SESSION_ABSOLUTE_SECONDS must be at least "
                "SESSION_IDLE_SECONDS",
            )
        return value

    @field_validator("cookie_same_site", mode="before")
    @classmethod
    def normalize_cookie_same_site(cls, value: str) -> str:
        """Accept common environment casing for SameSite values."""
        return value.lower()

    @field_validator("app_environment")
    @classmethod
    def normalize_app_environment(cls, value: str) -> str:
        """Normalize deployment environment labels from configuration."""
        return value.strip().lower()

    @model_validator(mode="after")
    def require_stable_outcome_signing_secret(self) -> AuthSettings:
        """Require stable login outcome signing outside local preview."""
        if self.outcome_signing_secret is not None:
            return self
        if self.app_environment == "local":
            self.outcome_signing_secret = _DEFAULT_OUTCOME_SIGNING_SECRET
            return self
        raise ValueError(
            "AUTH_OUTCOME_SIGNING_SECRET is required outside local preview",
        )


_AUTH_STORE: AuthStore | None = None


@lru_cache(maxsize=1)
def get_auth_settings() -> AuthSettings:
    """Return validated runtime authentication settings."""
    return AuthSettings()


async def get_auth_store() -> AuthStore:
    """Return the configured shared auth store."""
    global _AUTH_STORE
    if _AUTH_STORE is None:
        settings = get_auth_settings()
        _AUTH_STORE = get_default_auth_store(
            redis_url=settings.store_redis_url,
            sqlite_path=settings.store_sqlite_path,
        )
    return _AUTH_STORE


async def require_api_session(
    request: Request,
    store: Annotated[AuthStore, Depends(get_auth_store)],
) -> SessionRecord:
    """Require a valid application session for protected APIs."""
    session = await read_session_from_request(request, store)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="unauthenticated",
        )
    return session


async def read_session_from_request(
    request: Request,
    store: AuthStore,
) -> SessionRecord | None:
    """Read, validate, and renew the request session."""
    settings = get_auth_settings()
    session_id = request.cookies.get(settings.session_cookie_name)
    if not session_id:
        return None
    try:
        return await store.validate_session(
            session_id,
            settings.session_idle_seconds,
        )
    except StoreUnavailableError:
        emit_dependency_failure(request, "redis")
        emit_auth_event(
            "auth.session.unavailable",
            request,
            labels={"dependency": "redis"},
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="auth_store_unavailable",
        ) from None


async def issue_session(
    store: AuthStore,
    issuer: str,
    subject: str,
    now: float | None = None,
) -> SessionRecord:
    """Create and persist a new opaque application session."""
    from api.auth_store import new_opaque_value

    settings = get_auth_settings()
    issued_at = now or time()
    session = SessionRecord(
        session_id=new_opaque_value(),
        issuer=issuer,
        subject=subject,
        created_at=issued_at,
        idle_expires_at=issued_at + settings.session_idle_seconds,
        absolute_expires_at=issued_at + settings.session_absolute_seconds,
        last_seen_at=issued_at,
    )
    await store.create_session(session)
    return session


def set_session_cookie(response: Response, session: SessionRecord) -> None:
    """Attach a persisted session cookie to the response."""
    settings = get_auth_settings()
    response.set_cookie(
        settings.session_cookie_name,
        session.session_id,
        max_age=max(1, int(session.absolute_expires_at - time())),
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_same_site,
        path="/",
    )


def set_browser_binding_cookie(response: Response, binding: str) -> None:
    """Attach an opaque browser binding cookie for auth transactions."""
    settings = get_auth_settings()
    response.set_cookie(
        settings.browser_cookie_name,
        binding,
        max_age=settings.transaction_ttl_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_same_site,
        path="/api/auth",
    )
