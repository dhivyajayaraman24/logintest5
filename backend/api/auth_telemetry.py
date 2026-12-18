"""Restricted, sanitized telemetry for company sign-in operations."""

from __future__ import annotations

import json
import logging
import secrets
from collections import defaultdict
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

from fastapi import Request, Response
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOGGER = logging.getLogger("api.auth.telemetry")

SAFE_EVENT_NAMES = {
    "auth.callback.denied",
    "auth.callback.failed",
    "auth.callback.incomplete",
    "auth.callback.invalid_transaction",
    "auth.callback.success",
    "auth.dependency.provider_failure",
    "auth.dependency.redis_failure",
    "auth.request.complete",
    "auth.session.unavailable",
    "auth.start.failed",
    "auth.start.success",
}
SAFE_LABEL_KEYS = {
    "dependency",
    "intent",
    "method",
    "outcome",
    "route",
    "status_code",
}
SAFE_INTENTS = {"different_account", "retry", "sign_in"}
SAFE_OUTCOMES = {"denied", "failed", "incomplete", "success"}


class TelemetrySettings(BaseSettings):
    """Runtime controls for restricted auth telemetry."""

    model_config = SettingsConfigDict(extra="ignore")

    enabled: bool = Field(True, validation_alias="AUTH_TELEMETRY_ENABLED")
    event_retention_days: int = Field(
        30,
        ge=1,
        le=400,
        validation_alias="AUTH_TELEMETRY_RETENTION_DAYS",
    )
    log_level: str = Field(
        "INFO",
        validation_alias="AUTH_TELEMETRY_LOG_LEVEL",
    )

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        """Accept standard logging level names from environment."""
        normalized = value.strip().upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
            raise ValueError("unsupported auth telemetry log level")
        return normalized


@dataclass
class MetricBucket:
    """Minimal in-process counters for platform log scraping."""

    count: int = 0
    latency_total_ms: float = 0.0
    latency_max_ms: float = 0.0

    def observe(self, latency_ms: float | None) -> None:
        """Record one event and optional duration."""
        self.count += 1
        if latency_ms is None:
            return
        self.latency_total_ms += latency_ms
        self.latency_max_ms = max(self.latency_max_ms, latency_ms)


@dataclass
class AuthMetrics:
    """Process-local login outcome and dependency counters."""

    buckets: dict[str, MetricBucket] = field(
        default_factory=lambda: defaultdict(MetricBucket),
    )

    def observe(
        self,
        event_name: str,
        labels: dict[str, str],
        latency_ms: float | None,
    ) -> None:
        """Record a metric using only non-identity labels."""
        label_text = ",".join(
            f"{key}={labels[key]}"
            for key in sorted(labels)
            if key in SAFE_LABEL_KEYS
        )
        self.buckets[f"{event_name}|{label_text}"].observe(latency_ms)


_METRICS = AuthMetrics()
_SETTINGS = TelemetrySettings()


def new_correlation_id() -> str:
    """Create an opaque request correlation ID unrelated to user state."""
    return secrets.token_urlsafe(18)


def start_timer() -> float:
    """Return a monotonic timer value for latency measurement."""
    return perf_counter()


def elapsed_ms(started_at: float) -> float:
    """Return elapsed milliseconds since the supplied timer value."""
    return round((perf_counter() - started_at) * 1000, 3)


def get_correlation_id(request: Request) -> str:
    """Return the request correlation ID created by middleware."""
    value = getattr(request.state, "auth_correlation_id", None)
    if isinstance(value, str) and value:
        return value
    value = new_correlation_id()
    request.state.auth_correlation_id = value
    return value


async def auth_telemetry_middleware(
    request: Request,
    call_next: Any,
) -> Response:
    """Attach safe correlation and emit request-level latency."""
    request.state.auth_correlation_id = new_correlation_id()
    started_at = start_timer()
    response = await call_next(request)
    route = _route_template(request)
    if route.startswith("/api/auth") or route in {"/home", "/api/home"}:
        emit_auth_event(
            "auth.request.complete",
            request,
            labels={
                "method": request.method,
                "route": route,
                "status_code": str(response.status_code),
            },
            latency_ms=elapsed_ms(started_at),
        )
    response.headers["X-Request-ID"] = get_correlation_id(request)
    return response


def emit_auth_event(
    event_name: str,
    request: Request,
    labels: dict[str, str] | None = None,
    latency_ms: float | None = None,
) -> None:
    """Emit one sanitized auth event for restricted log ingestion."""
    if not _SETTINGS.enabled:
        return
    safe_name = (
        event_name
        if event_name in SAFE_EVENT_NAMES
        else "auth.callback.failed"
    )
    safe_labels = _sanitize_labels(labels or {})
    correlation_id = get_correlation_id(request)
    _METRICS.observe(safe_name, safe_labels, latency_ms)
    event = {
        "event": safe_name,
        "correlation_id": correlation_id,
        "labels": safe_labels,
        "latency_ms": latency_ms,
        "retention_days": _SETTINGS.event_retention_days,
    }
    LOGGER.log(
        getattr(logging, _SETTINGS.log_level),
        json.dumps(event, sort_keys=True, separators=(",", ":")),
    )


def emit_dependency_failure(
    request: Request,
    dependency: str,
    latency_ms: float | None = None,
) -> None:
    """Publish provider and Redis failures as separate safe signals."""
    event_name = "auth.dependency.provider_failure"
    if dependency == "redis":
        event_name = "auth.dependency.redis_failure"
    emit_auth_event(
        event_name,
        request,
        labels={"dependency": dependency},
        latency_ms=latency_ms,
    )


def _sanitize_labels(labels: dict[str, str]) -> dict[str, str]:
    safe_labels: dict[str, str] = {}
    for key, value in labels.items():
        if key not in SAFE_LABEL_KEYS:
            continue
        normalized = value.strip().lower()
        if key == "intent" and normalized not in SAFE_INTENTS:
            normalized = "unsupported"
        if key == "outcome" and normalized not in SAFE_OUTCOMES:
            normalized = "failed"
        if key == "dependency" and normalized not in {"provider", "redis"}:
            normalized = "unknown"
        if key == "route":
            normalized = _safe_route(normalized)
        if key == "method" and normalized not in {"get", "post"}:
            normalized = "other"
        if key == "status_code" and not normalized.isdigit():
            normalized = "unknown"
        safe_labels[key] = normalized
    return safe_labels


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if isinstance(path, str):
        return path
    return _safe_route(request.url.path)


def _safe_route(path: str) -> str:
    allowed = {
        "/api/auth/callback",
        "/api/auth/start",
        "/api/home",
        "/home",
    }
    if path in allowed:
        return path
    if path.startswith("/api/auth"):
        return "/api/auth/other"
    return "other"
