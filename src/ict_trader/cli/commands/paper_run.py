"""``ict-trader paper-run`` — main daemon entry point.

Per ``docs/m2/cli_layer_contract.md`` §2.2 / §3.

The Typer callback ``run(...)`` is the public entry point. It loads
the runtime configuration, builds the daemon component handles via
:func:`build_daemon_components` (which the integration tests
monkey-patch), then drives the asyncio event loop through
:func:`run_daemon`. ``run_daemon`` is the heart of the lifecycle: it
composes all five lifespans inside an ``AsyncExitStack`` so reverse
shutdown happens automatically, then awaits ``shutdown_event``.

Unit tests cover :func:`run_daemon` with mock components; the Typer
layer is exercised at the integration layer (``CliRunner`` +
``--help``).
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import typer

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
from ict_trader.cli import lifecycle as lifespan_mod
from ict_trader.cli.config_loader import RuntimeConfig, load_runtime_config
from ict_trader.cli.lifecycle import StartupError
from ict_trader.cli.logging_bootstrap import bootstrap_logging
from ict_trader.cli.signals import install_signal_handlers
from ict_trader.data_pipeline.bar_pipeline_runner import BarPipelineRunner
from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.service import AsyncIOSchedulerService
from ict_trader.storage.health import (
    DEFAULT_EXPECTED_EXTENSIONS,
    StorageHealthSnapshot,
    check_db_health,
    get_expected_alembic_head,
)

logger = logging.getLogger("ict_trader.cli.paper_run")


@dataclass(frozen=True)
class DaemonComponents:
    """Pre-built handles passed into :func:`run_daemon`.

    The CLI subcommand builds real instances; tests inject mocks.
    Storage / scheduler / notification / bar pipeline / dead-man /
    metrics_server / health_server map 1:1 onto the lifespans in
    :mod:`ict_trader.cli.lifecycle`. ``dead_man_loop`` is optional in v0
    because the broker adapter wiring is still pending (W1-06); once the
    paper-sim broker lands the builder will construct it from
    ``DeadManSwitch`` + ``BrokerAdapter`` and the lifespan starts the
    background heartbeat task.
    """

    storage: Any
    scheduler: Any
    notification_worker: Any | None
    bar_pipeline_runner: Any | None
    metrics_server: Any
    health_server: Any
    dead_man_loop: Any | None = None


async def run_daemon(
    components: DaemonComponents,
    *,
    shutdown_event: asyncio.Event | None = None,
    install_signals: bool = True,
    fastapi_ready_timeout_seconds: float = 5.0,
) -> int:
    """Run the daemon until ``shutdown_event`` is set.

    Composes the 5 component lifespans in spec order (storage →
    scheduler → notification → bar pipeline → fastapi servers) inside
    a single ``AsyncExitStack`` so shutdown reverses automatically. On
    successful exit returns ``0``; startup failures bubble out as
    :class:`StartupError` to be mapped by the Typer callback to exit
    code ``1``.
    """

    if shutdown_event is None:
        shutdown_event = asyncio.Event()
    if install_signals:
        install_signal_handlers(shutdown_event)

    async with AsyncExitStack() as stack:
        await stack.enter_async_context(
            lifespan_mod.storage_lifespan(components.storage)
        )
        await stack.enter_async_context(
            lifespan_mod.scheduler_lifespan(components.scheduler)
        )
        await stack.enter_async_context(
            lifespan_mod.notification_lifespan(
                components.notification_worker, optional=True
            )
        )
        await stack.enter_async_context(
            lifespan_mod.bar_pipeline_lifespan(components.bar_pipeline_runner)
        )
        await stack.enter_async_context(
            lifespan_mod.dead_man_lifespan(
                components.dead_man_loop, optional=True
            )
        )
        await stack.enter_async_context(
            lifespan_mod.fastapi_servers_lifespan(
                components.metrics_server,
                components.health_server,
                ready_timeout_seconds=fastapi_ready_timeout_seconds,
            )
        )
        logger.info("paper_run_daemon_ready")
        await shutdown_event.wait()
        logger.info("paper_run_shutdown_initiated")
    logger.info("paper_run_shutdown_complete")
    return 0


def build_daemon_components(config: RuntimeConfig) -> DaemonComponents:
    """Build real daemon component handles from the runtime config.

    Kept module-level so the Typer callback can call it once and tests
    can monkey-patch in mock builders. v0 wiring is intentionally
    minimal — scheduler service and bar pipeline runner are placeholders
    until INN-EXEC-S2 / INN-bar-pipeline-consumer land.
    """

    from ict_trader.storage.db import StorageEngine

    storage = StorageEngine.from_config(config.storage)

    scheduler = _build_scheduler_service(config, storage)
    notification_worker = _try_build_notification_worker(config, storage)
    bar_pipeline_runner = _build_bar_pipeline_runner(config)

    health_deps = build_health_deps(
        storage=storage,
        scheduler=scheduler,
        notification_worker=notification_worker,
        bar_pipeline_runner=bar_pipeline_runner,
        dead_man_loop=None,
    )

    metrics_server = make_uvicorn_server(
        build_metrics_app(),
        host="0.0.0.0",
        port=config.metrics_port,
    )

    health_app = build_health_app(health_deps)
    version_app = build_version_app()
    health_app.mount("/", version_app)
    health_server = make_uvicorn_server(
        health_app,
        host="0.0.0.0",
        port=config.health_port,
    )

    return DaemonComponents(
        storage=storage,
        scheduler=scheduler,
        notification_worker=notification_worker,
        bar_pipeline_runner=bar_pipeline_runner,
        metrics_server=metrics_server,
        health_server=health_server,
        dead_man_loop=None,
    )


def build_health_deps(
    *,
    storage: Any,
    scheduler: Any,
    notification_worker: Any | None,
    bar_pipeline_runner: Any | None,
    dead_man_loop: Any | None,
    started_at_utc: datetime | None = None,
) -> HealthDeps:
    """Wire daemon components into a :class:`HealthDeps` envelope.

    The factory adapts the wide variety of component shapes the daemon
    builds (real ``StorageEngine`` / placeholder scheduler / try-import
    notification worker / pending bar pipeline / pending dead-man) onto
    the typed getters consumed by :func:`render_health` without leaking
    component internals into the API surface.
    """

    expected_alembic_head: str | None
    try:
        expected_alembic_head = get_expected_alembic_head()
    except Exception:
        logger.exception("expected_alembic_head_unavailable")
        expected_alembic_head = None

    async def _storage_getter() -> StorageHealthSnapshot:
        engine = getattr(storage, "engine", None)
        if engine is None or expected_alembic_head is None:
            return StorageHealthSnapshot(
                is_healthy=False,
                reachable=False,
                latency_ms=None,
                connection_pool_in_use=0,
                connection_pool_max=0,
                extensions_present=dict.fromkeys(DEFAULT_EXPECTED_EXTENSIONS, False),
                alembic_head=None,
                expected_alembic_head=expected_alembic_head or "unknown",
                alembic_head_match=False,
                error="storage engine not exposed",
            )
        return await check_db_health(
            engine,
            expected_alembic_head=expected_alembic_head,
        )

    def _scheduler_getter() -> SchedulerHealth:
        list_jobs = getattr(scheduler, "list_jobs", None)
        running_attr = getattr(scheduler, "running", None)
        running = bool(running_attr() if callable(running_attr) else running_attr)
        jobs: list[Any] = []
        if callable(list_jobs):
            try:
                jobs = list(list_jobs())
            except Exception:
                logger.exception("scheduler_list_jobs_failed")
                jobs = []
        next_run_times: dict[str, datetime | None] = {}
        jobs_pending = 0
        for job in jobs:
            job_name = getattr(job, "job_name", None) or getattr(job, "job_id", "")
            next_run_times[str(job_name)] = getattr(job, "next_run_time", None)
            if getattr(job, "is_pending_handler", False):
                jobs_pending += 1
        return SchedulerHealth(
            running=running,
            jobs_total=len(jobs),
            jobs_pending=jobs_pending,
            next_run_times=next_run_times,
        )

    def _bar_pipeline_getter() -> BarPipelineHealth:
        if bar_pipeline_runner is None:
            return BarPipelineHealth(wired=False)
        watermark = getattr(bar_pipeline_runner, "last_watermark", None)
        stale = getattr(bar_pipeline_runner, "stale_seconds", None)
        return BarPipelineHealth(
            wired=True,
            last_watermark=watermark,
            stale_seconds=stale,
        )

    def _notification_getter() -> NotificationWorkerHealth:
        if notification_worker is None:
            return NotificationWorkerHealth(wired=False)
        running_attr = getattr(notification_worker, "running", None)
        running = bool(running_attr() if callable(running_attr) else running_attr)
        last_drain_at = getattr(notification_worker, "last_drain_at", None)
        return NotificationWorkerHealth(
            wired=True,
            running=running,
            last_drain_at=last_drain_at,
        )

    def _dead_man_getter() -> DeadManHealth:
        if dead_man_loop is None:
            return DeadManHealth(wired=False)
        running_attr = getattr(dead_man_loop, "is_running", None)
        running = bool(running_attr() if callable(running_attr) else running_attr)
        last_heartbeat = getattr(dead_man_loop, "last_heartbeat_at", None)
        stale = getattr(dead_man_loop, "stale_seconds", None)
        return DeadManHealth(
            wired=True,
            running=running,
            last_heartbeat_at=last_heartbeat,
            stale_seconds=stale,
        )

    return HealthDeps(
        started_at_utc=started_at_utc or datetime.now(UTC),
        storage_getter=_storage_getter,
        scheduler_getter=_scheduler_getter,
        bar_pipeline_getter=_bar_pipeline_getter,
        notification_worker_getter=_notification_getter,
        dead_man_getter=_dead_man_getter,
    )


def _build_scheduler_service(
    config: RuntimeConfig,
    storage: Any,
) -> AsyncIOSchedulerService:
    """Build the real :class:`AsyncIOSchedulerService` from runtime config.

    Wires the v0 ``SchedulerDeps`` envelope (storage engine + parsed
    ``schedule.yaml`` + ``SystemContext``) into the APScheduler-backed
    service that registers every job from
    :mod:`ict_trader.scheduler.jobs`. The PG jobstore URL is the sync
    psycopg2 form per scheduler spec §4.1; if it cannot be assembled we
    raise :class:`StartupError` so the daemon refuses to boot rather
    than silently swallowing missing credentials.
    """

    AsyncIOSchedulerService._reset_for_test()  # idempotent re-build during reload
    deps = SchedulerDeps(
        storage_engine=storage,
        schedule_config=config.schedule,
        system_context=config.system,
    )
    jobstore_url = config.storage.sync_database_url()
    if not jobstore_url:
        raise StartupError(
            "scheduler jobstore URL is empty; ensure POSTGRES_PASSWORD or "
            "DATABASE_URL is set so storage.sync_database_url() can resolve",
        )
    return AsyncIOSchedulerService.from_config(
        deps=deps,
        jobstore_url=jobstore_url,
    )


def _build_bar_pipeline_runner(_config: RuntimeConfig) -> BarPipelineRunner:
    """Build the daemon's :class:`BarPipelineRunner` instance.

    v0 wires the runner without an attached :class:`ClosedBarSource`:
    paper-sim mode does not yet replay recorded captures inside the
    long-running daemon (that integration lands in
    INN-bar-pipeline-consumer). The runner is still a real instance
    rather than ``None`` so the lifespan exercises ``start()`` /
    ``shutdown()`` and the ``/health`` probe reports
    ``wired=true`` + ``last_watermark=null`` instead of ``wired=false``,
    matching CLI spec §6.5 ``bar_pipeline`` shape once the consumer
    plug-in is registered.
    """

    return BarPipelineRunner(source=None)


def _try_build_notification_worker(
    _config: RuntimeConfig, _storage: Any
) -> Any | None:
    """Try-import the notification worker; return None when missing.

    Per spec §1.2.10 the worker import lives behind a try-except so the
    daemon still boots while INN-LEAD-Notification is in flight.
    """

    try:
        import importlib

        worker_mod = importlib.import_module("ict_trader.notification.worker")
    except ImportError as exc:
        logger.warning(
            "notification_worker_module_missing exc=%s", exc.__class__.__name__
        )
        return None

    pg_queue_worker = getattr(worker_mod, "PgQueueWorker", None)
    if pg_queue_worker is None:
        logger.warning(
            "notification_worker_class_missing — daemon continuing without queue drain"
        )
        return None

    from_config = getattr(pg_queue_worker, "from_config", None)
    if not callable(from_config):
        logger.warning("notification_worker_factory_missing")
        return None
    try:
        return from_config(_config, storage=_storage)
    except Exception:
        logger.exception("notification_worker_factory_failed")
        return None


def run(
    instrument: str = typer.Option(
        "NQ", "--instrument", help="Instrument symbol (default NQ)."
    ),
    mode: str = typer.Option(
        "paper-sim",
        "--mode",
        help="Execution mode (v0: paper-sim only).",
    ),
    config_dir: Path = typer.Option(
        Path("config"),
        "--config-dir",
        help="Config directory containing system.yaml + schedule.yaml.",
    ),
) -> None:
    """Run the production paper-trading daemon (single-process asyncio app).

    Loads ``config/system.yaml`` + ``config/schedule.yaml``, builds the
    daemon components, then drives the asyncio loop through the 5
    component lifespans. SIGTERM / SIGINT triggers reverse shutdown
    (FastAPI → bar pipeline → notification → scheduler → storage) per
    spec §3.3.
    """

    if mode != "paper-sim":
        raise typer.BadParameter(
            f"--mode {mode!r} not supported in v0; only 'paper-sim' is wired",
        )

    config = load_runtime_config(config_dir)
    bootstrap_logging(log_format=config.log_format)
    logger.info(
        "paper_run_starting instrument=%s mode=%s config_dir=%s",
        instrument,
        mode,
        config.config_dir,
    )

    try:
        components = build_daemon_components(config)
    except Exception as exc:
        logger.exception("paper_run_component_build_failed")
        raise typer.Exit(code=1) from exc

    try:
        exit_code = asyncio.run(run_daemon(components))
    except StartupError as exc:
        logger.error("paper_run_startup_failed reason=%s", exc)
        raise typer.Exit(code=1) from exc

    raise typer.Exit(code=exit_code)


__all__ = [
    "DaemonComponents",
    "build_daemon_components",
    "build_health_deps",
    "run",
    "run_daemon",
]
