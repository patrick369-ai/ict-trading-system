"""Unit tests for ``ny_flatten`` v0 handler (spec §3.5.3, v4 form).

v4 form means: NO Redis pubsub fallback. Tests assert:

- ``position_manager`` wired → handler calls ``flatten_all_open_positions``.
- ``position_manager`` missing + ``engine_event_callback`` wired → handler
  emits ``{"event": "ny_flatten_requested", ...}`` callback (in-process,
  not Redis pubsub).
- Idempotent skip via ``audit_log`` storage marker (NOT Redis cache key).
- Both fallback paths absent → ``status="no_op"`` (do not crash mid-cron).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.jobs import ny_flatten
from ict_trader.scheduler.types import JobContext


class _RecordingPositionManager:
    def __init__(self, *, count: int = 3) -> None:
        self.count = count
        self.calls: list[str] = []

    async def flatten_all_open_positions(self, *, reason: str) -> int:
        self.calls.append(reason)
        return self.count


class _RecordingCallback:
    def __init__(self) -> None:
        self.payloads: list[dict[str, Any]] = []

    async def __call__(self, event: Any) -> None:
        self.payloads.append(dict(event))


def _ctx(
    deps: SchedulerDeps,
    *,
    invoked_at: datetime = datetime(2026, 5, 6, 19, 55, 1, tzinfo=UTC),
) -> JobContext:
    return JobContext(
        job_name="ny_flatten",
        job_id="ny_flatten",
        scheduled_run_time=invoked_at,
        invoked_at=invoked_at,
        correlation_id=uuid4(),
        misfire_grace_time_seconds=60.0,
        deps=deps,
    )


@pytest.mark.asyncio
async def test_handler_uses_position_manager_when_wired(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    pm = _RecordingPositionManager(count=2)
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
        position_manager=pm,
    )
    handler = ny_flatten.Handler()
    result = await handler.run(_ctx(deps))

    assert result.status == "ok"
    assert pm.calls == ["ny_eod_flatten"]
    assert result.metrics["fallback_path"] == 0
    assert result.metrics["positions_flattened"] == 2


@pytest.mark.asyncio
async def test_handler_falls_back_to_callback_when_position_manager_missing(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    callback = _RecordingCallback()
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
        engine_event_callback=callback,
    )
    handler = ny_flatten.Handler()
    result = await handler.run(_ctx(deps))

    assert result.status == "ok"
    assert result.metrics["fallback_path"] == 1
    assert result.metrics["callback_present"] == 1
    assert result.summary is not None and "awaiting trade_manager" in result.summary
    assert callback.payloads, "engine_event_callback should be invoked"
    payload = callback.payloads[0]
    assert payload["event"] == "ny_flatten_requested"
    assert payload["reason"] == "ny_eod_flatten"


@pytest.mark.asyncio
async def test_handler_idempotent_skip_after_run(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    callback = _RecordingCallback()
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
        engine_event_callback=callback,
    )
    handler = ny_flatten.Handler()
    invoked = datetime(2026, 5, 6, 19, 55, 1, tzinfo=UTC)
    first = await handler.run(_ctx(deps, invoked_at=invoked))
    assert first.status == "ok"

    # Same trading day, scheduler restart causes a misfire recovery
    invoked_again = datetime(2026, 5, 6, 19, 56, 0, tzinfo=UTC)
    second = await handler.run(_ctx(deps, invoked_at=invoked_again))

    assert second.status == "skipped"
    assert second.summary == "already flattened today"
    assert second.metrics["idempotent_skip"] == 1
    # Callback only fired once (during the first run)
    assert len(callback.payloads) == 1


@pytest.mark.asyncio
async def test_handler_no_op_when_no_fallback_available(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
    )
    handler = ny_flatten.Handler()
    result = await handler.run(_ctx(deps))

    assert result.status == "no_op"
    assert result.metrics["fallback_path"] == 1
    assert result.metrics["callback_present"] == 0
