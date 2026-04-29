"""SetupStateEngine — stateful bar-by-bar Setup state-machine driver.

Bridges entry_engine (stateless ARMED emit) and the trade execution layer.
Engine maintains the active setups dict across bars, evaluates each bar
for triggers / fills / exits, and emits SetupTransitionEvent.

State transitions (see SetupState in entry_engine.models):
    ARMED → TRIGGERED → FILLED → CLOSED       (happy path)
    ARMED → EXPIRED                          (entry_wait_bars elapsed)
    ARMED → INVALIDATED                       (close past SL before trigger)
    FILLED → FILLED                           (TP1 partial, no state change)
    FILLED → CLOSED                           (SL / TP2 / EOD)

v0 simplifications (留 v1):
    - TRIGGERED → FILLED happens same bar as ARMED → TRIGGERED (instant fill)
    - Same-bar TP+SL → SL takes precedence (conservative fill model)
    - Bias flip handling deferred (BIAS_FLIPPED reason placeholder only)
    - Risk gate (max_concurrent / per_trade_risk / daily_loss) NOT enforced
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from ..data_pipeline.models import Candle
from ..entry_engine.models import Setup, SetupState
from ..pda_engine.models import FVGDirection
from .models import EXIT_REASONS, SetupTransitionEvent, TransitionReason

_NY_TZ = ZoneInfo("America/New_York")
_DEFAULT_EOD_TIME = time(15, 55)  # ADR-009 NY 15:55 ET force-close


@dataclass
class SetupStateEngineConfig:
    """Tunable knobs. Defaults track unicorn.yaml + ote.yaml + ADR-009."""

    entry_wait_bars: int = 15  # SOP yaml entry_wait_bars / max_formation_bars
    eod_close_time_ny: time = _DEFAULT_EOD_TIME  # ADR-009 15:55 ET
    tp1_partial_pct: Decimal = Decimal("0.5")  # SOP yaml partial_close_pct=50


@dataclass
class _ActiveSetup:
    """Internal mutable state per active setup."""

    setup: Setup
    state: SetupState
    bars_since_armed: int = 0
    bars_since_filled: int = 0
    tp1_partial_filled: bool = False
    transitions: list[SetupTransitionEvent] = field(default_factory=list)


class SetupStateEngine:
    """Bar-by-bar Setup state-machine driver. Stateful — outlives one bar."""

    def __init__(self, config: SetupStateEngineConfig | None = None) -> None:
        self._cfg = config or SetupStateEngineConfig()
        self._active: dict[UUID, _ActiveSetup] = {}
        self._closed: dict[UUID, _ActiveSetup] = {}

    # ------------------------------------------------------------------
    # Public surface
    # ------------------------------------------------------------------

    def register(self, setups: list[Setup]) -> None:
        """Add new ARMED setups to tracking. Idempotent on setup.id."""
        for s in setups:
            if s.state != SetupState.ARMED:
                raise ValueError(
                    f"SetupStateEngine.register only accepts ARMED setups; got {s.state}"
                )
            if s.id in self._active or s.id in self._closed:
                continue
            self._active[s.id] = _ActiveSetup(setup=s, state=SetupState.ARMED)

    def step(self, bar: Candle) -> list[SetupTransitionEvent]:
        """Advance every active setup by one bar. Returns transitions emitted
        this bar. Setups that close move from _active to _closed."""
        events: list[SetupTransitionEvent] = []
        to_close: list[UUID] = []

        # EOD check fires before per-setup logic so all setups close together
        if self._is_eod_bar(bar):
            for setup_id, active in list(self._active.items()):
                if active.state == SetupState.FILLED:
                    ev = self._emit(
                        active,
                        bar=bar,
                        from_state=SetupState.FILLED,
                        to_state=SetupState.CLOSED,
                        reason=TransitionReason.EOD_FORCE_CLOSE,
                        price_at_event=bar.close,
                    )
                    events.append(ev)
                    to_close.append(setup_id)
                elif active.state == SetupState.ARMED:
                    # ARMED at EOD → expire (no fill possible after close)
                    ev = self._emit(
                        active,
                        bar=bar,
                        from_state=SetupState.ARMED,
                        to_state=SetupState.EXPIRED,
                        reason=TransitionReason.EOD_FORCE_CLOSE,
                    )
                    events.append(ev)
                    to_close.append(setup_id)
            self._move_to_closed(to_close)
            return events

        for setup_id, active in list(self._active.items()):
            ev_list = self._step_one(active, bar)
            events.extend(ev_list)
            if active.state in (SetupState.CLOSED, SetupState.EXPIRED, SetupState.INVALIDATED):
                to_close.append(setup_id)

        self._move_to_closed(to_close)
        return events

    def get_active(self) -> dict[UUID, SetupState]:
        return {sid: a.state for sid, a in self._active.items()}

    def all_transitions(self) -> list[SetupTransitionEvent]:
        """All emitted transitions across active + closed. Preserves emit order
        per setup; cross-setup order is (closed first, by close ts; then active)."""
        out: list[SetupTransitionEvent] = []
        for active in self._closed.values():
            out.extend(active.transitions)
        for active in self._active.values():
            out.extend(active.transitions)
        return out

    def closed_setups(self) -> list[_ActiveSetup]:
        """Closed setups (CLOSED / EXPIRED / INVALIDATED). Used by Simulator to
        build SimulatedTrade records."""
        return list(self._closed.values())

    # ------------------------------------------------------------------
    # Per-setup step
    # ------------------------------------------------------------------

    def _step_one(self, active: _ActiveSetup, bar: Candle) -> list[SetupTransitionEvent]:
        if active.state == SetupState.ARMED:
            return self._step_armed(active, bar)
        if active.state == SetupState.FILLED:
            return self._step_filled(active, bar)
        return []

    def _step_armed(self, active: _ActiveSetup, bar: Candle) -> list[SetupTransitionEvent]:
        events: list[SetupTransitionEvent] = []
        s = active.setup

        # NOTE (Sprint 3.4 上下游问题 #1): "close past SL pre-fill" was
        # initially used as INVALIDATED trigger but bled false positives —
        # any bar whose close is on the wrong side of SL would invalidate
        # even when price was simply far away from the entry zone (never
        # touched). ICT operational semantics: ARMED setups are passive
        # limit-orders waiting for price to return; only tap (fill) or
        # entry_wait_bars timeout (EXPIRED) closes them. SL / TP only
        # apply post-fill. Bias-flip INVALIDATED 留 v1 with proper context.

        # TRIGGERED check: bar range overlaps entry_price
        if self._bar_taps_entry(s, bar):
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.ARMED,
                    to_state=SetupState.TRIGGERED,
                    reason=TransitionReason.TAP_TRIGGERED,
                    price_at_event=s.entry_price,
                )
            )
            # v0 instant fill same bar
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.TRIGGERED,
                    to_state=SetupState.FILLED,
                    reason=TransitionReason.INSTANT_FILL,
                    price_at_event=s.entry_price,
                )
            )
            active.bars_since_filled = 0
            return events

        # 3. EXPIRED check: bars_since_armed >= entry_wait_bars
        active.bars_since_armed += 1
        if active.bars_since_armed >= self._cfg.entry_wait_bars:
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.ARMED,
                    to_state=SetupState.EXPIRED,
                    reason=TransitionReason.EXPIRED_NO_TRIGGER,
                )
            )
            return events

        return events

    def _step_filled(self, active: _ActiveSetup, bar: Candle) -> list[SetupTransitionEvent]:
        events: list[SetupTransitionEvent] = []
        s = active.setup

        # 1. SL hit (priority over TP same bar)
        if self._bar_hits_sl(s, bar):
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.FILLED,
                    to_state=SetupState.CLOSED,
                    reason=TransitionReason.SL_HIT,
                    price_at_event=s.sl_price,
                )
            )
            return events

        # 2. TP1 partial (if not already partial-filled and tp1 set)
        if (
            not active.tp1_partial_filled
            and s.tp1_price is not None
            and self._bar_hits_tp(s, bar, s.tp1_price)
        ):
            active.tp1_partial_filled = True
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.FILLED,
                    to_state=SetupState.FILLED,  # same state, partial close
                    reason=TransitionReason.TP1_PARTIAL,
                    price_at_event=s.tp1_price,
                    note=f"partial_close_pct={self._cfg.tp1_partial_pct}",
                )
            )

        # 3. TP2 hit → full close
        if s.tp2_price is not None and self._bar_hits_tp(s, bar, s.tp2_price):
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.FILLED,
                    to_state=SetupState.CLOSED,
                    reason=TransitionReason.TP2_HIT,
                    price_at_event=s.tp2_price,
                )
            )
            return events

        active.bars_since_filled += 1
        return events

    # ------------------------------------------------------------------
    # Predicates
    # ------------------------------------------------------------------

    def _bar_taps_entry(self, setup: Setup, bar: Candle) -> bool:
        return bar.low <= setup.entry_price <= bar.high

    def _close_past_sl(self, setup: Setup, bar: Candle) -> bool:
        if setup.direction == FVGDirection.BULLISH:
            return bar.close < setup.sl_price
        return bar.close > setup.sl_price

    def _bar_hits_sl(self, setup: Setup, bar: Candle) -> bool:
        if setup.direction == FVGDirection.BULLISH:
            return bar.low <= setup.sl_price
        return bar.high >= setup.sl_price

    def _bar_hits_tp(self, setup: Setup, bar: Candle, tp_price: Decimal) -> bool:
        if setup.direction == FVGDirection.BULLISH:
            return bar.high >= tp_price
        return bar.low <= tp_price

    def _is_eod_bar(self, bar: Candle) -> bool:
        ny_dt = bar.ts_utc.astimezone(_NY_TZ)
        return ny_dt.time() >= self._cfg.eod_close_time_ny

    # ------------------------------------------------------------------
    # Emission helpers
    # ------------------------------------------------------------------

    def _emit(
        self,
        active: _ActiveSetup,
        *,
        bar: Candle,
        from_state: SetupState,
        to_state: SetupState,
        reason: TransitionReason,
        price_at_event: Decimal | None = None,
        note: str = "",
    ) -> SetupTransitionEvent:
        ev = SetupTransitionEvent(
            setup_id=active.setup.id,
            ts=bar.ts_utc,
            from_state=from_state,
            to_state=to_state,
            reason=reason,
            price_at_event=price_at_event,
            bar_high=bar.high,
            bar_low=bar.low,
            bar_close=bar.close,
            note=note,
        )
        active.transitions.append(ev)
        # Mutate internal state ONLY when state changes for real
        if to_state != from_state:
            active.state = to_state
        return ev

    def _move_to_closed(self, ids: list[UUID]) -> None:
        for setup_id in ids:
            if setup_id in self._active:
                self._closed[setup_id] = self._active.pop(setup_id)


__all__ = [
    "EXIT_REASONS",  # re-export for convenience
    "SetupStateEngine",
    "SetupStateEngineConfig",
]
