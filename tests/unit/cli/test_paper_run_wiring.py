"""Unit tests for the daemon factories that wire bar pipeline + dead-man.

Covers (INN-192):
    * ``_build_bar_pipeline_runner`` returns a wired ``BarPipelineRunner``
      backed by a JSONL recorded-live capture.
    * The runner's source advances ``last_watermark`` when started under
      asyncio + the longest contiguous slice of the fixture.
    * ``_build_dead_man_loop`` constructs a real ``DeadManHeartbeatLoop``
      backed by ``DeadManSwitch`` + ``PaperSimBrokerAdapter``.
    * ``build_daemon_components`` plumbs the same shutdown event into
      both the dead-man loop and the daemon runner.
    * Replay mode + live mode share the same ``BarPipelineRunner``
      lifecycle entry points.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ict_trader.cli.commands import paper_run
from ict_trader.data_pipeline.bar_pipeline_runner import BarPipelineRunner
from ict_trader.data_pipeline.recorded_live_source import RecordedLiveCandleSource
from ict_trader.risk_engine.dead_man_switch import (
    DeadManHeartbeatLoop,
    DeadManSwitch,
)


def _row(sequence: int, ts: datetime) -> dict[str, object]:
    return {
        "symbol": "NQ 06-26",
        "timeframe": "1m",
        "ts_utc": ts.isoformat().replace("+00:00", "Z"),
        "open": "24617.75",
        "high": "24620",
        "low": "24616",
        "close": "24617.25",
        "volume": "111",
        "is_closed": True,
        "sequence_number": sequence,
        "source_id": "local_historical_nq_06_26_1m_full_session",
    }


@pytest.fixture
def replay_fixture(tmp_path: Path) -> Path:
    base = datetime(2026, 3, 19, 22, 1, tzinfo=UTC)
    rows = [_row(i, base + timedelta(minutes=i)) for i in range(5)]
    path = tmp_path / "nq_session.jsonl"
    path.write_text(
        "\n".join(json.dumps(row, separators=(",", ":")) for row in rows) + "\n",
        encoding="utf-8",
    )
    return path


def test_build_bar_pipeline_runner_replay_wires_recorded_live_source(
    replay_fixture: Path,
) -> None:
    runner = paper_run._build_bar_pipeline_runner(
        _config=None,  # type: ignore[arg-type]
        replay_path=replay_fixture,
    )

    assert isinstance(runner, BarPipelineRunner)
    assert runner.wired is True
    assert isinstance(runner._source, RecordedLiveCandleSource)


def test_build_bar_pipeline_runner_live_mode_unwired() -> None:
    """Same factory, no replay path → unwired runner (live broker WS placeholder)."""

    runner = paper_run._build_bar_pipeline_runner(
        _config=None,  # type: ignore[arg-type]
        replay_path=None,
    )
    assert isinstance(runner, BarPipelineRunner)
    assert runner.wired is False
    assert runner.last_watermark is None


async def test_replay_runner_advances_watermark(replay_fixture: Path) -> None:
    """End-to-end: starting the replay runner drains the fixture in AFAP mode."""

    runner = paper_run._build_bar_pipeline_runner(
        _config=None,  # type: ignore[arg-type]
        replay_path=replay_fixture,
    )
    await runner.start()
    try:
        for _ in range(50):
            if runner.last_watermark is not None:
                break
            await asyncio.sleep(0.01)
    finally:
        await runner.shutdown()
    assert runner.last_watermark is not None
    expected_last = datetime(2026, 3, 19, 22, 5, tzinfo=UTC)
    assert runner.last_watermark == expected_last


def test_build_dead_man_loop_constructs_real_components() -> None:
    shutdown_event = asyncio.Event()
    loop = paper_run._build_dead_man_loop(
        shutdown_event=shutdown_event,
        started_at_utc=datetime.now(UTC),
    )
    assert isinstance(loop, DeadManHeartbeatLoop)
    assert isinstance(loop._switch, DeadManSwitch)
    # Broker is the in-process paper-sim adapter — flatten_all is a coroutine.
    assert callable(loop._broker.flatten_all)
    assert loop._shutdown_event is shutdown_event


async def test_dead_man_loop_evaluates_using_real_switch() -> None:
    """The loop's ``tick_once`` records a heartbeat + runs evaluate (real chain)."""

    shutdown_event = asyncio.Event()
    loop = paper_run._build_dead_man_loop(
        shutdown_event=shutdown_event,
        started_at_utc=datetime.now(UTC),
    )
    result = await loop.tick_once()
    assert result.fired is False
    assert result.last_heartbeat_at is not None


async def test_run_daemon_replay_advances_health_watermark(
    replay_fixture: Path,
) -> None:
    """run_daemon end-to-end: replay runner forwards watermark to /health getter."""

    from ict_trader.cli.commands.paper_run import (
        DaemonComponents,
        build_health_deps,
        run_daemon,
    )

    class _Storage:
        engine = None

        async def healthcheck(self) -> bool:
            return True

        async def aclose(self) -> None:
            pass

    class _Scheduler:
        running = True
        is_running = True

        async def start(self) -> None:
            pass

        async def shutdown(self, *, wait: bool = True) -> None:
            pass

        def list_jobs(self) -> list[object]:
            return []

    class _Uvicorn:
        def __init__(self) -> None:
            self.should_exit = False
            self.started = False

        async def serve(self) -> None:
            self.started = True
            while not self.should_exit:
                await asyncio.sleep(0.01)

    runner = paper_run._build_bar_pipeline_runner(
        _config=None,  # type: ignore[arg-type]
        replay_path=replay_fixture,
    )
    shutdown_event = asyncio.Event()
    dead_man = paper_run._build_dead_man_loop(
        shutdown_event=shutdown_event,
        started_at_utc=datetime.now(UTC),
    )
    health_deps = build_health_deps(
        storage=_Storage(),
        scheduler=_Scheduler(),
        notification_worker=None,
        bar_pipeline_runner=runner,
        dead_man_loop=dead_man,
    )

    components = DaemonComponents(
        storage=_Storage(),
        scheduler=_Scheduler(),
        notification_worker=None,
        bar_pipeline_runner=runner,
        metrics_server=_Uvicorn(),
        health_server=_Uvicorn(),
        dead_man_loop=dead_man,
    )

    async def trip() -> None:
        for _ in range(200):
            if runner.last_watermark is not None:
                break
            await asyncio.sleep(0.01)
        shutdown_event.set()

    trip_task = asyncio.create_task(trip())
    exit_code = await asyncio.wait_for(
        run_daemon(components, shutdown_event=shutdown_event, install_signals=False),
        timeout=5.0,
    )
    await trip_task
    assert exit_code == 0

    # Health getter should reflect the runner's advanced watermark
    bar_segment = health_deps.bar_pipeline_getter()
    assert bar_segment.wired is True
    assert bar_segment.last_watermark is not None
    expected_last = datetime(2026, 3, 19, 22, 5, tzinfo=UTC)
    assert bar_segment.last_watermark == expected_last


async def test_run_daemon_duration_flag_triggers_shutdown() -> None:
    """``duration_seconds`` budget flips the shutdown event without SIGTERM."""

    from ict_trader.cli.commands.paper_run import DaemonComponents, run_daemon

    class _Storage:
        async def healthcheck(self) -> bool:
            return True

        async def aclose(self) -> None:
            pass

    class _Scheduler:
        async def start(self) -> None:
            pass

        async def shutdown(self, *, wait: bool = True) -> None:
            pass

    class _Uvicorn:
        def __init__(self) -> None:
            self.should_exit = False
            self.started = False

        async def serve(self) -> None:
            self.started = True
            while not self.should_exit:
                await asyncio.sleep(0.01)

    class _Loop:
        is_running = False

        async def start(self) -> None:
            self.is_running = True

        async def stop(self) -> None:
            self.is_running = False

    components = DaemonComponents(
        storage=_Storage(),
        scheduler=_Scheduler(),
        notification_worker=None,
        bar_pipeline_runner=None,
        metrics_server=_Uvicorn(),
        health_server=_Uvicorn(),
        dead_man_loop=_Loop(),
    )

    shutdown_event = asyncio.Event()
    start_loop = asyncio.get_running_loop()
    started = start_loop.time()
    exit_code = await asyncio.wait_for(
        run_daemon(
            components,
            shutdown_event=shutdown_event,
            install_signals=False,
            duration_seconds=0.3,
        ),
        timeout=5.0,
    )
    elapsed = start_loop.time() - started
    assert exit_code == 0
    assert elapsed >= 0.2
    assert shutdown_event.is_set()
