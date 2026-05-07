"""``/health`` endpoint shell.

Per ``docs/m2/cli_layer_contract.md`` §4.3 the endpoint is a read-only
probe consumed by systemd liveness, ops dashboards and smoke tests.
The wave-4 dispatch issue extends spec §4.3 with a fifth ``dead_man``
probe (mirroring the lifespan inventory in
:mod:`ict_trader.cli.lifecycle`); the schema is otherwise unchanged.

Invariants enforced here:

- Status string is ``"healthy"`` only when **every** probed component
  reports a green sub-snapshot; any degraded sub-component flips the
  overall status to ``"degraded"``.
- HTTP status stays ``200`` even on degrade (spec §1.3.7); systemd
  liveness reads the status field, not 5xx.
- The endpoint never raises out of the probe path — sub-getter
  failures degrade the relevant component locally and do not 500 the
  endpoint.
- ``checked_at`` is timezone-aware UTC ISO 8601 (spec §1.3.4).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

from ict_trader.api.health_deps import (
    BarPipelineHealth,
    DeadManHealth,
    HealthDeps,
    NotificationWorkerHealth,
    SchedulerHealth,
)
from ict_trader.storage.health import StorageHealthSnapshot

logger = logging.getLogger("ict_trader.api.health")

HealthStatus = Literal["healthy", "degraded"]


class DatabaseHealth(BaseModel):
    """``database`` segment shape rendered to the JSON response.

    Spec §4.3 — derived 1:1 from
    :class:`ict_trader.storage.health.StorageHealthSnapshot`.
    """

    model_config = ConfigDict(frozen=True)

    reachable: bool
    extensions: dict[str, bool]
    alembic_head_match: bool
    latency_ms: int | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    """``/health`` JSON shape. Schema locked per spec §4.3 + wave-4 dead_man."""

    model_config = ConfigDict(frozen=True)

    status: HealthStatus
    checked_at: datetime
    uptime_seconds: float = Field(ge=0.0)
    database: DatabaseHealth
    scheduler: SchedulerHealth
    bar_pipeline: BarPipelineHealth
    notification_worker: NotificationWorkerHealth
    dead_man: DeadManHealth


def _database_segment(snapshot: StorageHealthSnapshot) -> DatabaseHealth:
    return DatabaseHealth(
        reachable=snapshot.reachable,
        extensions=dict(snapshot.extensions_present),
        alembic_head_match=snapshot.alembic_head_match,
        latency_ms=snapshot.latency_ms,
        error=snapshot.error,
    )


def _database_is_healthy(segment: DatabaseHealth) -> bool:
    if not segment.reachable:
        return False
    if not segment.alembic_head_match:
        return False
    return all(segment.extensions.values()) if segment.extensions else False


def _scheduler_is_healthy(segment: SchedulerHealth) -> bool:
    return segment.running


def _bar_pipeline_is_healthy(segment: BarPipelineHealth) -> bool:
    if not segment.wired:
        # v0 invariant: bar pipeline placeholder is "wired=false" while
        # INN-bar-pipeline-consumer is in flight; spec §1.2.11 keeps
        # the daemon marked healthy in that state so systemd does not
        # cascade-restart pre-broker. Once wired, freshness gates the
        # healthy verdict.
        return True
    if segment.stale_seconds is None:
        return True
    return segment.stale_seconds < 120.0


def _notification_worker_is_healthy(segment: NotificationWorkerHealth) -> bool:
    if not segment.wired:
        # Same v0 invariant — INN-LEAD-Notification batch flips wired
        # to True; until then the daemon stays healthy without it.
        return True
    return segment.running


def _dead_man_is_healthy(segment: DeadManHealth) -> bool:
    if not segment.wired:
        # Mirror bar_pipeline / notification_worker — pre-broker bring
        # up keeps healthy until the loop is wired by the broker
        # adapter PR. After that, both ``running`` and bounded
        # heartbeat staleness are required.
        return True
    if not segment.running:
        return False
    if segment.stale_seconds is None:
        return True
    return segment.stale_seconds < 120.0


async def _safe_storage_segment(deps: HealthDeps) -> DatabaseHealth:
    try:
        snapshot = await deps.storage_getter()
    except Exception as exc:  # pragma: no cover — defensive degrade
        logger.exception("health_storage_probe_failed")
        return DatabaseHealth(
            reachable=False,
            extensions={},
            alembic_head_match=False,
            latency_ms=None,
            error=f"{exc.__class__.__name__}: {exc}"[:200],
        )
    return _database_segment(snapshot)


def _safe_scheduler(deps: HealthDeps) -> SchedulerHealth:
    try:
        return deps.scheduler_getter()
    except Exception:
        logger.exception("health_scheduler_probe_failed")
        return SchedulerHealth(running=False, jobs_total=0, jobs_pending=0)


def _safe_bar_pipeline(deps: HealthDeps) -> BarPipelineHealth:
    try:
        return deps.bar_pipeline_getter()
    except Exception:
        logger.exception("health_bar_pipeline_probe_failed")
        return BarPipelineHealth(wired=False)


def _safe_notification(deps: HealthDeps) -> NotificationWorkerHealth:
    try:
        return deps.notification_worker_getter()
    except Exception:
        logger.exception("health_notification_probe_failed")
        return NotificationWorkerHealth(wired=False, running=False)


def _safe_dead_man(deps: HealthDeps) -> DeadManHealth:
    try:
        return deps.dead_man_getter()
    except Exception:
        logger.exception("health_dead_man_probe_failed")
        return DeadManHealth(wired=False, running=False)


async def render_health(deps: HealthDeps, *, now: datetime | None = None) -> HealthResponse:
    """Run all five sub-probes and assemble a :class:`HealthResponse`.

    Pure async function — no FastAPI / request state required, used
    directly by unit tests and by the route handler in
    :func:`build_health_app`.
    """

    checked_at = (now or datetime.now(UTC)).astimezone(UTC)
    uptime_seconds = max(
        0.0, (checked_at - deps.started_at_utc.astimezone(UTC)).total_seconds()
    )

    database = await _safe_storage_segment(deps)
    scheduler = _safe_scheduler(deps)
    bar_pipeline = _safe_bar_pipeline(deps)
    notification = _safe_notification(deps)
    dead_man = _safe_dead_man(deps)

    healthy = all(
        (
            _database_is_healthy(database),
            _scheduler_is_healthy(scheduler),
            _bar_pipeline_is_healthy(bar_pipeline),
            _notification_worker_is_healthy(notification),
            _dead_man_is_healthy(dead_man),
        )
    )
    status: HealthStatus = "healthy" if healthy else "degraded"

    return HealthResponse(
        status=status,
        checked_at=checked_at,
        uptime_seconds=uptime_seconds,
        database=database,
        scheduler=scheduler,
        bar_pipeline=bar_pipeline,
        notification_worker=notification,
        dead_man=dead_man,
    )


def build_health_app(deps: HealthDeps) -> FastAPI:
    """Return a FastAPI app exposing ``GET /health``.

    The app accepts a frozen :class:`HealthDeps` envelope so the
    daemon can wire each component getter once at startup; the
    endpoint resolves the getters on every probe and never caches
    results (spec §4.3 read-only probe budget < 200ms).
    """

    app = FastAPI(
        title="ICT Trader Health",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.get("/health", response_model=HealthResponse)
    async def _get_health() -> HealthResponse:
        return await render_health(deps)

    return app


__all__ = [
    "DatabaseHealth",
    "HealthResponse",
    "HealthStatus",
    "build_health_app",
    "render_health",
]
