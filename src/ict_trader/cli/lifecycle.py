"""Component lifespan context managers for the ``paper-run`` daemon.

Per ``docs/m2/cli_layer_contract.md`` §3.1 / §3.2 / §3.3 / §3.4.

Each component is wrapped in an ``@asynccontextmanager`` so that
``AsyncExitStack`` in :mod:`ict_trader.cli.commands.paper_run` reverses
shutdown order automatically (FastAPI servers → bar pipeline →
notification → scheduler → storage). Lifespans accept already-built
runtime objects rather than building them internally so the unit tests
can pass mocks without monkey-patching factory call paths.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Protocol

logger = logging.getLogger("ict_trader.cli.lifecycle")


class _StorageProtocol(Protocol):
    async def healthcheck(self) -> bool: ...

    async def aclose(self) -> None: ...


class _SchedulerServiceProtocol(Protocol):
    async def start(self) -> None: ...

    async def shutdown(self, *, wait: bool = ...) -> None: ...


class _NotificationWorkerProtocol(Protocol):
    async def start(self) -> None: ...

    async def shutdown(self) -> None: ...


class _UvicornServerProtocol(Protocol):
    should_exit: bool

    async def serve(self) -> None: ...


class StartupError(RuntimeError):
    """Raised by a lifespan when its startup probe fails."""


@dataclass(frozen=True)
class FastapiServersHandle:
    """Handle returned by ``fastapi_servers_lifespan``.

    Holds the two uvicorn servers + their serve tasks so that callers
    (tests, future ops endpoints) can introspect runtime state without
    reaching into the lifespan internals.
    """

    metrics_server: _UvicornServerProtocol
    health_server: _UvicornServerProtocol
    metrics_task: asyncio.Task[None]
    health_task: asyncio.Task[None]


class _DeadManHeartbeatLoopProtocol(Protocol):
    is_running: bool

    async def start(self) -> None: ...

    async def stop(self) -> None: ...


@asynccontextmanager
async def dead_man_lifespan(
    loop: _DeadManHeartbeatLoopProtocol | None,
    *,
    optional: bool = True,
) -> AsyncIterator[_DeadManHeartbeatLoopProtocol | None]:
    """Drive the dead-man heartbeat loop alongside the daemon main loop.

    The R2 INN-174 hard-gate: when the heartbeat stops advancing or the
    storage layer reports unhealthy, the loop calls ``broker.flatten_all``
    and signals the daemon ``shutdown_event``. ``loop=None`` is the v0
    bootstrap path (broker wiring still pending) and skips the lifespan
    cleanly when ``optional=True`` so the daemon still boots while
    INN-EXEC-Broker lands.
    """

    if loop is None:
        if not optional:
            raise StartupError(
                "dead-man heartbeat loop missing and optional=False",
            )
        logger.warning(
            "dead_man_heartbeat_missing — daemon continuing without "
            "client-side dead-man hard gate (R2 placeholder)",
        )
        yield None
        return
    await loop.start()
    try:
        yield loop
    finally:
        try:
            await loop.stop()
        except Exception:
            logger.exception("dead_man_lifespan_shutdown_failed")


@asynccontextmanager
async def storage_lifespan(
    storage: _StorageProtocol,
) -> AsyncIterator[_StorageProtocol]:
    """Probe storage with ``SELECT 1`` then yield; close on exit.

    The lifespan does not construct the engine — callers pass an already
    built :class:`StorageEngine` (or a fake) so that mock-based tests do
    not have to monkey-patch the factory.
    """

    ok = await storage.healthcheck()
    if not ok:
        raise StartupError("storage healthcheck returned False (DB unreachable)")
    try:
        yield storage
    finally:
        try:
            await storage.aclose()
        except Exception:
            logger.exception("storage_lifespan_close_failed")


@asynccontextmanager
async def scheduler_lifespan(
    scheduler: _SchedulerServiceProtocol,
) -> AsyncIterator[_SchedulerServiceProtocol]:
    """Start the scheduler service then yield; shutdown(wait=True) on exit."""

    await scheduler.start()
    try:
        yield scheduler
    finally:
        try:
            await scheduler.shutdown(wait=True)
        except Exception:
            logger.exception("scheduler_lifespan_shutdown_failed")


@asynccontextmanager
async def notification_lifespan(
    worker: _NotificationWorkerProtocol | None,
    *,
    optional: bool = True,
) -> AsyncIterator[_NotificationWorkerProtocol | None]:
    """Start notification worker if provided; warn-and-skip when missing.

    ``worker=None`` is the v0 default per spec §1.2.10 — the real
    ``PgQueueWorker`` lands in INN-LEAD-Notification. ``optional=False``
    promotes the missing worker into a startup error once that batch is
    in place.
    """

    if worker is None:
        if not optional:
            raise StartupError(
                "notification worker missing and optional=False",
            )
        logger.warning(
            "notification_worker_missing — daemon continuing without queue drain",
        )
        try:
            yield None
        finally:
            return  # noqa: B012 — explicit no-op cleanup
    await worker.start()
    try:
        yield worker
    finally:
        try:
            await worker.shutdown()
        except Exception:
            logger.exception("notification_lifespan_shutdown_failed")


@asynccontextmanager
async def bar_pipeline_lifespan(
    runner: Any | None = None,
) -> AsyncIterator[None]:
    """v0 placeholder: bar pipeline runner wiring lands in a follow-up.

    The lifespan keeps a hook in the daemon startup sequence so the
    future runner spec can wire ``await runner.start()`` /
    ``await runner.shutdown()`` here without re-ordering the
    ``AsyncExitStack`` in ``paper_run``.
    """

    if runner is None:
        logger.info(
            "bar_pipeline_pending awaiting INN-bar-pipeline-consumer wiring",
        )
        yield None
        return
    start = getattr(runner, "start", None)
    if callable(start):
        await start()
    try:
        yield None
    finally:
        shutdown = getattr(runner, "shutdown", None)
        if callable(shutdown):
            try:
                await shutdown()
            except Exception:
                logger.exception("bar_pipeline_lifespan_shutdown_failed")


async def _wait_for_socket_ready(
    servers: Sequence[_UvicornServerProtocol],
    *,
    timeout_seconds: float = 5.0,
) -> None:
    """Poll uvicorn ``started`` flag until both servers are ready."""

    deadline = asyncio.get_running_loop().time() + timeout_seconds
    while True:
        if all(getattr(s, "started", False) for s in servers):
            return
        if asyncio.get_running_loop().time() >= deadline:
            raise StartupError(
                f"FastAPI servers did not become ready within {timeout_seconds:.1f}s",
            )
        await asyncio.sleep(0.05)


@asynccontextmanager
async def fastapi_servers_lifespan(
    metrics_server: _UvicornServerProtocol,
    health_server: _UvicornServerProtocol,
    *,
    ready_timeout_seconds: float = 5.0,
) -> AsyncIterator[FastapiServersHandle]:
    """Start the dual-port uvicorn servers then yield until shutdown.

    Caller passes already-constructed ``uvicorn.Server`` instances
    (built by :mod:`ict_trader.cli.commands.paper_run` once the FastAPI
    apps are wired by INN-EXEC-CLI2). On exit both servers are asked to
    stop via ``should_exit = True`` and their serve tasks are awaited
    with a graceful budget per spec §3.3 step 1 (2 seconds).
    """

    metrics_task = asyncio.create_task(metrics_server.serve(), name="uvicorn_metrics")
    health_task = asyncio.create_task(health_server.serve(), name="uvicorn_health")
    try:
        await _wait_for_socket_ready(
            (metrics_server, health_server),
            timeout_seconds=ready_timeout_seconds,
        )
        yield FastapiServersHandle(
            metrics_server=metrics_server,
            health_server=health_server,
            metrics_task=metrics_task,
            health_task=health_task,
        )
    finally:
        metrics_server.should_exit = True
        health_server.should_exit = True
        try:
            await asyncio.wait_for(
                asyncio.gather(metrics_task, health_task, return_exceptions=True),
                timeout=2.0,
            )
        except TimeoutError:
            for task in (metrics_task, health_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(metrics_task, health_task, return_exceptions=True)


__all__ = [
    "FastapiServersHandle",
    "StartupError",
    "bar_pipeline_lifespan",
    "dead_man_lifespan",
    "fastapi_servers_lifespan",
    "notification_lifespan",
    "scheduler_lifespan",
    "storage_lifespan",
]
