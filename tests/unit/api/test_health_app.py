"""Unit tests for ``build_health_app`` / ``render_health``.

Per ``docs/m2/cli_layer_contract.md`` §4.3 + the wave-4 dispatch
extending §4.3 with a fifth ``dead_man`` probe. Covers:

- the all-green case (``status="healthy"`` HTTP 200),
- each individual component degrade flipping ``status="degraded"``,
- HTTP status remains 200 on degrade (spec §1.3.7),
- degraded sub-getters do not 500 the endpoint,
- timezone-aware ``checked_at`` + ``uptime_seconds`` math,
- response schema preserves the locked v0 + dead_man field set.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from ict_trader.api.health_app import (
    HealthResponse,
    build_health_app,
    render_health,
)
from ict_trader.api.health_deps import (
    BarPipelineHealth,
    DeadManHealth,
    HealthDeps,
    NotificationWorkerHealth,
    SchedulerHealth,
)
from ict_trader.storage.health import StorageHealthSnapshot

_ASGI_TRANSPORT_BASE = "http://testserver"


def _green_storage_snapshot() -> StorageHealthSnapshot:
    return StorageHealthSnapshot(
        is_healthy=True,
        reachable=True,
        latency_ms=4,
        connection_pool_in_use=1,
        connection_pool_max=10,
        extensions_present={"timescaledb": True, "vector": True},
        alembic_head="abc123",
        expected_alembic_head="abc123",
        alembic_head_match=True,
        error=None,
    )


def _build_deps(
    *,
    storage: StorageHealthSnapshot | None = None,
    storage_raises: bool = False,
    scheduler: SchedulerHealth | None = None,
    scheduler_raises: bool = False,
    bar_pipeline: BarPipelineHealth | None = None,
    notification: NotificationWorkerHealth | None = None,
    dead_man: DeadManHealth | None = None,
    started_at_utc: datetime | None = None,
) -> HealthDeps:
    storage_snapshot = storage or _green_storage_snapshot()
    scheduler_snapshot = scheduler or SchedulerHealth(
        running=True, jobs_total=2, jobs_pending=0
    )
    bar_pipeline_snapshot = bar_pipeline or BarPipelineHealth(wired=False)
    notif_snapshot = notification or NotificationWorkerHealth(wired=False)
    dead_man_snapshot = dead_man or DeadManHealth(wired=False)

    async def _storage_getter() -> StorageHealthSnapshot:
        if storage_raises:
            raise RuntimeError("boom")
        return storage_snapshot

    def _scheduler_getter() -> SchedulerHealth:
        if scheduler_raises:
            raise RuntimeError("boom")
        return scheduler_snapshot

    return HealthDeps(
        started_at_utc=started_at_utc or datetime.now(UTC),
        storage_getter=_storage_getter,
        scheduler_getter=_scheduler_getter,
        bar_pipeline_getter=lambda: bar_pipeline_snapshot,
        notification_worker_getter=lambda: notif_snapshot,
        dead_man_getter=lambda: dead_man_snapshot,
    )


@pytest.mark.asyncio
async def test_render_health_all_green_returns_healthy() -> None:
    deps = _build_deps()
    response = await render_health(deps)
    assert response.status == "healthy"
    assert response.database.reachable is True
    assert response.scheduler.running is True
    assert response.checked_at.tzinfo is not None


@pytest.mark.asyncio
async def test_render_health_unreachable_database_is_degraded() -> None:
    snapshot = StorageHealthSnapshot(
        is_healthy=False,
        reachable=False,
        latency_ms=None,
        connection_pool_in_use=0,
        connection_pool_max=10,
        extensions_present={"timescaledb": False, "vector": False},
        alembic_head=None,
        expected_alembic_head="abc123",
        alembic_head_match=False,
        error="connection refused",
    )
    response = await render_health(_build_deps(storage=snapshot))
    assert response.status == "degraded"
    assert response.database.reachable is False
    assert response.database.error == "connection refused"


@pytest.mark.asyncio
async def test_render_health_alembic_mismatch_is_degraded() -> None:
    snapshot = _green_storage_snapshot().model_copy(
        update={"alembic_head": "old", "alembic_head_match": False}
    )
    response = await render_health(_build_deps(storage=snapshot))
    assert response.status == "degraded"
    assert response.database.alembic_head_match is False


@pytest.mark.asyncio
async def test_render_health_missing_extension_is_degraded() -> None:
    snapshot = _green_storage_snapshot().model_copy(
        update={"extensions_present": {"timescaledb": True, "vector": False}}
    )
    response = await render_health(_build_deps(storage=snapshot))
    assert response.status == "degraded"
    assert response.database.extensions["vector"] is False


@pytest.mark.asyncio
async def test_render_health_scheduler_not_running_is_degraded() -> None:
    response = await render_health(
        _build_deps(scheduler=SchedulerHealth(running=False, jobs_total=0, jobs_pending=0))
    )
    assert response.status == "degraded"
    assert response.scheduler.running is False


@pytest.mark.asyncio
async def test_render_health_bar_pipeline_not_wired_stays_healthy() -> None:
    response = await render_health(
        _build_deps(bar_pipeline=BarPipelineHealth(wired=False))
    )
    assert response.status == "healthy"


@pytest.mark.asyncio
async def test_render_health_bar_pipeline_stale_is_degraded() -> None:
    response = await render_health(
        _build_deps(
            bar_pipeline=BarPipelineHealth(
                wired=True,
                last_watermark=datetime.now(UTC),
                stale_seconds=999.0,
            )
        )
    )
    assert response.status == "degraded"


@pytest.mark.asyncio
async def test_render_health_notification_wired_but_not_running_is_degraded() -> None:
    response = await render_health(
        _build_deps(
            notification=NotificationWorkerHealth(wired=True, running=False)
        )
    )
    assert response.status == "degraded"


@pytest.mark.asyncio
async def test_render_health_dead_man_wired_not_running_is_degraded() -> None:
    response = await render_health(
        _build_deps(dead_man=DeadManHealth(wired=True, running=False))
    )
    assert response.status == "degraded"


@pytest.mark.asyncio
async def test_render_health_dead_man_stale_is_degraded() -> None:
    response = await render_health(
        _build_deps(
            dead_man=DeadManHealth(
                wired=True,
                running=True,
                last_heartbeat_at=datetime.now(UTC),
                stale_seconds=300.0,
            )
        )
    )
    assert response.status == "degraded"


@pytest.mark.asyncio
async def test_render_health_storage_getter_exception_degrades_locally() -> None:
    response = await render_health(_build_deps(storage_raises=True))
    assert response.status == "degraded"
    assert response.database.reachable is False
    assert response.database.error is not None


@pytest.mark.asyncio
async def test_render_health_scheduler_getter_exception_degrades_locally() -> None:
    response = await render_health(_build_deps(scheduler_raises=True))
    assert response.status == "degraded"
    assert response.scheduler.running is False


@pytest.mark.asyncio
async def test_render_health_uptime_uses_started_at_utc() -> None:
    started = datetime.now(UTC) - timedelta(minutes=10)
    response = await render_health(_build_deps(started_at_utc=started))
    assert response.uptime_seconds >= 600.0


@pytest.mark.asyncio
async def test_health_endpoint_returns_json_and_200_on_degrade() -> None:
    snapshot = _green_storage_snapshot().model_copy(
        update={"reachable": False, "alembic_head_match": False, "is_healthy": False}
    )
    deps = _build_deps(storage=snapshot)
    app = build_health_app(deps)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=_ASGI_TRANSPORT_BASE
    ) as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    payload = HealthResponse.model_validate(resp.json())
    assert payload.status == "degraded"


@pytest.mark.asyncio
async def test_health_endpoint_404_for_unknown_paths() -> None:
    app = build_health_app(_build_deps())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=_ASGI_TRANSPORT_BASE
    ) as client:
        resp = await client.get("/version")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_health_response_schema_locks_five_components() -> None:
    response = await render_health(_build_deps())
    fields = set(response.model_dump().keys())
    expected = {
        "status",
        "checked_at",
        "uptime_seconds",
        "database",
        "scheduler",
        "bar_pipeline",
        "notification_worker",
        "dead_man",
    }
    assert fields == expected


@pytest.mark.asyncio
async def test_render_health_now_override_used_for_checked_at() -> None:
    fixed = datetime(2026, 5, 7, 12, 0, 0, tzinfo=UTC)
    started = fixed - timedelta(seconds=42)
    response = await render_health(
        _build_deps(started_at_utc=started), now=fixed
    )
    assert response.checked_at == fixed
    assert response.uptime_seconds == pytest.approx(42.0)


@pytest.mark.asyncio
async def test_health_endpoint_lambda_getters_round_trip() -> None:
    """``HealthDeps`` accepts plain ``Callable`` getters; endpoint runs them."""

    def _sched() -> SchedulerHealth:
        return SchedulerHealth(running=True, jobs_total=3, jobs_pending=1)

    async def _storage_getter() -> StorageHealthSnapshot:
        return _green_storage_snapshot()

    deps = HealthDeps(
        started_at_utc=datetime.now(UTC),
        storage_getter=_storage_getter,
        scheduler_getter=_sched,
        bar_pipeline_getter=lambda: BarPipelineHealth(wired=False),
        notification_worker_getter=lambda: NotificationWorkerHealth(wired=False),
        dead_man_getter=lambda: DeadManHealth(wired=False),
    )

    app = build_health_app(deps)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=_ASGI_TRANSPORT_BASE
    ) as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    payload = HealthResponse.model_validate(resp.json())
    assert payload.scheduler.jobs_pending == 1
