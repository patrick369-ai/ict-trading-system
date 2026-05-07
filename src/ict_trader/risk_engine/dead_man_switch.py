"""Risk Manager v1 R2 — DeadManSwitch (issue INN-174).

The dead-man switch is the **only** hard gate in the v1 risk stack: every
other governor (sizing / cooldown / multi-setup budget) shrinks size but
never rejects. When the switch fires it:

1. Calls the broker adapter's ``flatten_all()`` to close every open /
   partial position in scope.
2. Transitions to ``FIRED`` (terminal — no auto-recovery; ops must call
   ``reset`` after restart / inspection).
3. Surfaces a deterministic ``DeadManCheckResult`` for audit + caller-side
   shutdown wiring.

Trigger conditions (v1 R2 scope, INN-174):

* ``idle_timeout``   — ``now - last_heartbeat_at >= idle_timeout_seconds``
  (default 120s = the "2 min idle" line in the issue).
* ``heartbeat_fail`` — the most recent heartbeat carried ``healthy=False``
  or ``mark_heartbeat_failure(reason=...)`` was called explicitly. The PG
  layer's reconnect-failure path drives this branch in the daemon.
* ``never_received`` — ``now - started_at >= bootstrap_grace_seconds`` and
  no heartbeat has been recorded yet. This guards the "daemon never
  managed to tick the heartbeat once" failure mode separately from
  ``idle_timeout`` so audit logs can disambiguate.

Determinism: ``evaluate`` is pure given the captured state and ``now``;
the caller advances ``now`` (no internal ``datetime.now()`` call). The
state machine is OK → FIRED → (manual ``reset``) → OK; no auto-recover
within a session per the v0 dead-man spec lock.

Daemon integration: ``DeadManHeartbeatLoop`` is the asyncio task that
records heartbeats from the daemon's main loop and runs the evaluation
on a fixed cadence. ``dead_man_lifespan`` wires it into the
``paper-run`` daemon's ``AsyncExitStack`` so reverse shutdown happens
automatically.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Protocol

logger = logging.getLogger("ict_trader.risk_engine.dead_man_switch")

DEAD_MAN_VERSION = "v0.1"


class DeadManTriggerReason(StrEnum):
    """Why the dead-man fired. Ordered by severity for tie-breaking."""

    NEVER_RECEIVED = "never_received"
    HEARTBEAT_FAIL = "heartbeat_fail"
    IDLE_TIMEOUT = "idle_timeout"


class DeadManState(StrEnum):
    OK = "ok"
    FIRED = "fired"


# Priority order matches the spec §6.2.1 deterministic tie-break:
# heartbeat_fail (data-integrity / explicit fail) > idle_timeout
# (daemon stalled) > never_received (bootstrap). When several reasons fire
# in the same tick we report the highest-priority one as ``primary_reason``
# while still listing every match in ``fired_reasons``.
_REASON_PRIORITY: dict[DeadManTriggerReason, int] = {
    DeadManTriggerReason.HEARTBEAT_FAIL: 0,
    DeadManTriggerReason.IDLE_TIMEOUT: 1,
    DeadManTriggerReason.NEVER_RECEIVED: 2,
}


@dataclass(frozen=True, slots=True)
class DeadManSwitchConfig:
    """Tunable thresholds for the dead-man switch.

    Defaults mirror ``docs/m2/risk_layer_contract.md`` §11.2 dead-man
    block: 2-minute idle timeout (the "2min idle" hard line in the
    INN-174 issue) and 2-minute bootstrap grace so a slow startup
    doesn't fire the switch before the first heartbeat lands.
    """

    idle_timeout_seconds: float = 120.0
    bootstrap_grace_seconds: float = 120.0
    heartbeat_interval_seconds: float = 15.0
    evaluation_interval_seconds: float = 5.0

    def __post_init__(self) -> None:
        if self.idle_timeout_seconds <= 0:
            raise ValueError(
                "DeadManSwitchConfig.idle_timeout_seconds must be > 0; got "
                f"{self.idle_timeout_seconds}"
            )
        if self.bootstrap_grace_seconds < 0:
            raise ValueError(
                "DeadManSwitchConfig.bootstrap_grace_seconds must be >= 0; got "
                f"{self.bootstrap_grace_seconds}"
            )
        if self.heartbeat_interval_seconds <= 0:
            raise ValueError(
                "DeadManSwitchConfig.heartbeat_interval_seconds must be > 0; got "
                f"{self.heartbeat_interval_seconds}"
            )
        if self.evaluation_interval_seconds <= 0:
            raise ValueError(
                "DeadManSwitchConfig.evaluation_interval_seconds must be > 0; got "
                f"{self.evaluation_interval_seconds}"
            )
        if self.heartbeat_interval_seconds >= self.idle_timeout_seconds:
            raise ValueError(
                "heartbeat_interval_seconds must be < idle_timeout_seconds; "
                f"got {self.heartbeat_interval_seconds}s vs "
                f"{self.idle_timeout_seconds}s"
            )


@dataclass(frozen=True, slots=True)
class DeadManCheckResult:
    """Outcome of one ``DeadManSwitch.evaluate`` call. Pure value object."""

    state: DeadManState
    fired_reasons: tuple[DeadManTriggerReason, ...]
    primary_reason: DeadManTriggerReason | None
    last_heartbeat_at: datetime | None
    last_heartbeat_healthy: bool
    last_failure_reason: str | None
    idle_seconds: float | None
    evaluated_at: datetime

    @property
    def fired(self) -> bool:
        return self.primary_reason is not None


@dataclass(frozen=True, slots=True)
class DeadManTriggerOutcome:
    """Result of a successful ``DeadManSwitch.trigger_flatten_all`` call."""

    reason: DeadManTriggerReason
    flattened_count: int
    triggered_at: datetime
    state: DeadManState


class _BrokerFlattenerProtocol(Protocol):
    """Minimal slice of ``BrokerAdapter`` required by the dead-man switch."""

    async def flatten_all(self, symbol: str | None = None) -> int: ...


class DeadManSwitch:
    """Client-side dead-man switch v0.

    The class is a small in-memory state machine. Heartbeats are recorded
    from the daemon's main loop (``record_heartbeat``); the PG / storage
    layer signals reconnect-failures via ``mark_heartbeat_failure``. The
    ``evaluate`` call is pure and produces a frozen ``DeadManCheckResult``;
    ``trigger_flatten_all`` is the only side-effecting method and it
    awaits the broker's ``flatten_all`` then transitions to ``FIRED``.

    Once ``FIRED`` the switch refuses to accept fresh heartbeats — the
    state is terminal until ops call ``reset(operator=...)``. This matches
    the v0 dead-man spec lock: no auto-recovery within a session.
    """

    def __init__(
        self,
        config: DeadManSwitchConfig,
        *,
        started_at: datetime,
    ) -> None:
        if started_at.tzinfo is None or started_at.utcoffset() is None:
            raise ValueError(
                "DeadManSwitch.started_at must be timezone-aware (UTC preferred)"
            )
        self._config = config
        self._started_at = started_at
        self._state = DeadManState.OK
        self._last_heartbeat_at: datetime | None = None
        self._last_heartbeat_healthy: bool = True
        self._last_failure_reason: str | None = None
        self._fired_at: datetime | None = None
        self._fired_reason: DeadManTriggerReason | None = None
        self._reset_history: list[tuple[datetime, str]] = []

    @property
    def config(self) -> DeadManSwitchConfig:
        return self._config

    @property
    def state(self) -> DeadManState:
        return self._state

    @property
    def started_at(self) -> datetime:
        return self._started_at

    @property
    def last_heartbeat_at(self) -> datetime | None:
        return self._last_heartbeat_at

    @property
    def last_heartbeat_healthy(self) -> bool:
        return self._last_heartbeat_healthy

    @property
    def last_failure_reason(self) -> str | None:
        return self._last_failure_reason

    @property
    def fired_at(self) -> datetime | None:
        return self._fired_at

    @property
    def fired_reason(self) -> DeadManTriggerReason | None:
        return self._fired_reason

    @property
    def reset_history(self) -> tuple[tuple[datetime, str], ...]:
        return tuple(self._reset_history)

    @property
    def version(self) -> str:
        return DEAD_MAN_VERSION

    def record_heartbeat(
        self,
        *,
        now: datetime,
        healthy: bool = True,
        failure_reason: str | None = None,
    ) -> None:
        """Record a heartbeat from the daemon main loop.

        ``healthy=False`` arms the ``heartbeat_fail`` trigger (the daemon
        proved it is alive enough to call us, but a downstream check —
        e.g. ``await pg.fetchval("SELECT 1")`` — failed). When ``healthy``
        is False, ``failure_reason`` is required; otherwise it must be
        ``None``.
        """
        self._require_aware_now(now)
        if self._state == DeadManState.FIRED:
            raise DeadManFiredError(
                "DeadManSwitch is FIRED; record_heartbeat refused. Call "
                "reset(operator=...) after operator audit before resuming."
            )
        if not healthy and failure_reason is None:
            raise ValueError(
                "record_heartbeat(healthy=False) requires failure_reason"
            )
        if healthy and failure_reason is not None:
            raise ValueError(
                "record_heartbeat(healthy=True) cannot include failure_reason"
            )
        if (
            self._last_heartbeat_at is not None
            and now < self._last_heartbeat_at
        ):
            raise ValueError(
                "record_heartbeat now must be monotonically non-decreasing; "
                f"got {now.isoformat()} after {self._last_heartbeat_at.isoformat()}"
            )

        self._last_heartbeat_at = now
        self._last_heartbeat_healthy = healthy
        self._last_failure_reason = failure_reason

    def mark_heartbeat_failure(
        self,
        *,
        now: datetime,
        reason: str,
    ) -> None:
        """Record an explicit heartbeat failure (e.g. PG reconnect failed).

        Equivalent to ``record_heartbeat(now=now, healthy=False,
        failure_reason=reason)`` but expresses the intent clearly at the
        call site. Refuses with ``DeadManFiredError`` once the switch is
        already in the terminal ``FIRED`` state.
        """
        if not reason or not reason.strip():
            raise ValueError("mark_heartbeat_failure reason must be non-empty")
        self.record_heartbeat(now=now, healthy=False, failure_reason=reason)

    def evaluate(self, now: datetime) -> DeadManCheckResult:
        """Evaluate the trigger conditions; returns a frozen result.

        ``evaluate`` is pure: it does not mutate state. It is safe to call
        repeatedly for the same ``now``. ``trigger_flatten_all`` is the
        method that actually transitions to ``FIRED``.
        """
        self._require_aware_now(now)
        fired: list[DeadManTriggerReason] = []

        idle_seconds: float | None
        if self._last_heartbeat_at is None:
            idle_seconds = None
            elapsed_since_start = (now - self._started_at).total_seconds()
            if elapsed_since_start >= self._config.bootstrap_grace_seconds:
                fired.append(DeadManTriggerReason.NEVER_RECEIVED)
        else:
            idle_seconds = (now - self._last_heartbeat_at).total_seconds()
            if idle_seconds >= self._config.idle_timeout_seconds:
                fired.append(DeadManTriggerReason.IDLE_TIMEOUT)

        if not self._last_heartbeat_healthy:
            fired.append(DeadManTriggerReason.HEARTBEAT_FAIL)

        # Deterministic priority order — heartbeat_fail before idle.
        ordered = sorted(fired, key=lambda r: _REASON_PRIORITY[r])
        primary = ordered[0] if ordered else None
        # If switch already FIRED, surface the historic primary reason as
        # primary so ``state == FIRED`` stays consistent across evaluations.
        if self._state == DeadManState.FIRED:
            primary = self._fired_reason
            if primary is not None and primary not in ordered:
                ordered = [primary, *ordered]

        return DeadManCheckResult(
            state=self._state,
            fired_reasons=tuple(ordered),
            primary_reason=primary,
            last_heartbeat_at=self._last_heartbeat_at,
            last_heartbeat_healthy=self._last_heartbeat_healthy,
            last_failure_reason=self._last_failure_reason,
            idle_seconds=idle_seconds,
            evaluated_at=now,
        )

    async def trigger_flatten_all(
        self,
        *,
        broker: _BrokerFlattenerProtocol,
        reason: DeadManTriggerReason,
        now: datetime,
    ) -> DeadManTriggerOutcome:
        """Fire the switch — call ``broker.flatten_all`` then transition to FIRED.

        ``flatten_all`` is awaited with ``symbol=None`` (cross-symbol force
        close). The outcome is recorded immutably; subsequent
        ``record_heartbeat`` / ``mark_heartbeat_failure`` calls raise
        ``DeadManFiredError`` until the operator calls ``reset``.
        """
        self._require_aware_now(now)
        if self._state == DeadManState.FIRED:
            raise DeadManFiredError(
                "DeadManSwitch already FIRED; trigger_flatten_all is a "
                "one-shot operation. Call reset(operator=...) first."
            )
        flattened = await broker.flatten_all(symbol=None)
        if flattened < 0:
            raise ValueError(
                f"broker.flatten_all returned negative count {flattened}; "
                "broker contract violation"
            )
        self._state = DeadManState.FIRED
        self._fired_reason = reason
        self._fired_at = now
        logger.critical(
            "dead_man_fired reason=%s flattened=%d triggered_at=%s",
            reason.value,
            flattened,
            now.isoformat(),
        )
        return DeadManTriggerOutcome(
            reason=reason,
            flattened_count=flattened,
            triggered_at=now,
            state=self._state,
        )

    def reset(self, *, now: datetime, operator: str) -> None:
        """Operator manual clear of the FIRED state.

        Restores ``OK`` and forgets the prior heartbeat record so the next
        evaluation cycle starts fresh from ``now``. ``operator`` is
        recorded in ``reset_history`` for audit. Resetting from ``OK`` is a
        no-op (caller intent: re-prime); we record the audit row anyway.
        """
        self._require_aware_now(now)
        if not operator or not operator.strip():
            raise ValueError("reset operator must be non-empty")
        self._state = DeadManState.OK
        self._fired_reason = None
        self._fired_at = None
        self._last_heartbeat_at = None
        self._last_heartbeat_healthy = True
        self._last_failure_reason = None
        self._started_at = now
        self._reset_history.append((now, operator))

    @staticmethod
    def _require_aware_now(now: datetime) -> None:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError(
                "DeadManSwitch timestamps must be timezone-aware (UTC preferred)"
            )


class DeadManFiredError(RuntimeError):
    """Raised when an operation is blocked because the switch is FIRED."""


_ClockFn = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class _LoopState:
    """Mutable bookkeeping owned by ``DeadManHeartbeatLoop`` (private)."""

    heartbeats_sent: int = 0
    evaluations_run: int = 0
    fired: bool = False
    last_check: DeadManCheckResult | None = None
    last_outcome: DeadManTriggerOutcome | None = None


class DeadManHeartbeatLoop:
    """Background asyncio task that drives the dead-man switch.

    Two cadences coexist:

    * ``heartbeat_interval_seconds`` — how often we record a heartbeat
      from the daemon's main loop (the loop is the heartbeat source: if
      it stalls, the heartbeat stops advancing and the switch will fire
      after ``idle_timeout_seconds``).
    * ``evaluation_interval_seconds`` — how often we run
      ``DeadManSwitch.evaluate`` and decide whether to call
      ``trigger_flatten_all``.

    The loop is fail-loud: if ``trigger_flatten_all`` raises, the
    ``shutdown_event`` is still set so the daemon exits and the operator
    handles the broken broker.
    """

    def __init__(
        self,
        *,
        switch: DeadManSwitch,
        broker: _BrokerFlattenerProtocol,
        shutdown_event: asyncio.Event,
        clock: _ClockFn = _utc_now,
        on_fire: Callable[[DeadManTriggerOutcome], Awaitable[None]] | None = None,
        health_probe: Callable[[], Awaitable[tuple[bool, str | None]]] | None = None,
    ) -> None:
        self._switch = switch
        self._broker = broker
        self._shutdown_event = shutdown_event
        self._clock = clock
        self._on_fire = on_fire
        self._health_probe = health_probe
        self._state = _LoopState()
        self._task: asyncio.Task[None] | None = None
        self._stop_signal = asyncio.Event()

    @property
    def heartbeats_sent(self) -> int:
        return self._state.heartbeats_sent

    @property
    def evaluations_run(self) -> int:
        return self._state.evaluations_run

    @property
    def last_check(self) -> DeadManCheckResult | None:
        return self._state.last_check

    @property
    def last_outcome(self) -> DeadManTriggerOutcome | None:
        return self._state.last_outcome

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self._task is not None:
            raise RuntimeError("DeadManHeartbeatLoop already started")
        self._stop_signal = asyncio.Event()
        self._task = asyncio.create_task(self._run(), name="dead_man_heartbeat")
        logger.info(
            "dead_man_heartbeat_loop_started heartbeat_interval=%.1fs eval_interval=%.1fs idle_timeout=%.1fs",
            self._switch.config.heartbeat_interval_seconds,
            self._switch.config.evaluation_interval_seconds,
            self._switch.config.idle_timeout_seconds,
        )

    async def stop(self) -> None:
        if self._task is None:
            return
        self._stop_signal.set()
        try:
            await asyncio.wait_for(self._task, timeout=5.0)
        except TimeoutError:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                logger.exception("dead_man_heartbeat_loop_force_cancel")
        finally:
            self._task = None

    async def tick_once(self) -> DeadManCheckResult:
        """Synchronously drive one heartbeat + one evaluation; for tests.

        Records a heartbeat using ``health_probe`` (or healthy=True if no
        probe is supplied), then runs evaluate, and triggers flatten_all
        when the result fires. Returns the evaluation result so tests can
        assert on it.
        """
        await self._send_heartbeat()
        return await self._evaluate_and_maybe_fire()

    async def _run(self) -> None:
        cfg = self._switch.config
        next_heartbeat_at = self._clock()
        next_eval_at = self._clock() + timedelta(
            seconds=cfg.evaluation_interval_seconds
        )
        try:
            while not self._stop_signal.is_set():
                now = self._clock()
                if now >= next_heartbeat_at:
                    await self._send_heartbeat()
                    next_heartbeat_at = now + timedelta(
                        seconds=cfg.heartbeat_interval_seconds
                    )
                if now >= next_eval_at:
                    result = await self._evaluate_and_maybe_fire()
                    next_eval_at = now + timedelta(
                        seconds=cfg.evaluation_interval_seconds
                    )
                    if result.state == DeadManState.FIRED:
                        # Stop the loop once fired — the daemon shutdown
                        # event has been set already; remaining work is
                        # the AsyncExitStack teardown.
                        return
                # Sleep until the closest of the two deadlines or stop.
                deadline = min(next_heartbeat_at, next_eval_at)
                sleep_for = max(0.0, (deadline - self._clock()).total_seconds())
                try:
                    await asyncio.wait_for(
                        self._stop_signal.wait(),
                        timeout=sleep_for,
                    )
                    return  # stop_signal flipped
                except TimeoutError:
                    continue
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("dead_man_heartbeat_loop_failed")
            self._shutdown_event.set()
            raise

    async def _send_heartbeat(self) -> None:
        if self._switch.state == DeadManState.FIRED:
            return
        now = self._clock()
        healthy = True
        failure_reason: str | None = None
        if self._health_probe is not None:
            try:
                healthy, failure_reason = await self._health_probe()
            except Exception as exc:
                healthy = False
                failure_reason = (
                    f"health_probe raised {type(exc).__name__}: {exc!s}"
                )
        if healthy:
            self._switch.record_heartbeat(now=now, healthy=True)
        else:
            self._switch.mark_heartbeat_failure(
                now=now,
                reason=failure_reason or "health_probe reported unhealthy",
            )
        self._state.heartbeats_sent += 1

    async def _evaluate_and_maybe_fire(self) -> DeadManCheckResult:
        now = self._clock()
        result = self._switch.evaluate(now)
        self._state.last_check = result
        self._state.evaluations_run += 1
        if not result.fired:
            return result
        # FIRE — dispatch the only side effect.
        try:
            outcome = await self._switch.trigger_flatten_all(
                broker=self._broker,
                reason=result.primary_reason or DeadManTriggerReason.IDLE_TIMEOUT,
                now=now,
            )
        except DeadManFiredError:
            # Already fired by an earlier tick; treat as idempotent.
            self._shutdown_event.set()
            self._state.fired = True
            return result
        except Exception:
            logger.exception("dead_man_flatten_all_failed")
            self._shutdown_event.set()
            self._state.fired = True
            raise
        self._state.last_outcome = outcome
        self._state.fired = True
        if self._on_fire is not None:
            try:
                await self._on_fire(outcome)
            except Exception:
                logger.exception("dead_man_on_fire_callback_failed")
        self._shutdown_event.set()
        # Re-evaluate to pick up the FIRED state for the returned snapshot.
        return self._switch.evaluate(now)


@asynccontextmanager
async def dead_man_lifespan(
    *,
    switch: DeadManSwitch,
    broker: _BrokerFlattenerProtocol,
    shutdown_event: asyncio.Event,
    clock: _ClockFn = _utc_now,
    on_fire: Callable[[DeadManTriggerOutcome], Awaitable[None]] | None = None,
    health_probe: Callable[[], Awaitable[tuple[bool, str | None]]] | None = None,
) -> AsyncIterator[DeadManHeartbeatLoop]:
    """Wire ``DeadManHeartbeatLoop`` into an ``AsyncExitStack``.

    Yields the running loop so the caller (paper-run daemon) can register
    additional ``record_heartbeat`` calls from its own main loop. On exit
    the loop is stopped gracefully with a 5-second timeout.
    """
    loop = DeadManHeartbeatLoop(
        switch=switch,
        broker=broker,
        shutdown_event=shutdown_event,
        clock=clock,
        on_fire=on_fire,
        health_probe=health_probe,
    )
    await loop.start()
    try:
        yield loop
    finally:
        await loop.stop()


__all__ = [
    "DEAD_MAN_VERSION",
    "DeadManCheckResult",
    "DeadManFiredError",
    "DeadManHeartbeatLoop",
    "DeadManState",
    "DeadManSwitch",
    "DeadManSwitchConfig",
    "DeadManTriggerOutcome",
    "DeadManTriggerReason",
    "dead_man_lifespan",
]
