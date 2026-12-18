"""OIDC provider integration for hosted company sign-in."""

from __future__ import annotations

from base64 import urlsafe_b64encode
from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Literal
from urllib.parse import urlencode, urlparse

import httpx
import jwt
from jwt import InvalidTokenError, PyJWK
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from api.auth_store import AuthTransaction

AuthIntent = Literal["sign_in", "retry", "different_account"]
LoginOutcome = Literal["canceled", "denied", "failed"]

ALLOWED_AUTH_INTENTS: set[str] = {
    "sign_in",
    "retry",
    "different_account",
}
SAFE_LOGIN_OUTCOMES: set[str] = {
    "canceled",
    "denied",
    "failed",
}


class OIDCConfigurationError(RuntimeError):
    """Raised when required provider configuration is missing or unsafe."""


class TokenExchangeError(RuntimeError):
    """Raised when the provider token exchange cannot be trusted."""


class IDTokenValidationError(RuntimeError):
    """Raised when a returned ID token is invalid for this client."""


@dataclass(frozen=True)
class VerifiedIdentity:
    """Validated identity trusted only after ID token verification."""

    issuer: str
    subject: str


class OIDCSettings(BaseSettings):
    """Runtime settings for the hosted assignment-restricted OIDC client."""

    model_config = SettingsConfigDict(extra="ignore", populate_by_name=True)

    issuer: str | None = Field(None, validation_alias="OIDC_ISSUER")
    client_id: str | None = Field(None, validation_alias="OIDC_CLIENT_ID")
    client_secret: str | None = Field(
        None,
        validation_alias="OIDC_CLIENT_SECRET",
    )
    authorization_endpoint: str | None = Field(
        None,
        validation_alias="OIDC_AUTHORIZATION_ENDPOINT",
    )
    token_endpoint: str | None = Field(
        None,
        validation_alias="OIDC_TOKEN_ENDPOINT",
    )
    jwks_uri: str | None = Field(None, validation_alias="OIDC_JWKS_URI")
    redirect_uri: str | None = Field(
        None,
        validation_alias="OIDC_REDIRECT_URI",
    )
    scope: str = Field("openid", validation_alias="OIDC_SCOPE")
    allowed_algorithms: str = Field(
        "RS256",
        validation_alias="OIDC_ALLOWED_ALGORITHMS",
    )
    account_selection_prompt: str = Field(
        "select_account",
        validation_alias="OIDC_ACCOUNT_SELECTION_PROMPT",
    )
    cancellation_errors: str = Field(
        "",
        validation_alias="OIDC_CANCELLATION_ERRORS",
    )
    assignment_denial_error: str | None = Field(
        None,
        validation_alias="OIDC_ASSIGNMENT_DENIAL_ERROR",
    )
    assignment_denial_description: str | None = Field(
        None,
        validation_alias="OIDC_ASSIGNMENT_DENIAL_DESCRIPTION",
    )
    request_timeout_seconds: float = Field(
        5.0,
        gt=0,
        validation_alias="OIDC_REQUEST_TIMEOUT_SECONDS",
    )

    @field_validator(
        "issuer",
        "client_id",
        "client_secret",
        "authorization_endpoint",
        "token_endpoint",
        "jwks_uri",
        "redirect_uri",
        "scope",
        "allowed_algorithms",
        "account_selection_prompt",
        "cancellation_errors",
        "assignment_denial_error",
        "assignment_denial_description",
    )
    @classmethod
    def reject_blank_text(cls, value: str | None) -> str | None:
        """Treat blank environment values as absent configuration."""
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    def require_configured(self) -> None:
        """Require the complete server-side provider configuration."""
        required = {
            "OIDC_ISSUER": self.issuer,
            "OIDC_CLIENT_ID": self.client_id,
            "OIDC_CLIENT_SECRET": self.client_secret,
            "OIDC_AUTHORIZATION_ENDPOINT": self.authorization_endpoint,
            "OIDC_TOKEN_ENDPOINT": self.token_endpoint,
            "OIDC_JWKS_URI": self.jwks_uri,
            "OIDC_REDIRECT_URI": self.redirect_uri,
        }
        missing = [name for name, value in required.items() if value is None]
        if missing:
            raise OIDCConfigurationError("identity provider not configured")
        for name, value in (
            ("OIDC_AUTHORIZATION_ENDPOINT", self.authorization_endpoint),
            ("OIDC_TOKEN_ENDPOINT", self.token_endpoint),
            ("OIDC_JWKS_URI", self.jwks_uri),
        ):
            if not _is_https_url(value):
                raise OIDCConfigurationError(f"{name} must use HTTPS")

    def algorithm_list(self) -> list[str]:
        """Return configured ID-token algorithms without empty entries."""
        return [
            item.strip()
            for item in self.allowed_algorithms.split(",")
            if item.strip()
        ]

    def cancellation_error_set(self) -> set[str]:
        """Return provider error codes treated as verified cancellation."""
        if not self.cancellation_errors:
            return set()
        return {
            item.strip()
            for item in self.cancellation_errors.split(",")
            if item.strip()
        }


def build_authorization_url(
    settings: OIDCSettings,
    transaction: AuthTransaction,
    intent: str,
) -> str:
    """Build the configured provider redirect for a fresh transaction."""
    settings.require_configured()
    query: dict[str, str] = {
        "client_id": _required(settings.client_id),
        "code_challenge": _pkce_challenge(transaction.pkce_verifier),
        "code_challenge_method": "S256",
        "nonce": transaction.nonce,
        "redirect_uri": _required(settings.redirect_uri),
        "response_type": "code",
        "scope": settings.scope,
        "state": transaction.state,
    }
    if intent == "different_account":
        query["prompt"] = settings.account_selection_prompt
    return f"{settings.authorization_endpoint}?{urlencode(query)}"


def map_provider_error(
    settings: OIDCSettings,
    error: str | None,
    error_description: str | None = None,
) -> LoginOutcome:
    """Map provider callback errors to safe application outcomes."""
    if (
        settings.assignment_denial_error
        and error == settings.assignment_denial_error
        and _description_matches(settings, error_description)
    ):
        return "denied"
    if error and error in settings.cancellation_error_set():
        return "canceled"
    return "failed"


class OIDCClient:
    """Back-channel OIDC client for token exchange and ID-token validation."""

    def __init__(self, settings: OIDCSettings) -> None:
        self.settings = settings

    async def exchange_and_validate(
        self,
        code: str,
        transaction: AuthTransaction,
    ) -> VerifiedIdentity:
        """Exchange a code with PKCE and validate the returned ID token."""
        self.settings.require_configured()
        token_data = await self._exchange_code(code, transaction.pkce_verifier)
        id_token = token_data.get("id_token")
        if not isinstance(id_token, str) or not id_token:
            raise TokenExchangeError("provider response did not include token")
        return await self._validate_id_token(id_token, transaction.nonce)

    async def _exchange_code(
        self,
        code: str,
        pkce_verifier: str,
    ) -> dict[str, Any]:
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": _required(self.settings.redirect_uri),
            "code_verifier": pkce_verifier,
        }
        auth = (
            _required(self.settings.client_id),
            _required(self.settings.client_secret),
        )
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    _required(self.settings.token_endpoint),
                    data=data,
                    auth=auth,
                    timeout=self.settings.request_timeout_seconds,
                )
        except httpx.HTTPError as exc:
            raise TokenExchangeError("token exchange failed") from exc
        if response.status_code != 200:
            raise TokenExchangeError("token exchange rejected")
        try:
            token_data = response.json()
        except ValueError as exc:
            raise TokenExchangeError("token response was not JSON") from exc
        if not isinstance(token_data, dict):
            raise TokenExchangeError("token response was not an object")
        return token_data

    async def _validate_id_token(
        self,
        id_token: str,
        expected_nonce: str,
    ) -> VerifiedIdentity:
        try:
            header = jwt.get_unverified_header(id_token)
        except InvalidTokenError as exc:
            raise IDTokenValidationError("invalid token header") from exc
        key = await self._select_signing_key(header)
        try:
            claims = jwt.decode(
                id_token,
                key=key,
                algorithms=self.settings.algorithm_list(),
                audience=_required(self.settings.client_id),
                issuer=_required(self.settings.issuer),
                options={"require": ["exp", "iat", "nonce", "sub"]},
            )
        except InvalidTokenError as exc:
            raise IDTokenValidationError("invalid id token") from exc
        if claims.get("nonce") != expected_nonce:
            raise IDTokenValidationError("nonce mismatch")
        subject = claims.get("sub")
        issuer = claims.get("iss")
        if not isinstance(subject, str) or not isinstance(issuer, str):
            raise IDTokenValidationError("missing identity claims")
        return VerifiedIdentity(issuer=issuer, subject=subject)

    async def _select_signing_key(self, header: dict[str, Any]) -> Any:
        kid = header.get("kid")
        alg = header.get("alg")
        if (
            not isinstance(alg, str)
            or alg not in self.settings.algorithm_list()
        ):
            raise IDTokenValidationError("unexpected token algorithm")
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    _required(self.settings.jwks_uri),
                    timeout=self.settings.request_timeout_seconds,
                )
                response.raise_for_status()
                jwks = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise IDTokenValidationError("jwks retrieval failed") from exc
        keys = jwks.get("keys") if isinstance(jwks, dict) else None
        if not isinstance(keys, list) or not keys:
            raise IDTokenValidationError("jwks was empty")
        for key_data in keys:
            if not isinstance(key_data, dict):
                continue
            if kid is None or key_data.get("kid") == kid:
                return PyJWK.from_dict(key_data).key
        raise IDTokenValidationError("signing key not found")


def _description_matches(
    settings: OIDCSettings,
    error_description: str | None,
) -> bool:
    expected = settings.assignment_denial_description
    return expected is None or error_description == expected


def _pkce_challenge(verifier: str) -> str:
    digest = sha256(verifier.encode("ascii")).digest()
    return urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _is_https_url(value: str | None) -> bool:
    return bool(value and urlparse(value).scheme == "https")


def _required(value: str | None) -> str:
    if value is None:
        raise OIDCConfigurationError("identity provider not configured")
    return value
