"""FastAPI entrypoint for the login feature preview scaffold."""

from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from api.auth_routes import router as auth_router
from api.auth_store import AuthStore, SessionRecord
from api.auth_telemetry import auth_telemetry_middleware
from api.session_guard import (
    get_auth_store,
    read_session_from_request,
    require_api_session,
)


class HealthResponse(BaseModel):
    """Public health response for local preview smoke checks."""

    status: str


class HomeDataResponse(BaseModel):
    """Protected shared Home data."""

    title: str
    subject: str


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
app.middleware("http")(auth_telemetry_middleware)
app.include_router(auth_router)


@app.get(
    "/api/health",
    response_model=HealthResponse,
    summary="Health check",
    tags=["health"],
)
async def get_health() -> HealthResponse:
    """Return public scaffold health without identity-provider readiness."""
    return HealthResponse(status="ok")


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
