"""Smoke tests for the ``ict_trader.cli.observability`` namespace."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ict_trader.cli.observability import (
    HealthDeps,
    build_health_app,
    build_metrics_app,
    build_version_app,
)


def _build_health_deps() -> HealthDeps:
    async def _storage_getter() -> object:
        from ict_trader.storage.health import StorageHealthSnapshot

        return StorageHealthSnapshot(
            is_healthy=True,
            reachable=True,
            latency_ms=1,
            connection_pool_in_use=0,
            connection_pool_max=5,
            extensions_present={"timescaledb": True, "vector": True},
            alembic_head="0007",
            expected_alembic_head="0007",
            alembic_head_match=True,
            error=None,
        )

    def _scheduler_getter() -> object:
        from ict_trader.api.health_deps import SchedulerHealth

        return SchedulerHealth(
            running=True,
            jobs_total=8,
            jobs_pending=0,
            next_run_times={},
        )

    def _bar_pipeline_getter() -> object:
        from ict_trader.api.health_deps import BarPipelineHealth

        return BarPipelineHealth(wired=True)

    def _notification_getter() -> object:
        from ict_trader.api.health_deps import NotificationWorkerHealth

        return NotificationWorkerHealth(wired=False)

    def _dead_man_getter() -> object:
        from ict_trader.api.health_deps import DeadManHealth

        return DeadManHealth(wired=False)

    return HealthDeps(
        started_at_utc=datetime.now(UTC),
        storage_getter=_storage_getter,
        scheduler_getter=_scheduler_getter,
        bar_pipeline_getter=_bar_pipeline_getter,
        notification_worker_getter=_notification_getter,
        dead_man_getter=_dead_man_getter,
    )


def test_observability_metrics_app_responds_to_scrape() -> None:
    app = build_metrics_app()
    assert isinstance(app, FastAPI)
    with TestClient(app) as client:
        response = client.get("/metrics")
    assert response.status_code == 200
    # prometheus_client default registry exposes process metrics; the
    # body is text/plain.
    assert "text/plain" in response.headers["content-type"]


def test_observability_health_app_responds() -> None:
    deps = _build_health_deps()
    health_app = build_health_app(deps)
    version_app = build_version_app()
    health_app.mount("/", version_app)
    with TestClient(health_app) as client:
        health = client.get("/health")
        version = client.get("/version")
    assert health.status_code == 200
    payload = health.json()
    assert "status" in payload
    assert "scheduler" in payload
    assert "bar_pipeline" in payload
    assert version.status_code == 200
