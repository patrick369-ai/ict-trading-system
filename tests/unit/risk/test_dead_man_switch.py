"""Unit tests for ``DeadManSwitch`` + ``DeadManHeartbeatLoop`` (INN-174 R2).

DoD coverage:
    * 2-minute idle timeout → ``flatten_all`` (issue DoD #1)
    * heartbeat fail (PG disconnect path) → ``flatten_all`` (issue DoD #2)

Plus state-machine, validation, idempotency, and daemon-integration cases.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from ict_trader.risk_engine.dead_man_switch import (
    DEAD_MAN_VERSION,
    DeadManCheckResult,
    DeadManFiredError,
    DeadManHeartbeatLoop,
    DeadManState,
    DeadManSwitch,
    DeadManSwitchConfig,
    DeadManTriggerReason,
    dead_man_lifespan,
)

_STARTED_AT = datetime(2026, 5, 7, 12, 0, 0, tzinfo=UTC)


def _config(
    *,
    idle_timeout: float = 120.0,
    bootstrap_grace: float = 120.0,
    heartbeat_interval: float = 15.0,
    eval_interval: float = 5.0,
) -> DeadManSwitchConfig:
    return DeadManSwitchConfig(
        idle_timeout_seconds=idle_timeout,
        bootstrap_grace_seconds=bootstrap_grace,
        heartbeat_interval_seconds=heartbeat_interval,
        evaluation_interval_seconds=eval_interval,
    )


class _RecordingBroker:
    """Minimal broker double that records ``flatten_all`` calls."""

    def __init__(self, *, return_value: int = 3, raise_exc: BaseException | None = None) -> None:
        self.calls: list[str | None] = []
        self._return_value = return_value
        self._raise = raise_exc

    async def flatten_all(self, symbol: str | None = None) -> int:
        self.calls.append(symbol)
        if self._raise is not None:
            raise self._raise
        return self._return_value


# ---------------------------------------------------------------------------
# Config validation
# ---------------------------------------------------------------------------


def test_config_idle_timeout_must_be_positive() -> None:
    with pytest.raises(ValueError, match="idle_timeout_seconds"):
        DeadManSwitchConfig(idle_timeout_seconds=0)


def test_config_bootstrap_grace_must_be_non_negative() -> None:
    with pytest.raises(ValueError, match="bootstrap_grace_seconds"):
        DeadManSwitchConfig(bootstrap_grace_seconds=-1.0)


def test_config_heartbeat_interval_must_be_smaller_than_idle_timeout() -> None:
    with pytest.raises(ValueError, match="heartbeat_interval_seconds must be <"):
        DeadManSwitchConfig(idle_timeout_seconds=10.0, heartbeat_interval_seconds=10.0)


# ---------------------------------------------------------------------------
# Heartbeat / state-machine basics
# ---------------------------------------------------------------------------


def test_initial_state_ok_no_heartbeat() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    assert sw.state == DeadManState.OK
    assert sw.last_heartbeat_at is None
    assert sw.last_heartbeat_healthy is True
    assert sw.version == DEAD_MAN_VERSION


def test_record_heartbeat_advances_timestamp() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5))
    assert sw.last_heartbeat_at == _STARTED_AT + timedelta(seconds=5)
    assert sw.last_heartbeat_healthy is True


def test_record_heartbeat_must_be_aware() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    with pytest.raises(ValueError, match="timezone-aware"):
        sw.record_heartbeat(now=datetime(2026, 5, 7, 12, 0, 5))  # naive


def test_record_heartbeat_must_not_go_backwards() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=10))
    with pytest.raises(ValueError, match="monotonically non-decreasing"):
        sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5))


def test_record_heartbeat_unhealthy_requires_failure_reason() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    with pytest.raises(ValueError, match="requires failure_reason"):
        sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5), healthy=False)


def test_record_heartbeat_healthy_must_not_carry_failure_reason() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    with pytest.raises(ValueError, match="cannot include failure_reason"):
        sw.record_heartbeat(
            now=_STARTED_AT + timedelta(seconds=5),
            healthy=True,
            failure_reason="x",
        )


def test_mark_heartbeat_failure_records_unhealthy() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    sw.mark_heartbeat_failure(
        now=_STARTED_AT + timedelta(seconds=5),
        reason="pg_dead",
    )
    assert sw.last_heartbeat_healthy is False
    assert sw.last_failure_reason == "pg_dead"


def test_mark_heartbeat_failure_rejects_blank_reason() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    with pytest.raises(ValueError, match="reason must be non-empty"):
        sw.mark_heartbeat_failure(now=_STARTED_AT + timedelta(seconds=5), reason="  ")


# ---------------------------------------------------------------------------
# evaluate() — idle / heartbeat-fail / never-received
# ---------------------------------------------------------------------------


def test_evaluate_no_fire_when_inside_idle_window() -> None:
    sw = DeadManSwitch(_config(idle_timeout=120), started_at=_STARTED_AT)
    sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5))
    result = sw.evaluate(_STARTED_AT + timedelta(seconds=60))
    assert isinstance(result, DeadManCheckResult)
    assert not result.fired
    assert result.idle_seconds == 55.0


def test_evaluate_fires_idle_timeout_at_2_minutes() -> None:
    """DoD #1: 2-minute idle → flatten_all path."""
    sw = DeadManSwitch(_config(idle_timeout=120), started_at=_STARTED_AT)
    sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5))
    # Idle for >= 120 seconds.
    result = sw.evaluate(_STARTED_AT + timedelta(seconds=125))
    assert result.fired
    assert result.primary_reason == DeadManTriggerReason.IDLE_TIMEOUT
    assert result.idle_seconds == 120.0


def test_evaluate_fires_heartbeat_fail_explicit() -> None:
    """DoD #2: explicit heartbeat fail (PG disconnect) → flatten_all path."""
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    sw.mark_heartbeat_failure(
        now=_STARTED_AT + timedelta(seconds=10),
        reason="pg_connection_dead",
    )
    result = sw.evaluate(_STARTED_AT + timedelta(seconds=11))
    assert result.fired
    assert result.primary_reason == DeadManTriggerReason.HEARTBEAT_FAIL
    assert result.last_failure_reason == "pg_connection_dead"


def test_evaluate_heartbeat_fail_priority_over_idle() -> None:
    sw = DeadManSwitch(_config(idle_timeout=120), started_at=_STARTED_AT)
    sw.mark_heartbeat_failure(now=_STARTED_AT + timedelta(seconds=5), reason="pg")
    # Both idle (>120s) and heartbeat-fail apply at this point.
    result = sw.evaluate(_STARTED_AT + timedelta(seconds=130))
    # heartbeat_fail takes priority.
    assert result.primary_reason == DeadManTriggerReason.HEARTBEAT_FAIL
    assert DeadManTriggerReason.IDLE_TIMEOUT in result.fired_reasons


def test_evaluate_never_received_after_bootstrap_grace() -> None:
    sw = DeadManSwitch(_config(bootstrap_grace=60), started_at=_STARTED_AT)
    # No heartbeat recorded; 90s after start → bootstrap grace exceeded.
    result = sw.evaluate(_STARTED_AT + timedelta(seconds=90))
    assert result.fired
    assert result.primary_reason == DeadManTriggerReason.NEVER_RECEIVED


def test_evaluate_within_bootstrap_grace_does_not_fire() -> None:
    sw = DeadManSwitch(_config(bootstrap_grace=120), started_at=_STARTED_AT)
    result = sw.evaluate(_STARTED_AT + timedelta(seconds=30))
    assert not result.fired
    assert result.idle_seconds is None


def test_evaluate_is_pure_no_state_mutation() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5))
    sw.evaluate(_STARTED_AT + timedelta(seconds=200))  # would-be fire
    assert sw.state == DeadManState.OK


# ---------------------------------------------------------------------------
# trigger_flatten_all() — only side-effecting transition
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_trigger_flatten_all_idle_calls_broker_and_fires() -> None:
    """DoD #1: idle 2min → broker.flatten_all is awaited and switch FIRED."""
    sw = DeadManSwitch(_config(idle_timeout=120), started_at=_STARTED_AT)
    sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5))
    broker = _RecordingBroker(return_value=4)
    outcome = await sw.trigger_flatten_all(
        broker=broker,
        reason=DeadManTriggerReason.IDLE_TIMEOUT,
        now=_STARTED_AT + timedelta(seconds=130),
    )
    assert outcome.flattened_count == 4
    assert outcome.reason == DeadManTriggerReason.IDLE_TIMEOUT
    assert sw.state == DeadManState.FIRED
    assert broker.calls == [None]
    assert sw.fired_reason == DeadManTriggerReason.IDLE_TIMEOUT


@pytest.mark.asyncio
async def test_trigger_flatten_all_heartbeat_fail_calls_broker() -> None:
    """DoD #2: heartbeat fail (PG disconnect) → broker.flatten_all awaited."""
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    sw.mark_heartbeat_failure(
        now=_STARTED_AT + timedelta(seconds=5),
        reason="pg_connection_dead",
    )
    broker = _RecordingBroker(return_value=2)
    outcome = await sw.trigger_flatten_all(
        broker=broker,
        reason=DeadManTriggerReason.HEARTBEAT_FAIL,
        now=_STARTED_AT + timedelta(seconds=6),
    )
    assert outcome.flattened_count == 2
    assert outcome.reason == DeadManTriggerReason.HEARTBEAT_FAIL
    assert sw.state == DeadManState.FIRED
    assert broker.calls == [None]


@pytest.mark.asyncio
async def test_trigger_flatten_all_is_one_shot() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5))
    broker = _RecordingBroker()
    await sw.trigger_flatten_all(
        broker=broker,
        reason=DeadManTriggerReason.IDLE_TIMEOUT,
        now=_STARTED_AT + timedelta(seconds=200),
    )
    with pytest.raises(DeadManFiredError):
        await sw.trigger_flatten_all(
            broker=broker,
            reason=DeadManTriggerReason.IDLE_TIMEOUT,
            now=_STARTED_AT + timedelta(seconds=210),
        )
    # Broker only called once — no double-flatten.
    assert len(broker.calls) == 1


@pytest.mark.asyncio
async def test_record_heartbeat_refused_after_fire() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5))
    await sw.trigger_flatten_all(
        broker=_RecordingBroker(),
        reason=DeadManTriggerReason.IDLE_TIMEOUT,
        now=_STARTED_AT + timedelta(seconds=200),
    )
    with pytest.raises(DeadManFiredError):
        sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=210))


@pytest.mark.asyncio
async def test_evaluate_after_fire_carries_state_fired() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5))
    await sw.trigger_flatten_all(
        broker=_RecordingBroker(),
        reason=DeadManTriggerReason.IDLE_TIMEOUT,
        now=_STARTED_AT + timedelta(seconds=200),
    )
    result = sw.evaluate(_STARTED_AT + timedelta(seconds=210))
    assert result.state == DeadManState.FIRED
    assert result.primary_reason == DeadManTriggerReason.IDLE_TIMEOUT


@pytest.mark.asyncio
async def test_trigger_flatten_all_propagates_negative_count() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5))
    with pytest.raises(ValueError, match="negative count"):
        await sw.trigger_flatten_all(
            broker=_RecordingBroker(return_value=-1),
            reason=DeadManTriggerReason.IDLE_TIMEOUT,
            now=_STARTED_AT + timedelta(seconds=200),
        )
    # State remains OK because the broker contract was violated.
    assert sw.state == DeadManState.OK


# ---------------------------------------------------------------------------
# reset()
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reset_clears_fired_state_and_records_audit() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5))
    await sw.trigger_flatten_all(
        broker=_RecordingBroker(),
        reason=DeadManTriggerReason.IDLE_TIMEOUT,
        now=_STARTED_AT + timedelta(seconds=200),
    )
    sw.reset(now=_STARTED_AT + timedelta(seconds=300), operator="patrick")
    assert sw.state == DeadManState.OK
    assert sw.last_heartbeat_at is None
    assert sw.last_heartbeat_healthy is True
    assert sw.fired_reason is None
    history = sw.reset_history
    assert len(history) == 1
    assert history[0][1] == "patrick"


def test_reset_rejects_blank_operator() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    with pytest.raises(ValueError, match="operator must be non-empty"):
        sw.reset(now=_STARTED_AT, operator="   ")


# ---------------------------------------------------------------------------
# DeadManHeartbeatLoop — daemon integration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_loop_tick_once_records_heartbeat() -> None:
    """The loop's tick records a heartbeat and runs evaluate."""
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    broker = _RecordingBroker()
    shutdown = asyncio.Event()
    clock_value = [_STARTED_AT + timedelta(seconds=10)]
    loop = DeadManHeartbeatLoop(
        switch=sw,
        broker=broker,
        shutdown_event=shutdown,
        clock=lambda: clock_value[0],
    )
    result = await loop.tick_once()
    assert not result.fired
    assert sw.last_heartbeat_at == clock_value[0]
    assert loop.heartbeats_sent == 1
    assert loop.evaluations_run == 1


@pytest.mark.asyncio
async def test_loop_tick_once_with_unhealthy_probe_marks_failure() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    broker = _RecordingBroker()
    shutdown = asyncio.Event()
    clock_value = [_STARTED_AT + timedelta(seconds=10)]

    async def probe() -> tuple[bool, str | None]:
        return False, "pg_dead"

    loop = DeadManHeartbeatLoop(
        switch=sw,
        broker=broker,
        shutdown_event=shutdown,
        clock=lambda: clock_value[0],
        health_probe=probe,
    )
    result = await loop.tick_once()
    assert result.fired
    assert result.primary_reason == DeadManTriggerReason.HEARTBEAT_FAIL
    assert sw.state == DeadManState.FIRED
    assert broker.calls == [None]
    assert shutdown.is_set()


@pytest.mark.asyncio
async def test_loop_tick_once_idle_timeout_fires_flatten_all() -> None:
    """End-to-end: idle 2min triggers loop's flatten_all and shutdown."""
    sw = DeadManSwitch(_config(idle_timeout=120), started_at=_STARTED_AT)
    sw.record_heartbeat(now=_STARTED_AT + timedelta(seconds=5))
    broker = _RecordingBroker(return_value=3)
    shutdown = asyncio.Event()
    # Drive the eval at t+200 (idle 195s past last heartbeat) directly so
    # the test does not depend on the heartbeat refresh inside the loop.
    loop = DeadManHeartbeatLoop(
        switch=sw,
        broker=broker,
        shutdown_event=shutdown,
        clock=lambda: _STARTED_AT + timedelta(seconds=200),
    )
    fire_result = await loop._evaluate_and_maybe_fire()
    assert fire_result.state == DeadManState.FIRED
    assert sw.state == DeadManState.FIRED
    assert broker.calls == [None]
    assert shutdown.is_set()


@pytest.mark.asyncio
async def test_loop_lifespan_starts_and_stops_cleanly() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    broker = _RecordingBroker()
    shutdown = asyncio.Event()
    async with dead_man_lifespan(
        switch=sw,
        broker=broker,
        shutdown_event=shutdown,
    ) as loop:
        assert loop.is_running
        # Give the task a chance to send at least one heartbeat.
        for _ in range(10):
            if loop.heartbeats_sent >= 1:
                break
            await asyncio.sleep(0.01)
    assert not loop.is_running


@pytest.mark.asyncio
async def test_loop_with_on_fire_callback_invoked() -> None:
    sw = DeadManSwitch(_config(), started_at=_STARTED_AT)
    broker = _RecordingBroker()
    shutdown = asyncio.Event()
    captured: list[str] = []

    async def on_fire(outcome) -> None:
        captured.append(outcome.reason.value)

    async def probe() -> tuple[bool, str | None]:
        return False, "pg_disconnect"

    clock_value = [_STARTED_AT + timedelta(seconds=10)]
    loop = DeadManHeartbeatLoop(
        switch=sw,
        broker=broker,
        shutdown_event=shutdown,
        clock=lambda: clock_value[0],
        on_fire=on_fire,
        health_probe=probe,
    )
    await loop.tick_once()
    assert captured == ["heartbeat_fail"]
