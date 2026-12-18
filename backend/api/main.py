"""FastAPI entrypoint for the login feature preview scaffold."""

from fastapi import FastAPI
from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Public health response for local preview smoke checks."""

    status: str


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
