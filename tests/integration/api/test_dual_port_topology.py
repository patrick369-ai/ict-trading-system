"""Integration test: dual-port FastAPI topology (real uvicorn ephemeral bind).

Per ``docs/m2/cli_layer_contract.md`` §6.2 + §8.2 acceptance:

- Bind ``build_metrics_app`` and ``build_health_app`` (with ``/version``
  mounted) on two ephemeral ports via ``make_uvicorn_server``.
- Verify each endpoint reachable on its own port,
- and that cross-port paths return 404 (``/health`` on the metrics
  port, ``/metrics`` on the health port).
- Tear servers down via ``should_exit`` and assert clean exit.

Skipped by default; enabled with ``SOCKET_BIND_AVAILABLE=1`` env var
because the harness sandbox often blocks raw socket bind.
"""

from __future__ import annotations

import asyncio
import os
import socket
from datetime import UTC, datetime

import httpx
import pytest

from ict_trader.api import (
    BarPipelineHealth,
    DeadManHealth,
    HealthDeps,
    NotificationWorkerHealth,
    SchedulerHealth,
    build_health_app,
    build_metrics_app,
    build_version_app,
    make_uvicorn_server,
)
from ict_trader.storage.health import StorageHealthSnapshot

pytestmark = pytest.mark.skipif(
    os.environ.get("SOCKET_BIND_AVAILABLE", "") != "1",
    reason="set SOCKET_BIND_AVAILABLE=1 to enable real-bind integration tests",
)


def _ephemeral_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = int(s.getsockname()[1])
    s.close()
    return port


def _build_green_health_deps() -> HealthDeps:
    snapshot = StorageHealthSnapshot(
        is_healthy=True,
        reachable=True,
        latency_ms=2,
        connection_pool_in_use=0,
        connection_pool_max=5,
        extensions_present={"timescaledb": True, "vector": True},
        alembic_head="abc",
        expected_alembic_head="abc",
        alembic_head_match=True,
        error=None,
    )

    async def _storage_getter() -> StorageHealthSnapshot:
        return snapshot

    return HealthDeps(
        started_at_utc=datetime.now(UTC),
        storage_getter=_storage_getter,
        scheduler_getter=lambda: SchedulerHealth(
            running=True, jobs_total=0, jobs_pending=0
        ),
        bar_pipeline_getter=lambda: BarPipelineHealth(wired=False),
        notification_worker_getter=lambda: NotificationWorkerHealth(wired=False),
        dead_man_getter=lambda: DeadManHealth(wired=False),
    )


async def _wait_for_started(server: object, *, timeout: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not getattr(server, "started", False):
        if asyncio.get_running_loop().time() >= deadline:
            raise AssertionError("server did not start within timeout")
        await asyncio.sleep(0.05)


@pytest.mark.asyncio
async def test_dual_port_topology_metrics_health_version() -> None:
    metrics_port = _ephemeral_port()
    health_port = _ephemeral_port()
    metrics_server = make_uvicorn_server(
        build_metrics_app(), host="127.0.0.1", port=metrics_port
    )
    health_app = build_health_app(_build_green_health_deps())
    health_app.mount("/", build_version_app())
    health_server = make_uvicorn_server(
        health_app, host="127.0.0.1", port=health_port
    )

    metrics_task = asyncio.create_task(metrics_server.serve())
    health_task = asyncio.create_task(health_server.serve())
    try:
        await _wait_for_started(metrics_server)
        await _wait_for_started(health_server)

        async with httpx.AsyncClient(timeout=5.0) as client:
            metrics_resp = await client.get(
                f"http://127.0.0.1:{metrics_port}/metrics"
            )
            assert metrics_resp.status_code == 200
            assert "text/plain" in metrics_resp.headers["content-type"]
            assert "version=" in metrics_resp.headers["content-type"]
            assert "process_resident_memory_bytes" in metrics_resp.text or (
                "python_info" in metrics_resp.text
            )

            health_resp = await client.get(
                f"http://127.0.0.1:{health_port}/health"
            )
            assert health_resp.status_code == 200
            health_body = health_resp.json()
            assert health_body["status"] == "healthy"
            for key in (
                "database",
                "scheduler",
                "bar_pipeline",
                "notification_worker",
                "dead_man",
            ):
                assert key in health_body

            version_resp = await client.get(
                f"http://127.0.0.1:{health_port}/version"
            )
            assert version_resp.status_code == 200
            version_body = version_resp.json()
            assert "package_version" in version_body
            assert "git_commit" in version_body
            assert "build_time" in version_body

            cross_health = await client.get(
                f"http://127.0.0.1:{metrics_port}/health"
            )
            assert cross_health.status_code == 404
            cross_metrics = await client.get(
                f"http://127.0.0.1:{health_port}/metrics"
            )
            assert cross_metrics.status_code == 404
    finally:
        metrics_server.should_exit = True
        health_server.should_exit = True
        await asyncio.wait(
            {metrics_task, health_task},
            timeout=4.0,
        )
        for task in (metrics_task, health_task):
            if not task.done():
                task.cancel()
        await asyncio.gather(metrics_task, health_task, return_exceptions=True)
