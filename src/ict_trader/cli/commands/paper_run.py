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

from ict_trader.adapters.broker.instruments import BrokerInstrumentRegistry
from ict_trader.adapters.broker.paper_sim import PaperSimBrokerAdapter
from ict_trader.adapters.llm import LLMClient, LLMClientError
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
from ict_trader.bias_engine.aggregator import NarrativeAggregator
from ict_trader.bias_engine.daily import DailyBiasEngine
from ict_trader.bias_engine.intraday import IntradayBiasEngine
from ict_trader.bias_engine.session import SessionBiasEngine
from ict_trader.bias_engine.weekly import WeeklyBiasEngine
from ict_trader.cli import lifecycle as lifespan_mod
from ict_trader.cli.config_loader import RuntimeConfig, load_runtime_config
from ict_trader.cli.lifecycle import StartupError
from ict_trader.cli.logging_bootstrap import bootstrap_logging
from ict_trader.cli.signals import install_signal_handlers
from ict_trader.confluence_engine import ConfluenceEngine
from ict_trader.data_pipeline.bar_pipeline_runner import BarPipelineRunner
from ict_trader.data_pipeline.bar_pipeline_step_handler import (
    BarPipelineStepHandler,
    BarPipelineStepHandlerConfig,
    MarketStructureDetectorPool,
    make_static_account_state_provider,
)
from ict_trader.data_pipeline.jsonl_candle_fetcher import JsonlCandleRangeFetcher
from ict_trader.data_pipeline.recorded_live_source import (
    AsFastAsPossiblePacing,
    RecordedLiveCandleSource,
    RecordedLiveReplayConfig,
)
from ict_trader.entry_engine.ote import OTEEntryDetector
from ict_trader.entry_engine.unicorn import UnicornEntryDetector
from ict_trader.market_structure.detector_stack import M1DetectorStackConfig
from ict_trader.risk_engine.dead_man_switch import (
    DeadManHeartbeatLoop,
    DeadManSwitch,
    DeadManSwitchConfig,
)
from ict_trader.risk_engine.r1_config import RiskV1Config, RiskV1ConfigError
from ict_trader.risk_engine.r1_sizing import SizingEngine
from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.service import AsyncIOSchedulerService
from ict_trader.setup_engine.engine import SetupStateEngine
from ict_trader.storage.db import transactional_session
from ict_trader.storage.health import (
    DEFAULT_EXPECTED_EXTENSIONS,
    StorageHealthSnapshot,
    check_db_health,
    get_expected_alembic_head,
)
from ict_trader.storage.repositories.audit_log import AuditLogRepo
from ict_trader.storage.repositories.llm_call_log import LLMCallLogRepo
from ict_trader.storage.types import AuditLogEntry, LLMCallLogEntry
from ict_trader.time_engine import CalendarConfig, TimeEngine

logger = logging.getLogger("ict_trader.cli.paper_run")


@dataclass(frozen=True)
class DaemonComponents:
    """Pre-built handles passed into :func:`run_daemon`.

    Storage / scheduler / notification / bar pipeline / dead-man /
    metrics_server / health_server map 1:1 onto the lifespans in
    :mod:`ict_trader.cli.lifecycle`. Every component is constructed by
    the daemon factory; tests inject mocks. ``notification_worker``
    remains optional because spec §1.2.10 keeps the worker behind a
    try-import while the queue worker batch is rolling out.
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
    duration_seconds: float | None = None,
) -> int:
    """Run the daemon until ``shutdown_event`` is set.

    Composes the 5 component lifespans in spec order (storage →
    scheduler → notification → bar pipeline → fastapi servers) inside
    a single ``AsyncExitStack`` so shutdown reverses automatically. On
    successful exit returns ``0``; startup failures bubble out as
    :class:`StartupError` to be mapped by the Typer callback to exit
    code ``1``.

    ``duration_seconds`` lets callers (smoke tests, ``--duration``
    flag) set an upper bound on the daemon run; the shutdown event is
    flipped automatically once the budget elapses while still letting
    SIGTERM trip earlier.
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
        if components.dead_man_loop is None:
            raise StartupError(
                "dead_man_loop is required; build_daemon_components wires it",
            )
        await stack.enter_async_context(
            lifespan_mod.dead_man_lifespan(components.dead_man_loop)
        )
        await stack.enter_async_context(
            lifespan_mod.fastapi_servers_lifespan(
                components.metrics_server,
                components.health_server,
                ready_timeout_seconds=fastapi_ready_timeout_seconds,
            )
        )
        logger.info("paper_run_daemon_ready")
        await _await_shutdown(shutdown_event, duration_seconds)
        logger.info("paper_run_shutdown_initiated")
    logger.info("paper_run_shutdown_complete")
    return 0


async def _await_shutdown(
    shutdown_event: asyncio.Event,
    duration_seconds: float | None,
) -> None:
    if duration_seconds is None:
        await shutdown_event.wait()
        return
    try:
        await asyncio.wait_for(shutdown_event.wait(), timeout=duration_seconds)
    except TimeoutError:
        logger.info(
            "paper_run_duration_elapsed seconds=%.1f", float(duration_seconds)
        )
        shutdown_event.set()


def build_daemon_components(
    config: RuntimeConfig,
    *,
    shutdown_event: asyncio.Event | None = None,
    replay_path: Path | None = None,
    started_at_utc: datetime | None = None,
) -> DaemonComponents:
    """Build real daemon component handles from the runtime config.

    Kept module-level so the Typer callback can call it once and tests
    can monkey-patch in mock builders. ``shutdown_event`` is shared
    with :func:`run_daemon` so the dead-man loop can flip the daemon's
    shutdown signal when ``flatten_all`` fires. ``replay_path`` selects
    the JSONL recorded-live capture the bar pipeline replays from when
    set; otherwise the runner is wired up empty (live path arrives in a
    follow-up broker-WS PR but uses the same lifecycle).
    """

    from ict_trader.storage.db import StorageEngine

    storage = StorageEngine.from_config(config.storage)

    scheduler = _build_scheduler_service(config, storage)
    notification_worker = _try_build_notification_worker(config, storage)
    broker = PaperSimBrokerAdapter(BrokerInstrumentRegistry.default_micro_futures())
    bar_pipeline_runner = _build_bar_pipeline_runner(
        config,
        replay_path=replay_path,
        storage=storage,
        broker=broker,
    )
    dead_man_loop = _build_dead_man_loop(
        shutdown_event=shutdown_event,
        started_at_utc=started_at_utc,
        broker=broker,
    )

    health_deps = build_health_deps(
        storage=storage,
        scheduler=scheduler,
        notification_worker=notification_worker,
        bar_pipeline_runner=bar_pipeline_runner,
        dead_man_loop=dead_man_loop,
        started_at_utc=started_at_utc,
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
        dead_man_loop=dead_man_loop,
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

    The factory adapts the real component shapes (``StorageEngine``,
    APScheduler service, ``PgQueueWorker``, ``BarPipelineRunner``,
    ``DeadManHeartbeatLoop``) onto the typed getters consumed by
    :func:`render_health` without leaking component internals into the
    API surface.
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
        switch = getattr(dead_man_loop, "_switch", None)
        last_heartbeat = getattr(switch, "last_heartbeat_at", None)
        stale: float | None = None
        if last_heartbeat is not None:
            stale = max(
                0.0, (datetime.now(UTC) - last_heartbeat).total_seconds()
            )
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


def _build_bar_pipeline_runner(
    config: RuntimeConfig | None = None,
    *,
    replay_path: Path | None,
    storage: Any = None,
    broker: PaperSimBrokerAdapter | None = None,
) -> BarPipelineRunner:
    """Build the daemon's :class:`BarPipelineRunner` with full chain handler.

    ``replay_path`` selects the JSONL recorded-live capture the runner
    consumes via :class:`RecordedLiveCandleSource` (§1.2.11 双数据源同
    pipeline — the same runner contract serves the live broker WS
    once that adapter lands). Falling back to ``source=None`` keeps
    the daemon healthy in environments where no replay capture is
    pinned, while still exercising the runner lifecycle.

    Per INN-195: the runner's ``step_handler`` slot used to be ``None``,
    leaving SD2 e2e with 0 audit_log trade rows. We now wire a real
    :class:`BarPipelineStepHandler` whenever ``config`` + ``storage`` +
    ``broker`` are provided (production path). Tests that exercise only
    the runner lifecycle pass ``config=None`` and get the legacy
    ``step_handler=None`` shape — the chain is opt-in so we don't
    change runner-only test contracts.
    """

    if replay_path is None:
        return BarPipelineRunner(source=None)

    fetcher = JsonlCandleRangeFetcher(replay_path)
    summary = fetcher.summary()
    replay_config = RecordedLiveReplayConfig(
        source_id=summary.source_id,
        symbol=summary.symbol,
        timeframe=summary.timeframe,
        start_ts=summary.longest_contiguous_start,
        end_ts=summary.longest_contiguous_end,
        pacing=AsFastAsPossiblePacing(),
    )
    source = RecordedLiveCandleSource(
        config=replay_config,
        candles_repo=fetcher,
    )
    logger.info(
        "bar_pipeline_replay_wired path=%s symbol=%s timeframe=%s rows=%d range=[%s,%s]",
        summary.path,
        summary.symbol,
        summary.timeframe.value,
        summary.longest_contiguous_count,
        summary.longest_contiguous_start.isoformat(),
        summary.longest_contiguous_end.isoformat(),
    )

    if config is None or storage is None or broker is None:
        return BarPipelineRunner(source=source)
    step_handler = _build_bar_pipeline_step_handler(
        config=config,
        symbol=summary.symbol,
        storage=storage,
        broker=broker,
    )
    return BarPipelineRunner(source=source, step_handler=step_handler)


def _build_bar_pipeline_step_handler(
    *,
    config: RuntimeConfig,
    symbol: str,
    storage: Any,
    broker: PaperSimBrokerAdapter,
) -> BarPipelineStepHandler:
    """Assemble the trade-flow chain handler bound to a single instrument.

    All component handles are constructed from yaml config; failures fall
    back to defaults so the daemon still boots. The audit writer opens a
    short transactional session per row — fine for replay throughput,
    rewrite to a bulk channel once we measure pressure on the PG pool.
    """

    detector_pool = MarketStructureDetectorPool(
        detector_config=M1DetectorStackConfig(
            require_contiguous_timestamps=False,
        ),
    )
    unicorn_detector = UnicornEntryDetector()
    ote_detector = OTEEntryDetector()

    confluence_path = config.config_dir / "confluence_weights.yaml"
    if confluence_path.exists():
        confluence_engine = ConfluenceEngine.from_yaml(confluence_path)
    else:
        confluence_engine = ConfluenceEngine()

    try:
        llm_client = LLMClient.from_default_config(
            config.config_dir / "llm.yaml",
            pricing_path=config.config_dir / "llm_pricing.yaml",
            call_log_writer=_build_llm_call_log_writer(storage),
        )
    except (LLMClientError, FileNotFoundError) as exc:
        raise StartupError(
            f"daily-bias LLM client not available: {exc!s}",
        ) from exc
    bias_engine = DailyBiasEngine(llm_client=llm_client)
    weekly_bias_engine = WeeklyBiasEngine(llm_client=llm_client)
    session_bias_engine = SessionBiasEngine(llm_client=llm_client)
    intraday_bias_engine = IntradayBiasEngine(llm_client=llm_client)
    narrative_aggregator = NarrativeAggregator()

    risk_v1_path = config.config_dir / "risk_v1.yaml"
    try:
        risk_config = RiskV1Config.from_yaml(risk_v1_path)
    except (RiskV1ConfigError, FileNotFoundError) as exc:
        logger.warning(
            "risk_v1_config_unavailable path=%s reason=%s; falling back to defaults",
            risk_v1_path,
            exc.__class__.__name__,
        )
        risk_config = RiskV1Config()
    sizing_engine = SizingEngine(risk_config)

    setup_state_engine = SetupStateEngine()

    calendar_path = config.config_dir / "calendar.yaml"
    time_engine: TimeEngine | None
    if calendar_path.exists():
        try:
            time_engine = TimeEngine(CalendarConfig.from_yaml(calendar_path))
        except Exception:
            logger.exception("time_engine_unavailable; bar_pipeline running without timing context")
            time_engine = None
    else:
        time_engine = None

    audit_writer = _build_audit_writer(storage)
    account_state_provider = make_static_account_state_provider(broker=broker)

    handler = BarPipelineStepHandler(
        symbol=symbol,
        detector_pool=detector_pool,
        unicorn_detector=unicorn_detector,
        ote_detector=ote_detector,
        confluence_engine=confluence_engine,
        bias_engine=bias_engine,
        setup_state_engine=setup_state_engine,
        sizing_engine=sizing_engine,
        broker=broker,
        time_engine=time_engine,
        audit_writer=audit_writer,
        account_state_provider=account_state_provider,
        risk_config=risk_config,
        config=BarPipelineStepHandlerConfig(),
        weekly_bias_engine=weekly_bias_engine,
        session_bias_engine=session_bias_engine,
        intraday_bias_engine=intraday_bias_engine,
        narrative_aggregator=narrative_aggregator,
    )
    logger.info(
        "bar_pipeline_step_handler_wired symbol=%s detector_pool=on "
        "bias_engine=on confluence_engine=on weekly_bias=on session_bias=on "
        "intraday_bias=on narrative_aggregator=on",
        symbol,
    )
    return handler


def _build_llm_call_log_writer(storage: Any) -> Any:
    """Return an async callable that persists one ``LLMCallLogEntry`` per call.

    Mirrors :func:`_build_audit_writer` — fresh transactional session per row,
    failures logged but never propagated so a transient PG hiccup cannot turn
    a successful LLM call into a daemon-side error.  Wired into the daemon's
    real ``LLMClient`` so every DeepSeek / Anthropic / Gemini invocation
    deposits a ``llm_call_log`` row carrying ``message_id`` + ``cost_usd`` +
    tokens + latency (M2 INN-196 acceptance evidence).
    """

    async def writer(entry: LLMCallLogEntry) -> None:
        try:
            async with transactional_session(storage) as session:
                repo = LLMCallLogRepo(session)
                await repo.append(entry)
        except Exception:
            logger.exception(
                "bar_pipeline_llm_call_log_writer_failed event=%s provider=%s",
                entry.event,
                entry.provider,
            )

    return writer


def _build_audit_writer(storage: Any) -> Any:
    """Return an async callable that persists one ``AuditLogEntry`` per call.

    The writer opens a fresh transactional session per row so a per-stage
    write inside the bar pipeline is fully committed before the next stage
    runs — predictable for replay-driven debugging at the cost of a
    per-row commit. The writer never raises into the caller; failures are
    logged so a transient PG hiccup cannot crash the daemon.
    """

    async def writer(entry: AuditLogEntry) -> None:
        try:
            async with transactional_session(storage) as session:
                repo = AuditLogRepo(session)
                await repo.append(entry)
        except Exception:
            logger.exception(
                "bar_pipeline_audit_writer_failed stage=%s outcome=%s",
                entry.stage,
                entry.outcome,
            )

    return writer


def _build_dead_man_loop(
    *,
    shutdown_event: asyncio.Event | None,
    started_at_utc: datetime | None,
    broker: PaperSimBrokerAdapter | None = None,
) -> DeadManHeartbeatLoop:
    """Construct the daemon's :class:`DeadManHeartbeatLoop`.

    Wires :class:`DeadManSwitch` (W3-06 R2 #130) onto the same
    :class:`PaperSimBrokerAdapter` instance the bar pipeline feeds so
    when the heartbeat stops advancing or the storage layer reports
    unhealthy, the loop calls ``broker.flatten_all`` against the actual
    open positions (W4-10 used a fresh adapter, leaving the dead-man
    blind to the in-flight book — fixed by INN-195 wave-5 wiring).
    """

    started_at = started_at_utc or datetime.now(UTC)
    switch_config = DeadManSwitchConfig()
    switch = DeadManSwitch(switch_config, started_at=started_at)
    event = shutdown_event or asyncio.Event()
    resolved_broker = broker or PaperSimBrokerAdapter(
        BrokerInstrumentRegistry.default_micro_futures(),
    )
    return DeadManHeartbeatLoop(
        switch=switch,
        broker=resolved_broker,
        shutdown_event=event,
    )


def _try_build_notification_worker(
    _config: RuntimeConfig, _storage: Any
) -> Any | None:
    """Try-import the notification worker; return None when missing.

    Per spec §1.2.10 the worker import lives behind a try-except so the
    daemon still boots while INN-LEAD-Notification is in flight.

    Bug 4 fix (INN-196): the prior call passed ``RuntimeConfig`` directly to
    ``PgQueueWorker.from_config`` which expects a ``NotificationConfig``,
    causing ``AttributeError: 'RuntimeConfig' object has no attribute
    'feishu'`` once the worker tried to read ``config.feishu.webhook``.
    The runtime loader now resolves ``notification.yaml`` into
    ``RuntimeConfig.notification`` so we can pass the right shape, and
    fall through gracefully when notification config is unavailable.
    """

    notification_config = getattr(_config, "notification", None)
    if notification_config is None:
        logger.warning(
            "notification_worker_skipped — RuntimeConfig.notification is None "
            "(notification.yaml missing or FEISHU_BOT_WEBHOOK unset)"
        )
        return None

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
        return from_config(notification_config, storage=_storage)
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
    replay_path: Path | None = typer.Option(
        None,
        "--replay",
        help=(
            "Optional JSONL recorded-live capture path. When set the bar "
            "pipeline runner replays the capture instead of waiting for the "
            "live broker WS feed (per spec §1.2.11)."
        ),
    ),
    duration: float | None = typer.Option(
        None,
        "--duration",
        help=(
            "Optional run-time budget in seconds. When set the daemon flips "
            "the shutdown event after the budget elapses; useful for smoke "
            "tests and replay verification runs."
        ),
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
        "paper_run_starting instrument=%s mode=%s config_dir=%s replay=%s duration=%s",
        instrument,
        mode,
        config.config_dir,
        replay_path,
        duration,
    )

    started_at_utc = datetime.now(UTC)
    shutdown_event = asyncio.Event()
    try:
        components = build_daemon_components(
            config,
            shutdown_event=shutdown_event,
            replay_path=replay_path,
            started_at_utc=started_at_utc,
        )
    except Exception as exc:
        logger.exception("paper_run_component_build_failed")
        raise typer.Exit(code=1) from exc

    try:
        exit_code = asyncio.run(
            run_daemon(
                components,
                shutdown_event=shutdown_event,
                duration_seconds=duration,
            )
        )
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
