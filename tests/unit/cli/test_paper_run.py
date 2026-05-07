"""Lifecycle + reverse shutdown order tests for ``paper_run.run_daemon``.

Per ``docs/m2/cli_layer_contract.md`` §6.1 — uses mock storage /
scheduler / notification / FastAPI server objects to verify that the
``AsyncExitStack`` reverses startup order on shutdown and that the
shutdown signal handler trips ``shutdown_event``.
"""

from __future__ import annotations

import asyncio
import signal
from typing import Any

import pytest

from ict_trader.cli.commands import paper_run
from ict_trader.cli.commands.paper_run import DaemonComponents, run_daemon
from ict_trader.cli.lifecycle import StartupError


class _SequenceTracker:
    def __init__(self) -> None:
        self.events: list[str] = []

    def record(self, name: str) -> None:
        self.events.append(name)


class _MockStorage:
    def __init__(self, tracker: _SequenceTracker, *, healthy: bool = True) -> None:
        self._tracker = tracker
        self._healthy = healthy

    async def healthcheck(self) -> bool:
        self._tracker.record("storage.healthcheck")
        return self._healthy

    async def aclose(self) -> None:
        self._tracker.record("storage.aclose")


class _MockScheduler:
    def __init__(self, tracker: _SequenceTracker) -> None:
        self._tracker = tracker

    async def start(self) -> None:
        self._tracker.record("scheduler.start")

    async def shutdown(self, *, wait: bool = True) -> None:
        self._tracker.record(f"scheduler.shutdown(wait={wait})")


class _MockWorker:
    def __init__(self, tracker: _SequenceTracker) -> None:
        self._tracker = tracker

    async def start(self) -> None:
        self._tracker.record("worker.start")

    async def shutdown(self) -> None:
        self._tracker.record("worker.shutdown")


class _MockUvicornServer:
    """Minimal uvicorn.Server stand-in — exposes ``serve()`` + ``should_exit``."""

    def __init__(self, tracker: _SequenceTracker, name: str) -> None:
        self._tracker = tracker
        self._name = name
        self.should_exit = False
        self.started = False

    async def serve(self) -> None:
        self._tracker.record(f"{self._name}.serve_start")
        self.started = True
        try:
            while not self.should_exit:
                await asyncio.sleep(0.01)
        finally:
            self._tracker.record(f"{self._name}.serve_stop")


class _MockDeadManLoop:
    def __init__(self, tracker: _SequenceTracker) -> None:
        self._tracker = tracker
        self.is_running = False

    async def start(self) -> None:
        self._tracker.record("dead_man.start")
        self.is_running = True

    async def stop(self) -> None:
        self._tracker.record("dead_man.stop")
        self.is_running = False


@pytest.fixture
def tracker() -> _SequenceTracker:
    return _SequenceTracker()


@pytest.fixture
def components(tracker: _SequenceTracker) -> DaemonComponents:
    return DaemonComponents(
        storage=_MockStorage(tracker),
        scheduler=_MockScheduler(tracker),
        notification_worker=_MockWorker(tracker),
        bar_pipeline_runner=None,
        metrics_server=_MockUvicornServer(tracker, "metrics"),
        health_server=_MockUvicornServer(tracker, "health"),
        dead_man_loop=_MockDeadManLoop(tracker),
    )


async def test_run_daemon_reverse_shutdown_order(
    tracker: _SequenceTracker, components: DaemonComponents
) -> None:
    shutdown_event = asyncio.Event()

    async def _trip_shutdown() -> None:
        # Allow uvicorn mocks to mark themselves started.
        for _ in range(40):
            if components.metrics_server.started and components.health_server.started:
                break
            await asyncio.sleep(0.02)
        shutdown_event.set()

    runner_task = asyncio.create_task(
        run_daemon(
            components,
            shutdown_event=shutdown_event,
            install_signals=False,
        )
    )
    asyncio.create_task(_trip_shutdown())
    exit_code = await asyncio.wait_for(runner_task, timeout=5.0)
    assert exit_code == 0

    # Forward order: storage health → scheduler.start → worker.start → uvicorn serve
    assert tracker.events.index("storage.healthcheck") < tracker.events.index("scheduler.start")
    assert tracker.events.index("scheduler.start") < tracker.events.index("worker.start")
    assert tracker.events.index("worker.start") < tracker.events.index("metrics.serve_start")

    # Reverse shutdown: uvicorn stop → worker.shutdown → scheduler.shutdown → storage.aclose
    metrics_stop_idx = tracker.events.index("metrics.serve_stop")
    worker_idx = tracker.events.index("worker.shutdown")
    scheduler_idx = tracker.events.index("scheduler.shutdown(wait=True)")
    storage_idx = tracker.events.index("storage.aclose")
    assert metrics_stop_idx < worker_idx < scheduler_idx < storage_idx


async def test_run_daemon_storage_unhealthy_raises_startup_error(
    tracker: _SequenceTracker, components: DaemonComponents
) -> None:
    components = DaemonComponents(
        storage=_MockStorage(tracker, healthy=False),
        scheduler=components.scheduler,
        notification_worker=components.notification_worker,
        bar_pipeline_runner=components.bar_pipeline_runner,
        metrics_server=components.metrics_server,
        health_server=components.health_server,
        dead_man_loop=components.dead_man_loop,
    )
    shutdown_event = asyncio.Event()
    with pytest.raises(StartupError, match="storage healthcheck"):
        await asyncio.wait_for(
            run_daemon(components, shutdown_event=shutdown_event, install_signals=False),
            timeout=5.0,
        )


async def test_run_daemon_total_shutdown_under_5s(
    tracker: _SequenceTracker, components: DaemonComponents
) -> None:
    shutdown_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    async def _trip() -> None:
        for _ in range(40):
            if components.metrics_server.started and components.health_server.started:
                break
            await asyncio.sleep(0.02)
        shutdown_event.set()

    start = loop.time()
    asyncio.create_task(_trip())
    exit_code = await asyncio.wait_for(
        run_daemon(components, shutdown_event=shutdown_event, install_signals=False),
        timeout=5.0,
    )
    elapsed = loop.time() - start
    assert exit_code == 0
    assert elapsed < 5.0


async def test_run_daemon_handles_missing_notification_worker(
    tracker: _SequenceTracker, components: DaemonComponents
) -> None:
    components = DaemonComponents(
        storage=components.storage,
        scheduler=components.scheduler,
        notification_worker=None,
        bar_pipeline_runner=None,
        metrics_server=components.metrics_server,
        health_server=components.health_server,
        dead_man_loop=components.dead_man_loop,
    )
    shutdown_event = asyncio.Event()

    async def _trip() -> None:
        for _ in range(40):
            if components.metrics_server.started and components.health_server.started:
                break
            await asyncio.sleep(0.02)
        shutdown_event.set()

    asyncio.create_task(_trip())
    exit_code = await asyncio.wait_for(
        run_daemon(components, shutdown_event=shutdown_event, install_signals=False),
        timeout=5.0,
    )
    assert exit_code == 0
    assert "worker.start" not in tracker.events
    assert "worker.shutdown" not in tracker.events


async def test_signal_handler_sets_shutdown_event(monkeypatch: pytest.MonkeyPatch) -> None:
    """``install_signal_handlers`` registers SIGTERM + SIGINT against the loop."""

    from ict_trader.cli.signals import install_signal_handlers

    shutdown_event = asyncio.Event()
    registered: list[int] = []

    real_loop = asyncio.get_running_loop()
    real_add = real_loop.add_signal_handler

    def _spy(sig: int, callback: Any, *args: Any) -> None:
        registered.append(sig)
        real_add(sig, callback, *args)

    monkeypatch.setattr(real_loop, "add_signal_handler", _spy)
    install_signal_handlers(shutdown_event)
    assert int(signal.SIGTERM) in registered
    assert int(signal.SIGINT) in registered


def test_build_daemon_components_returns_handles(monkeypatch: pytest.MonkeyPatch) -> None:
    """``build_daemon_components`` wires real scheduler + bar pipeline runner."""

    from ict_trader.scheduler.config import (
        JobScheduleEntry,
        ScheduleConfig,
        SystemContext,
        TriggerSpec,
    )
    from ict_trader.scheduler.service import AsyncIOSchedulerService

    class _StubStorageConfig:
        def sync_database_url(self) -> str:
            return "postgresql+psycopg2://stub:stub@localhost:5432/stub"

    class _StubStorage:
        config = _StubStorageConfig()

        @classmethod
        def from_config(cls, _cfg: Any) -> _StubStorage:
            return cls()

    class _StubUvicornServer:
        def __init__(self, config: Any) -> None:
            self.config = config
            self.should_exit = False

    monkeypatch.setattr("ict_trader.storage.db.StorageEngine", _StubStorage)
    monkeypatch.setattr("uvicorn.Server", _StubUvicornServer)

    storage_cfg = _StubStorageConfig()
    schedule = ScheduleConfig(
        timezone="America/New_York",
        jobs=(
            JobScheduleEntry(
                job_name="health_check",
                trigger=TriggerSpec(
                    kind="cron",
                    cron_expressions=("* * * * *",),
                    timezone="America/New_York",
                ),
                misfire_grace_time_seconds=30,
                coalesce=False,
                max_instances=1,
            ),
        ),
    )
    system = SystemContext()

    class _StubConfig:
        def __init__(self) -> None:
            self.storage = storage_cfg
            self.schedule = schedule
            self.system = system
            self.metrics_port = 19090
            self.health_port = 19091

    AsyncIOSchedulerService._reset_for_test()
    try:
        components = paper_run.build_daemon_components(_StubConfig())  # type: ignore[arg-type]
        assert components.storage is not None
        assert components.scheduler is not None
        assert components.metrics_server is not None
        assert components.health_server is not None
        # bar pipeline runner is now a real instance, not None.
        assert components.bar_pipeline_runner is not None
        assert hasattr(components.bar_pipeline_runner, "start")
        assert hasattr(components.bar_pipeline_runner, "shutdown")
    finally:
        AsyncIOSchedulerService._reset_for_test()
