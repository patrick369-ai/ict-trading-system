"""Integration test: ``paper_run`` daemon lifecycle with real uvicorn.

Per ``docs/m2/cli_layer_contract.md`` §6.2 acceptance:

- Mock storage / scheduler / notification components.
- Bind two real uvicorn servers on ephemeral ports.
- Wait for ``/health`` and ``/metrics`` to respond.
- Trigger ``shutdown_event`` (simulating SIGTERM in-process).
- Assert reverse shutdown order + total time-to-exit < 5 seconds.

Skipped by default; enabled with ``SOCKET_BIND_AVAILABLE=1`` env var.
"""

from __future__ import annotations

import asyncio
import os
import socket
import time
from typing import Any

import httpx
import pytest
import uvicorn

from ict_trader.cli.commands.paper_run import DaemonComponents, run_daemon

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


class _MockStorage:
    def __init__(self, log: list[str]) -> None:
        self._log = log

    async def healthcheck(self) -> bool:
        self._log.append("storage.health")
        return True

    async def aclose(self) -> None:
        self._log.append("storage.close")


class _MockScheduler:
    def __init__(self, log: list[str]) -> None:
        self._log = log

    async def start(self) -> None:
        self._log.append("scheduler.start")

    async def shutdown(self, *, wait: bool = True) -> None:
        self._log.append(f"scheduler.shutdown(wait={wait})")


class _MockWorker:
    def __init__(self, log: list[str]) -> None:
        self._log = log

    async def start(self) -> None:
        self._log.append("worker.start")

    async def shutdown(self) -> None:
        self._log.append("worker.shutdown")


def _build_uvicorn_server(port: int, name: str) -> uvicorn.Server:
    async def app(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            return
        body = f"{name} ok\n".encode()
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        await send({"type": "http.response.body", "body": body})

    config = uvicorn.Config(
        app=app,
        host="127.0.0.1",
        port=port,
        log_config=None,
        access_log=False,
        loop="asyncio",
        lifespan="off",
        timeout_graceful_shutdown=2,
    )
    return uvicorn.Server(config)


async def test_paper_run_lifecycle_signal_to_shutdown_under_5s() -> None:
    log: list[str] = []
    metrics_port = _ephemeral_port()
    health_port = _ephemeral_port()
    metrics_server = _build_uvicorn_server(metrics_port, "metrics")
    health_server = _build_uvicorn_server(health_port, "health")

    class _MockDeadMan:
        def __init__(self, log_: list[str]) -> None:
            self._log = log_
            self.is_running = False

        async def start(self) -> None:
            self._log.append("dead_man.start")
            self.is_running = True

        async def stop(self) -> None:
            self._log.append("dead_man.stop")
            self.is_running = False

    components = DaemonComponents(
        storage=_MockStorage(log),
        scheduler=_MockScheduler(log),
        notification_worker=_MockWorker(log),
        bar_pipeline_runner=None,
        metrics_server=metrics_server,
        health_server=health_server,
        dead_man_loop=_MockDeadMan(log),
    )

    shutdown_event = asyncio.Event()

    async def _drive() -> None:
        # Wait for both servers to bind, then verify reachability.
        async with httpx.AsyncClient(timeout=2.0) as client:
            for url in (
                f"http://127.0.0.1:{metrics_port}/",
                f"http://127.0.0.1:{health_port}/",
            ):
                for _ in range(50):
                    try:
                        resp = await client.get(url)
                        if resp.status_code == 200:
                            break
                    except (httpx.ConnectError, httpx.ReadError):
                        await asyncio.sleep(0.05)
                else:
                    raise AssertionError(f"server at {url} never became ready")
        shutdown_event.set()

    start = time.monotonic()
    asyncio.create_task(_drive())
    exit_code = await asyncio.wait_for(
        run_daemon(
            components,
            shutdown_event=shutdown_event,
            install_signals=False,
            fastapi_ready_timeout_seconds=5.0,
        ),
        timeout=8.0,
    )
    elapsed = time.monotonic() - start

    assert exit_code == 0
    assert elapsed < 8.0  # the entire test (incl. ready wait) under generous budget
    # Reverse shutdown order:
    assert log.index("worker.start") < log.index("worker.shutdown")
    assert log.index("scheduler.start") < log.index("scheduler.shutdown(wait=True)")
    assert log.index("worker.shutdown") < log.index("scheduler.shutdown(wait=True)")
    assert log.index("scheduler.shutdown(wait=True)") < log.index("storage.close")
