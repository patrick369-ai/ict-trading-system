"""SetupStateMachineV1 — INN-172 v1 stateful Setup state-machine.

Replaces the Sprint 3.4 v0 (``ict_trader.setup_engine.engine``)
instant-fill shortcut with the canonical ICT lifecycle:

    ARMED       — entry-detector emitted; waiting for LTF CISD trigger
    TRIGGERED   — LTF CISD fired in setup direction near entry zone
    FILLED      — price tapped entry on a *subsequent* bar (no instant-fill)
    CLOSED      — SL / TP2 / EOD reached
    EXPIRED     — entry_wait_bars (ARMED) / triggered_wait_bars (TRIGGERED)
                  elapsed, or EOD bar reached pre-fill
    INVALIDATED — narrative bias flipped vs setup direction (ARMED only)

Trigger contract (per ``knowledge/sops/entry/unicorn.yaml`` /
``ote.yaml`` step 7):
    An ARMED setup consumes a ``CISD`` entity (``pda_engine.cisd``)
    when ALL of:
        - ``cisd.symbol == setup.symbol``
        - ``cisd.direction`` matches ``setup.direction``
          (BULLISH/BEARISH; NEUTRAL is impossible per detector contract)
        - ``cisd.timeframe`` is strictly lower than ``setup.timeframe``
          (configurable; default ``True``)
        - ``cisd.trigger_bar_ts ∈ [setup.formation_ts, bar.ts_utc]``
          (CISD must occur after the setup armed and on/before the
          current bar)
        - ``|cisd.sensitive_price - setup.entry_price|`` ≤
          ``cisd_proximity_factor * setup.risk_per_unit``
          (sensitive price must be within the SL-distance-scaled
          proximity window of the entry — sensitive_price BELOW SL or
          BEYOND tp_distance triggers nothing)
    The first CISD passing these checks each step wins; its ``id`` is
    recorded on the active setup for audit. Once TRIGGERED, additional
    CISDs are ignored.

Fill contract (no instant-fill, INN-172 scope lock):
    ``TRIGGERED → FILLED`` requires a *subsequent* bar (post-trigger)
    where ``bar.low ≤ setup.entry_price ≤ bar.high``. The same bar
    that triggered the CISD does NOT fill — by design splitting the v0
    same-bar shortcut into two distinct lifecycle events. The
    ``triggered_wait_bars`` deadline catches setups that triggered but
    never see a tap (price ran away post-CISD).

Bias-flip contract (per ``knowledge/conflicts.md #040`` + INN-172 scope):
    ARMED setups are passive limit orders. They are invalidated only by
    *external signals* (narrative direction reversal), never by price
    breaching the SL pre-fill. v1 wires:
        ``narrative.directional_bias != setup.direction``
        AND ``narrative.directional_bias != Direction.NEUTRAL``
    Bias-flip fires only from ARMED state per scope (TRIGGERED setups
    proceed to fill or expire on their own deadline; FILLED setups are
    Risk Manager territory, out-of-scope here). NEUTRAL narrative is
    "no signal", not a flip.

EOD force-close (preserves v0 ADR-009):
    NY 15:55 ET (configurable) closes everything:
        ARMED      → EXPIRED  [EOD_FORCE_CLOSE]
        TRIGGERED  → EXPIRED  [EOD_FORCE_CLOSE]
        FILLED     → CLOSED   [EOD_FORCE_CLOSE]

Same-bar SL+TP precedence (preserves v0):
    A bar that hits both SL and TP closes at SL — the conservative
    fill model since intra-bar tick order is unknown. TP1 partial may
    still fire on the same bar if both SL and TP1 levels are touched
    BEFORE the SL-priority logic; v1 mirrors v0 by checking SL first
    and short-circuiting before the TP1/TP2 ladder.

Isolation from v0 (per INN-172 "唯一 scope" + "不动 SetupSimulator" /
"不动 entry model unicorn/ote"):
    This module is fully self-contained:
        - Defines ``V1TransitionReason`` (not the v0 ``TransitionReason``)
        - Defines ``V1TransitionEvent`` (not the v0 ``SetupTransitionEvent``)
        - Imports nothing from ``ict_trader.setup_engine``
        - The v0 ``SetupStateEngine`` and ``SetupSimulator`` (W1-06 paper-sim
          adapter) continue to function unchanged
    A future SetupSimulator v1 / Trade Manager wave will swap callers
    onto this module; that migration is out-of-scope here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from ...data_pipeline.models import Candle
from ...market_structure.models import Direction
from ...pda_engine.models import CISD, FVGDirection
from ...planning.models import MarketNarrative
from ..models import Setup, SetupState

_NY_TZ = ZoneInfo("America/New_York")
_DEFAULT_EOD_TIME = time(15, 55)


class V1TransitionReason(StrEnum):
    """v1 lifecycle transition reasons.

    Disjoint enum from the v0 ``setup_engine.models.TransitionReason``
    so the two state machines remain fully isolated. String spellings
    overlap with v0 where semantics overlap (``sl_hit`` / ``tp1_partial``
    / ``tp2_hit`` / ``eod_force_close`` / ``expired_no_trigger`` /
    ``bias_flipped``) so a future log union can render both event
    streams without collision.
    """

    LTF_CISD_TRIGGERED = "ltf_cisd_triggered"
    """ARMED → TRIGGERED via LTF CISD (per Unicorn / OTE SOP step 7)."""

    TAP_FILLED = "tap_filled"
    """TRIGGERED → FILLED via price tap on a subsequent bar (no instant-fill)."""

    SL_HIT = "sl_hit"
    """FILLED → CLOSED at SL price."""

    TP1_PARTIAL = "tp1_partial"
    """FILLED → FILLED for the TP1 partial close (50% by default)."""

    TP2_HIT = "tp2_hit"
    """FILLED → CLOSED at TP2 price."""

    EOD_FORCE_CLOSE = "eod_force_close"
    """ARMED/TRIGGERED → EXPIRED or FILLED → CLOSED at NY 15:55 ET (ADR-009)."""

    EXPIRED_NO_TRIGGER = "expired_no_trigger"
    """ARMED → EXPIRED (entry_wait_bars elapsed) or TRIGGERED → EXPIRED
    (triggered_wait_bars elapsed pre-fill)."""

    BIAS_FLIPPED = "bias_flipped"
    """ARMED → INVALIDATED via narrative direction reversal (per
    ``knowledge/conflicts.md #040`` external-signal rule)."""


V1_EXIT_REASONS: frozenset[V1TransitionReason] = frozenset(
    {
        V1TransitionReason.SL_HIT,
        V1TransitionReason.TP2_HIT,
        V1TransitionReason.EOD_FORCE_CLOSE,
        V1TransitionReason.EXPIRED_NO_TRIGGER,
        V1TransitionReason.BIAS_FLIPPED,
    }
)


class V1TransitionEvent(BaseModel):
    """One v1 state-machine transition event. Audit + replay record."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    setup_id: UUID
    ts: datetime
    from_state: SetupState
    to_state: SetupState
    reason: V1TransitionReason
    price_at_event: Decimal | None = None
    bar_high: Decimal | None = None
    bar_low: Decimal | None = None
    bar_close: Decimal | None = None
    note: str = ""


@dataclass(frozen=True)
class StateMachineV1Config:
    """Tunable knobs for ``SetupStateMachineV1``.

    Defaults track Unicorn / OTE SOP yamls + ADR-009. Frozen so config
    cannot drift after engine construction.
    """

    entry_wait_bars: int = 15
    triggered_wait_bars: int = 10
    eod_close_time_ny: time = _DEFAULT_EOD_TIME
    tp1_partial_pct: Decimal = Decimal("0.5")
    cisd_proximity_factor: Decimal = Decimal("1.0")
    cisd_require_lower_timeframe: bool = True

    def __post_init__(self) -> None:
        if self.entry_wait_bars <= 0:
            raise ValueError("entry_wait_bars must be > 0")
        if self.triggered_wait_bars <= 0:
            raise ValueError("triggered_wait_bars must be > 0")
        if self.tp1_partial_pct <= 0 or self.tp1_partial_pct > 1:
            raise ValueError("tp1_partial_pct must be in (0, 1]")
        if self.cisd_proximity_factor <= 0:
            raise ValueError("cisd_proximity_factor must be > 0")


@dataclass
class _ActiveSetup:
    """Internal mutable state per active setup. Module-private; tests
    consume it via ``closed_setups()`` / ``all_transitions()`` instead."""

    setup: Setup
    state: SetupState
    bars_since_armed: int = 0
    bars_since_triggered: int = 0
    bars_since_filled: int = 0
    tp1_partial_filled: bool = False
    triggering_cisd_id: UUID | None = None
    transitions: list[V1TransitionEvent] = field(default_factory=list)


class SetupStateMachineV1:
    """v1 stateful Setup state-machine driver — bar-by-bar advance.

    Public surface mirrors the v0 ``SetupStateEngine`` (``register`` /
    ``step`` / ``get_active`` / ``all_transitions`` / ``closed_setups``)
    so a future SetupSimulator v1 can swap in via duck typing once the
    paper-sim adapter migration lands. The ``step()`` signature differs
    in accepting the new ``cisds`` and ``narrative`` inputs that drive
    the LTF CISD trigger and bias-flip invalidation contracts.

    Lifecycle invariants (per docstring at module top):
        - At most one trigger per setup (TRIGGERED state is terminal-
          per-direction; ARMED → TRIGGERED only fires once)
        - At most one fill per setup (TRIGGERED → FILLED only fires once)
        - Same bar that triggers does NOT fill (no instant-fill)
        - Same bar that hits both SL and TP closes at SL (conservative)
        - EOD bar closes everything regardless of state
    """

    def __init__(self, config: StateMachineV1Config | None = None) -> None:
        self._cfg = config or StateMachineV1Config()
        self._active: dict[UUID, _ActiveSetup] = {}
        self._closed: dict[UUID, _ActiveSetup] = {}

    # ------------------------------------------------------------------
    # Public surface
    # ------------------------------------------------------------------

    def register(self, setups: list[Setup]) -> None:
        """Add new ARMED setups to tracking. Idempotent on ``setup.id``.

        Raises ``ValueError`` if a setup is not in ARMED state — the
        state machine only accepts entries that begin life ARMED;
        re-registering an already-tracked setup is a silent no-op.
        """
        for s in setups:
            if s.state != SetupState.ARMED:
                raise ValueError(
                    "SetupStateMachineV1.register only accepts ARMED setups; "
                    f"got {s.state}"
                )
            if s.id in self._active or s.id in self._closed:
                continue
            self._active[s.id] = _ActiveSetup(setup=s, state=SetupState.ARMED)

    def step(
        self,
        *,
        bar: Candle,
        cisds: list[CISD] | None = None,
        narrative: MarketNarrative | None = None,
    ) -> list[V1TransitionEvent]:
        """Advance every active setup by one bar.

        Args:
            bar: the closed candle for this step (any timeframe).
            cisds: LTF CISD entities visible at this bar; the state
                machine picks the first match per setup. Caller is
                responsible for surfacing the right LTF CISDs (e.g.
                M1 CISDs for an M5 setup); the state machine only
                applies its own timeframe / direction / proximity
                filters.
            narrative: latest aggregated narrative output (per
                ``ict_trader.bias_engine.aggregator.NarrativeAggregator``)
                used to detect bias flips. ``None`` means no narrative
                input this bar — no flip ever fires.

        Returns:
            list of ``V1TransitionEvent`` emitted this step (may be
            empty). Setups that close move from ``_active`` to
            ``_closed`` for ``closed_setups()`` access.
        """
        events: list[V1TransitionEvent] = []
        cisds_list = cisds or []
        to_close: list[UUID] = []

        if self._is_eod_bar(bar):
            for setup_id, active in list(self._active.items()):
                events.append(self._emit_eod(active, bar))
                to_close.append(setup_id)
            self._move_to_closed(to_close)
            return events

        for setup_id, active in list(self._active.items()):
            ev_list = self._step_one(active, bar, cisds_list, narrative)
            events.extend(ev_list)
            if active.state in (
                SetupState.CLOSED,
                SetupState.EXPIRED,
                SetupState.INVALIDATED,
            ):
                to_close.append(setup_id)

        self._move_to_closed(to_close)
        return events

    def get_active(self) -> dict[UUID, SetupState]:
        """Snapshot of active setups keyed on id → current state."""
        return {sid: a.state for sid, a in self._active.items()}

    def all_transitions(self) -> list[V1TransitionEvent]:
        """All emitted transitions across closed + active setups.

        Per-setup emit order is preserved; cross-setup order is closed
        setups first (in the order they were moved to closed) followed
        by still-active setups (in registration order).
        """
        out: list[V1TransitionEvent] = []
        for active in self._closed.values():
            out.extend(active.transitions)
        for active in self._active.values():
            out.extend(active.transitions)
        return out

    def closed_setups(self) -> list[_ActiveSetup]:
        """Closed setups (CLOSED / EXPIRED / INVALIDATED).

        Returned ``_ActiveSetup`` objects are the live internal records
        — callers MUST treat them as read-only. A future SetupSimulator
        v1 will use this to project ``SimulatedTrade`` records.
        """
        return list(self._closed.values())

    # ------------------------------------------------------------------
    # Per-setup step
    # ------------------------------------------------------------------

    def _step_one(
        self,
        active: _ActiveSetup,
        bar: Candle,
        cisds: list[CISD],
        narrative: MarketNarrative | None,
    ) -> list[V1TransitionEvent]:
        if active.state == SetupState.ARMED:
            return self._step_armed(active, bar, cisds, narrative)
        if active.state == SetupState.TRIGGERED:
            return self._step_triggered(active, bar)
        if active.state == SetupState.FILLED:
            return self._step_filled(active, bar)
        return []

    def _step_armed(
        self,
        active: _ActiveSetup,
        bar: Candle,
        cisds: list[CISD],
        narrative: MarketNarrative | None,
    ) -> list[V1TransitionEvent]:
        events: list[V1TransitionEvent] = []
        s = active.setup

        # Bias-flip first (per #040: passive ARMED is invalidated only by
        # external signals, not price). Checked before CISD so a flipped
        # narrative wins over a coincident matching CISD this bar.
        if self._narrative_flipped(s, narrative):
            assert narrative is not None  # narrowed by _narrative_flipped
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.ARMED,
                    to_state=SetupState.INVALIDATED,
                    reason=V1TransitionReason.BIAS_FLIPPED,
                    note=f"narrative_bias={narrative.directional_bias.value}",
                )
            )
            return events

        # CISD trigger (Unicorn / OTE SOP step 7)
        matching = self._pick_matching_cisd(cisds, s, bar)
        if matching is not None:
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.ARMED,
                    to_state=SetupState.TRIGGERED,
                    reason=V1TransitionReason.LTF_CISD_TRIGGERED,
                    price_at_event=matching.sensitive_price,
                    note=f"cisd_id={matching.id}",
                )
            )
            active.triggering_cisd_id = matching.id
            active.bars_since_triggered = 0
            # No same-bar fill: returning here defers the
            # TRIGGERED → FILLED check to the next bar's step() call,
            # enforcing the INN-172 "不 instant-fill" scope rule.
            return events

        # No external invalidation, no trigger — passive timeout per
        # conflicts.md #040 (close-past-SL pre-fill does NOT invalidate;
        # only entry_wait_bars timeout closes ARMED setups).
        active.bars_since_armed += 1
        if active.bars_since_armed >= self._cfg.entry_wait_bars:
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.ARMED,
                    to_state=SetupState.EXPIRED,
                    reason=V1TransitionReason.EXPIRED_NO_TRIGGER,
                )
            )
        return events

    def _step_triggered(
        self, active: _ActiveSetup, bar: Candle
    ) -> list[V1TransitionEvent]:
        events: list[V1TransitionEvent] = []
        s = active.setup

        if self._bar_taps_entry(s, bar):
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.TRIGGERED,
                    to_state=SetupState.FILLED,
                    reason=V1TransitionReason.TAP_FILLED,
                    price_at_event=s.entry_price,
                )
            )
            active.bars_since_filled = 0
            return events

        active.bars_since_triggered += 1
        if active.bars_since_triggered >= self._cfg.triggered_wait_bars:
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.TRIGGERED,
                    to_state=SetupState.EXPIRED,
                    reason=V1TransitionReason.EXPIRED_NO_TRIGGER,
                )
            )
        return events

    def _step_filled(self, active: _ActiveSetup, bar: Candle) -> list[V1TransitionEvent]:
        events: list[V1TransitionEvent] = []
        s = active.setup

        # SL precedence — same-bar SL+TP closes at SL (conservative;
        # intra-bar tick order is unknown).
        if self._bar_hits_sl(s, bar):
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.FILLED,
                    to_state=SetupState.CLOSED,
                    reason=V1TransitionReason.SL_HIT,
                    price_at_event=s.sl_price,
                )
            )
            return events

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
                    to_state=SetupState.FILLED,
                    reason=V1TransitionReason.TP1_PARTIAL,
                    price_at_event=s.tp1_price,
                    note=f"partial_close_pct={self._cfg.tp1_partial_pct}",
                )
            )

        if s.tp2_price is not None and self._bar_hits_tp(s, bar, s.tp2_price):
            events.append(
                self._emit(
                    active,
                    bar=bar,
                    from_state=SetupState.FILLED,
                    to_state=SetupState.CLOSED,
                    reason=V1TransitionReason.TP2_HIT,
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

    def _bar_hits_sl(self, setup: Setup, bar: Candle) -> bool:
        if setup.direction == Direction.BULLISH:
            return bar.low <= setup.sl_price
        return bar.high >= setup.sl_price

    def _bar_hits_tp(self, setup: Setup, bar: Candle, tp_price: Decimal) -> bool:
        if setup.direction == Direction.BULLISH:
            return bar.high >= tp_price
        return bar.low <= tp_price

    def _is_eod_bar(self, bar: Candle) -> bool:
        ny_dt = bar.ts_utc.astimezone(_NY_TZ)
        return ny_dt.time() >= self._cfg.eod_close_time_ny

    def _narrative_flipped(
        self, setup: Setup, narrative: MarketNarrative | None
    ) -> bool:
        if narrative is None:
            return False
        if narrative.directional_bias == Direction.NEUTRAL:
            return False
        return narrative.directional_bias != setup.direction

    def _pick_matching_cisd(
        self, cisds: list[CISD], setup: Setup, bar: Candle
    ) -> CISD | None:
        proximity = setup.risk_per_unit * self._cfg.cisd_proximity_factor
        for cisd in cisds:
            if cisd.symbol != setup.symbol:
                continue
            if not _direction_matches(setup.direction, cisd.direction):
                continue
            if (
                self._cfg.cisd_require_lower_timeframe
                and cisd.timeframe.seconds() >= setup.timeframe.seconds()
            ):
                continue
            if cisd.trigger_bar_ts < setup.formation_ts:
                continue
            if cisd.trigger_bar_ts > bar.ts_utc:
                continue
            if abs(cisd.sensitive_price - setup.entry_price) > proximity:
                continue
            return cisd
        return None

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
        reason: V1TransitionReason,
        price_at_event: Decimal | None = None,
        note: str = "",
    ) -> V1TransitionEvent:
        ev = V1TransitionEvent(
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
        if to_state != from_state:
            active.state = to_state
        return ev

    def _emit_eod(self, active: _ActiveSetup, bar: Candle) -> V1TransitionEvent:
        if active.state == SetupState.FILLED:
            return self._emit(
                active,
                bar=bar,
                from_state=SetupState.FILLED,
                to_state=SetupState.CLOSED,
                reason=V1TransitionReason.EOD_FORCE_CLOSE,
                price_at_event=bar.close,
            )
        return self._emit(
            active,
            bar=bar,
            from_state=active.state,
            to_state=SetupState.EXPIRED,
            reason=V1TransitionReason.EOD_FORCE_CLOSE,
        )

    def _move_to_closed(self, ids: list[UUID]) -> None:
        for setup_id in ids:
            if setup_id in self._active:
                self._closed[setup_id] = self._active.pop(setup_id)


def _direction_matches(setup_dir: Direction, cisd_dir: FVGDirection) -> bool:
    """Cross-package Direction comparison.

    ``Direction`` (planning) and ``FVGDirection`` (PDA) are separate
    StrEnums but share the lowercase value spellings ``"bullish"`` /
    ``"bearish"``. Setups never carry NEUTRAL direction in practice
    (entry detectors emit BULLISH or BEARISH only); this helper
    therefore only ever compares the two non-neutral arms.
    """
    return setup_dir.value == cisd_dir.value


__all__ = [
    "V1_EXIT_REASONS",
    "SetupStateMachineV1",
    "StateMachineV1Config",
    "V1TransitionEvent",
    "V1TransitionReason",
]
