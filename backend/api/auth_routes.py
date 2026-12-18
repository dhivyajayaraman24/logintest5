"""Authentication and login routes for the hosted OIDC flow."""

from __future__ import annotations

from base64 import urlsafe_b64encode
from hashlib import sha256
from hmac import compare_digest
from hmac import new as new_hmac
from time import time
from typing import Annotated
from urllib.parse import urlencode

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from fastapi.responses import HTMLResponse, RedirectResponse

from api.auth_store import (
    AuthStore,
    AuthTransaction,
    StoreUnavailableError,
    TransactionRejectedError,
    new_opaque_value,
)
from api.auth_telemetry import (
    elapsed_ms,
    emit_auth_event,
    emit_dependency_failure,
    start_timer,
)
from api.oidc import (
    ALLOWED_AUTH_INTENTS,
    SAFE_LOGIN_OUTCOMES,
    IDTokenValidationError,
    LoginOutcome,
    OIDCClient,
    OIDCConfigurationError,
    OIDCSettings,
    TokenExchangeError,
    build_authorization_url,
    map_provider_error,
)
from api.session_guard import (
    get_auth_settings,
    get_auth_store,
    issue_session,
    set_browser_binding_cookie,
    set_session_cookie,
)

router = APIRouter(tags=["auth"])

LOGIN_MESSAGES = {
    "canceled": "Sign-in was canceled. You can try again.",
    "denied": (
        "That company account is not assigned to this application. "
        "Try a different account."
    ),
    "failed": "Sign-in did not complete. Please try again.",
}


def get_oidc_settings() -> OIDCSettings:
    """Return provider settings for dependency overrides and routes."""
    return OIDCSettings()


def get_oidc_client(
    settings: Annotated[OIDCSettings, Depends(get_oidc_settings)],
) -> OIDCClient:
    """Return an OIDC client for server-side provider calls."""
    return OIDCClient(settings)


@router.get("/login", response_class=HTMLResponse)
async def get_login(
    outcome: str | None = None,
    recovery_token: str | None = None,
) -> HTMLResponse:
    """Return the public login surface using only safe app outcomes."""
    safe_outcome = (
        outcome
        if outcome in SAFE_LOGIN_OUTCOMES
        and _valid_recovery_token(outcome, recovery_token)
        else None
    )
    message = LOGIN_MESSAGES.get(safe_outcome or "")
    message_html = f'<p role="status">{message}</p>' if message else ""
    different_account_html = ""
    if safe_outcome == "denied":
        different_account_html = (
            '<a href="/api/auth/start?intent=different_account">'
            "Try a different account</a>"
        )
    return HTMLResponse(
        f"""
<!doctype html>
<html lang="en">
  <head><title>Internal application sign in</title></head>
  <body>
    <main>
      <h1>Internal application</h1>
      {message_html}
      <a href="/api/auth/start?intent=sign_in">Sign in</a>
      <a href="/api/auth/start?intent=retry">Retry</a>
      {different_account_html}
    </main>
  </body>
</html>
""",
    )


@router.get("/api/auth/start")
async def start_auth(
    request: Request,
    store: Annotated[AuthStore, Depends(get_auth_store)],
    settings: Annotated[OIDCSettings, Depends(get_oidc_settings)],
    intent: str = "sign_in",
) -> Response:
    """Persist a fresh browser-bound transaction before provider redirect."""
    started_at = start_timer()
    if intent not in ALLOWED_AUTH_INTENTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="unsupported_intent",
        )

    auth_settings = get_auth_settings()
    browser_binding = request.cookies.get(auth_settings.browser_cookie_name)
    if not browser_binding:
        browser_binding = new_opaque_value()

    now = time()
    transaction = AuthTransaction(
        browser_binding=browser_binding,
        state=new_opaque_value(),
        nonce=new_opaque_value(),
        pkce_verifier=new_opaque_value(),
        expires_at=now + auth_settings.transaction_ttl_seconds,
    )
    try:
        await store.create_transaction(transaction)
        redirect_url = build_authorization_url(settings, transaction, intent)
    except StoreUnavailableError:
        emit_dependency_failure(
            request,
            "redis",
            latency_ms=elapsed_ms(started_at),
        )
        emit_auth_event(
            "auth.start.failed",
            request,
            labels={"intent": intent, "outcome": "failed"},
            latency_ms=elapsed_ms(started_at),
        )
        response = _login_redirect("failed")
        set_browser_binding_cookie(response, browser_binding)
        return response
    except OIDCConfigurationError:
        emit_dependency_failure(
            request,
            "provider",
            latency_ms=elapsed_ms(started_at),
        )
        emit_auth_event(
            "auth.start.failed",
            request,
            labels={"intent": intent, "outcome": "failed"},
            latency_ms=elapsed_ms(started_at),
        )
        response = _login_redirect("failed")
        set_browser_binding_cookie(response, browser_binding)
        return response

    emit_auth_event(
        "auth.start.success",
        request,
        labels={"intent": intent, "outcome": "success"},
        latency_ms=elapsed_ms(started_at),
    )
    response = RedirectResponse(
        redirect_url,
        status_code=status.HTTP_303_SEE_OTHER,
    )
    set_browser_binding_cookie(response, browser_binding)
    return response


@router.get("/api/auth/callback")
async def auth_callback(
    request: Request,
    store: Annotated[AuthStore, Depends(get_auth_store)],
    oidc_client: Annotated[OIDCClient, Depends(get_oidc_client)],
    settings: Annotated[OIDCSettings, Depends(get_oidc_settings)],
    state: str | None = None,
    code: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
) -> Response:
    """Consume the matching transaction before handling callback data."""
    started_at = start_timer()
    transaction = await _consume_callback_transaction(request, store, state)
    if transaction is None:
        emit_auth_event(
            "auth.callback.invalid_transaction",
            request,
            labels={"outcome": "failed"},
            latency_ms=elapsed_ms(started_at),
        )
        return _login_redirect("failed")

    if error or not code:
        outcome = map_provider_error(settings, error, error_description)
        event_name = _callback_event_name(outcome)
        event_outcome = "incomplete" if outcome == "canceled" else outcome
        emit_auth_event(
            event_name,
            request,
            labels={"outcome": event_outcome},
            latency_ms=elapsed_ms(started_at),
        )
        return _login_redirect(
            outcome,
        )

    try:
        identity = await oidc_client.exchange_and_validate(code, transaction)
        session = await issue_session(
            store,
            identity.issuer,
            identity.subject,
        )
    except StoreUnavailableError:
        emit_dependency_failure(
            request,
            "redis",
            latency_ms=elapsed_ms(started_at),
        )
        emit_auth_event(
            "auth.callback.failed",
            request,
            labels={"outcome": "failed"},
            latency_ms=elapsed_ms(started_at),
        )
        return _login_redirect("failed")
    except (
        IDTokenValidationError,
        OIDCConfigurationError,
        TokenExchangeError,
    ):
        emit_dependency_failure(
            request,
            "provider",
            latency_ms=elapsed_ms(started_at),
        )
        emit_auth_event(
            "auth.callback.failed",
            request,
            labels={"outcome": "failed"},
            latency_ms=elapsed_ms(started_at),
        )
        return _login_redirect("failed")

    emit_auth_event(
        "auth.callback.success",
        request,
        labels={"outcome": "success"},
        latency_ms=elapsed_ms(started_at),
    )
    response = RedirectResponse("/home", status_code=status.HTTP_303_SEE_OTHER)
    set_session_cookie(response, session)
    return response


async def _consume_callback_transaction(
    request: Request,
    store: AuthStore,
    state: str | None,
) -> AuthTransaction | None:
    auth_settings = get_auth_settings()
    browser_binding = request.cookies.get(auth_settings.browser_cookie_name)
    if not browser_binding or not state:
        return None
    try:
        return await store.consume_transaction(state, browser_binding)
    except StoreUnavailableError:
        emit_dependency_failure(request, "redis")
        return None
    except TransactionRejectedError:
        return None


def _callback_event_name(outcome: LoginOutcome) -> str:
    if outcome == "denied":
        return "auth.callback.denied"
    if outcome == "canceled":
        return "auth.callback.incomplete"
    return "auth.callback.failed"


def _login_redirect(outcome: LoginOutcome) -> RedirectResponse:
    query = urlencode(
        {
            "outcome": outcome,
            "recovery_token": _sign_recovery_outcome(outcome),
        },
    )
    return RedirectResponse(
        f"/login?{query}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


def _sign_recovery_outcome(outcome: str) -> str:
    auth_settings = get_auth_settings()
    expires_at = int(time() + auth_settings.transaction_ttl_seconds)
    payload = f"{outcome}.{expires_at}"
    signature = _recovery_signature(payload)
    return f"{expires_at}.{signature}"


def _valid_recovery_token(
    outcome: str,
    recovery_token: str | None,
) -> bool:
    if recovery_token is None:
        return False
    try:
        expires_at_text, signature = recovery_token.split(".", 1)
        expires_at = int(expires_at_text)
    except ValueError:
        return False
    if expires_at <= int(time()):
        return False
    expected = _recovery_signature(f"{outcome}.{expires_at}")
    return compare_digest(signature, expected)


def _recovery_signature(payload: str) -> str:
    auth_settings = get_auth_settings()
    digest = new_hmac(
        auth_settings.outcome_signing_secret.encode("utf-8"),
        payload.encode("utf-8"),
        sha256,
    ).digest()
    return urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
