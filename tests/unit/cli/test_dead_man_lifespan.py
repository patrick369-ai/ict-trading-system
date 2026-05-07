"""Daemon-integration tests for ``cli.lifecycle.dead_man_lifespan`` (INN-174).

Covers:
    * dead-man loop wired into ``run_daemon`` is started + stopped
    * ``loop=None`` is treated as the v0 placeholder path (no startup error)
    * ``optional=False`` raises ``StartupError`` when missing
"""

from __future__ import annotations

import asyncio

import pytest

from ict_trader.cli.commands.paper_run import DaemonComponents, run_daemon
from ict_trader.cli.lifecycle import StartupError, dead_man_lifespan


class _RecordingLoop:
    """In-memory dead-man loop double for daemon integration tests."""

    def __init__(self) -> None:
        self.start_calls = 0
        self.stop_calls = 0
        self.is_running = False

    async def start(self) -> None:
        self.start_calls += 1
        self.is_running = True

    async def stop(self) -> None:
        self.stop_calls += 1
        self.is_running = False


class _MockStorage:
    async def healthcheck(self) -> bool:
        return True

    async def aclose(self) -> None:
        pass


class _MockScheduler:
    async def start(self) -> None:
        pass

    async def shutdown(self, *, wait: bool = True) -> None:
        pass


class _MockUvicorn:
    def __init__(self) -> None:
        self.should_exit = False
        self.started = False

    async def serve(self) -> None:
        self.started = True
        while not self.should_exit:
            await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_dead_man_lifespan_skips_when_loop_none_and_optional() -> None:
    async with dead_man_lifespan(None, optional=True) as result:
        assert result is None


@pytest.mark.asyncio
async def test_dead_man_lifespan_raises_when_loop_none_and_required() -> None:
    with pytest.raises(StartupError, match="dead-man heartbeat loop missing"):
        async with dead_man_lifespan(None, optional=False):
            pass


@pytest.mark.asyncio
async def test_dead_man_lifespan_starts_then_stops_loop() -> None:
    loop = _RecordingLoop()
    async with dead_man_lifespan(loop) as yielded:
        assert yielded is loop
        assert loop.start_calls == 1
        assert loop.is_running
    assert loop.stop_calls == 1
    assert not loop.is_running


@pytest.mark.asyncio
async def test_run_daemon_wires_dead_man_loop_into_lifecycle() -> None:
    """End-to-end: run_daemon enters dead-man lifespan when loop supplied."""
    loop = _RecordingLoop()
    components = DaemonComponents(
        storage=_MockStorage(),
        scheduler=_MockScheduler(),
        notification_worker=None,
        bar_pipeline_runner=None,
        metrics_server=_MockUvicorn(),
        health_server=_MockUvicorn(),
        dead_man_loop=loop,
    )
    shutdown_event = asyncio.Event()

    async def trip() -> None:
        for _ in range(40):
            if loop.is_running and components.metrics_server.started:
                break
            await asyncio.sleep(0.02)
        shutdown_event.set()

    task = asyncio.create_task(
        run_daemon(components, shutdown_event=shutdown_event, install_signals=False)
    )
    trip_task = asyncio.create_task(trip())
    await asyncio.wait_for(task, timeout=5.0)
    await trip_task
    assert loop.start_calls == 1
    assert loop.stop_calls == 1


@pytest.mark.asyncio
async def test_run_daemon_default_components_dead_man_loop_is_none() -> None:
    """v0 default: builder-less components have ``dead_man_loop=None``."""
    components = DaemonComponents(
        storage=_MockStorage(),
        scheduler=_MockScheduler(),
        notification_worker=None,
        bar_pipeline_runner=None,
        metrics_server=_MockUvicorn(),
        health_server=_MockUvicorn(),
    )
    assert components.dead_man_loop is None
    shutdown_event = asyncio.Event()

    async def trip() -> None:
        for _ in range(40):
            if components.metrics_server.started:
                break
            await asyncio.sleep(0.02)
        shutdown_event.set()

    task = asyncio.create_task(
        run_daemon(components, shutdown_event=shutdown_event, install_signals=False)
    )
    trip_task = asyncio.create_task(trip())
    await asyncio.wait_for(task, timeout=5.0)
    await trip_task
