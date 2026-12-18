"""FastAPI entrypoint for the login feature preview scaffold."""

from base64 import urlsafe_b64encode
from hashlib import sha256
from time import time
from typing import Annotated
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from api.auth_store import (
    AuthStore,
    AuthTransaction,
    SessionRecord,
    StoreUnavailableError,
    TransactionRejectedError,
    new_opaque_value,
)
from api.session_guard import (
    get_auth_settings,
    get_auth_store,
    issue_session,
    read_session_from_request,
    require_api_session,
    set_browser_binding_cookie,
    set_session_cookie,
)


class HealthResponse(BaseModel):
    """Public health response for local preview smoke checks."""

    status: str


class HomeDataResponse(BaseModel):
    """Protected shared Home data."""

    title: str
    subject: str


ALLOWED_AUTH_INTENTS = {
    "sign_in",
    "retry",
    "different_account",
}
LOGIN_PAGE = """
<!doctype html>
<html lang="en">
  <head><title>Internal application sign in</title></head>
  <body>
    <main>
      <h1>Internal application</h1>
      <a href="/api/auth/start?intent=sign_in">Sign in</a>
    </main>
  </body>
</html>
"""
HOME_PAGE_TEMPLATE = """
<!doctype html>
<html lang="en">
  <head><title>Shared Home</title></head>
  <body>
    <main>
      <h1>Shared Home</h1>
      <p>Signed in as {subject}</p>
    </main>
  </body>
</html>
"""

app = FastAPI(
    title="Internal Application Login API",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


@app.get(
    "/api/health",
    response_model=HealthResponse,
    summary="Health check",
    tags=["health"],
)
async def get_health() -> HealthResponse:
    """Return public scaffold health without identity-provider readiness."""
    return HealthResponse(status="ok")


@app.get("/login", response_class=HTMLResponse, tags=["auth"])
async def get_login() -> HTMLResponse:
    """Return the public login surface without protected content."""
    return HTMLResponse(LOGIN_PAGE)


@app.get("/api/auth/start", tags=["auth"])
async def start_auth(
    request: Request,
    store: Annotated[AuthStore, Depends(get_auth_store)],
    intent: str = "sign_in",
) -> Response:
    """Create a browser-bound transaction before provider navigation."""
    if intent not in ALLOWED_AUTH_INTENTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="unsupported_intent",
        )

    settings = get_auth_settings()
    browser_binding = request.cookies.get(settings.browser_cookie_name)
    if not browser_binding:
        browser_binding = new_opaque_value()

    now = time()
    state = new_opaque_value()
    transaction = AuthTransaction(
        browser_binding=browser_binding,
        state=state,
        nonce=new_opaque_value(),
        pkce_verifier=new_opaque_value(),
        expires_at=now + settings.transaction_ttl_seconds,
    )
    try:
        await store.create_transaction(transaction)
    except StoreUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="auth_store_unavailable",
        ) from exc

    authorization_endpoint = request.app.state.oidc_authorization_endpoint
    client_id = request.app.state.oidc_client_id
    redirect_uri = request.app.state.oidc_redirect_uri
    if not authorization_endpoint or not client_id or not redirect_uri:
        response = JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "identity_provider_not_configured"},
        )
        set_browser_binding_cookie(response, browser_binding)
        return response

    challenge = urlsafe_b64encode(
        sha256(transaction.pkce_verifier.encode("ascii")).digest(),
    ).rstrip(b"=").decode("ascii")
    query = urlencode(
        {
            "client_id": client_id,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "nonce": transaction.nonce,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid",
            "state": state,
        },
    )
    response = RedirectResponse(
        f"{authorization_endpoint}?{query}",
        status_code=status.HTTP_303_SEE_OTHER,
    )
    set_browser_binding_cookie(response, browser_binding)
    return response


@app.get("/api/auth/callback", tags=["auth"])
async def auth_callback(
    request: Request,
    state: str,
    store: Annotated[AuthStore, Depends(get_auth_store)],
    code: str | None = None,
    error: str | None = None,
) -> Response:
    """Consume the transaction before handling provider callback results."""
    settings = get_auth_settings()
    browser_binding = request.cookies.get(settings.browser_cookie_name)
    if not browser_binding:
        return RedirectResponse(
            "/login",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    try:
        await store.consume_transaction(state, browser_binding)
    except StoreUnavailableError:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "auth_store_unavailable"},
        )
    except TransactionRejectedError:
        return RedirectResponse(
            "/login",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if error or not code:
        return RedirectResponse(
            "/login",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    verified_issuer = request.app.state.oidc_verified_issuer
    verified_subject = request.app.state.oidc_verified_subject
    if not verified_issuer or not verified_subject:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "identity_provider_not_configured"},
        )

    try:
        session = await issue_session(store, verified_issuer, verified_subject)
    except StoreUnavailableError:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "auth_store_unavailable"},
        )
    response = RedirectResponse("/home", status_code=status.HTTP_303_SEE_OTHER)
    set_session_cookie(response, session)
    return response


@app.get("/home", response_class=HTMLResponse, tags=["home"])
async def get_home(
    request: Request,
    store: Annotated[AuthStore, Depends(get_auth_store)],
) -> Response:
    """Serve Home only after FastAPI verifies the local session."""
    try:
        session = await read_session_from_request(request, store)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_503_SERVICE_UNAVAILABLE:
            return HTMLResponse(
                "<main><h1>Service unavailable</h1></main>",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        raise
    if session is None:
        return RedirectResponse(
            "/login",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return HTMLResponse(HOME_PAGE_TEMPLATE.format(subject=session.subject))


@app.get(
    "/api/home",
    response_model=HomeDataResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Unauthenticated"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": "Auth store unavailable",
        },
    },
    tags=["home"],
)
async def get_home_data(
    session: Annotated[SessionRecord, Depends(require_api_session)],
) -> HomeDataResponse:
    """Return protected shared Home data for a verified local session."""
    return HomeDataResponse(title="Shared Home", subject=session.subject)


app.state.oidc_authorization_endpoint = None
app.state.oidc_client_id = None
app.state.oidc_redirect_uri = None
app.state.oidc_verified_issuer = None
app.state.oidc_verified_subject = None
