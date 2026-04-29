"""SetupSimulator — drive SetupStateEngine over a candle stream + aggregate
closed setups into SimulatedTrade records with P&L computation.

v0 contract:
    - 1 contract per setup (sizing 留 v1 / Risk Manager Phase 10)
    - Slippage = 0 / fee = 0 (留 v1)
    - TP1 50% partial then SL→BE rule (per SOP) — v0 simplifies: TP1 partial
      is recorded but the remaining 50% still closes at TP2/SL/EOD with no
      early "BE stopped" exit. Net P&L is partial-weighted average.
    - EXPIRED / INVALIDATED setups generate NO SimulatedTrade (no fill happened)
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ..data_pipeline.models import Candle
from ..entry_engine.models import Setup, SetupState
from ..pda_engine.models import FVGDirection
from .engine import SetupStateEngine, SetupStateEngineConfig, _ActiveSetup
from .models import (
    EXIT_REASONS,
    InstrumentSpec,
    SetupTransitionEvent,
    SimulatedTrade,
    TransitionReason,
)


class SimulationReport(BaseModel):
    """Aggregate simulator output. P&L + counts + breakdown."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    bar_count: int
    setup_count: int  # total setups registered (regardless of outcome)
    trades: list[SimulatedTrade] = Field(default_factory=list)
    expired_count: int = 0  # setups that expired without fill
    invalidated_count: int = 0  # setups invalidated pre-fill

    @property
    def closed_count(self) -> int:
        """Number of setups that filled and closed (have a SimulatedTrade)."""
        return len(self.trades)

    @property
    def total_pnl_points(self) -> Decimal:
        return sum((t.pnl_points for t in self.trades), Decimal(0))

    @property
    def total_pnl_ticks(self) -> Decimal:
        return sum((t.pnl_ticks for t in self.trades), Decimal(0))

    @property
    def total_pnl_dollars(self) -> Decimal | None:
        usd = Decimal(0)
        any_dollar = False
        for t in self.trades:
            if t.pnl_dollars is not None:
                usd += t.pnl_dollars
                any_dollar = True
        return usd if any_dollar else None

    @property
    def win_count(self) -> int:
        return sum(1 for t in self.trades if t.pnl_points > 0)

    @property
    def loss_count(self) -> int:
        return sum(1 for t in self.trades if t.pnl_points < 0)

    @property
    def win_rate(self) -> Decimal | None:
        n = self.closed_count
        return Decimal(self.win_count) / Decimal(n) if n > 0 else None

    @property
    def exit_reason_breakdown(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for t in self.trades:
            out[t.exit_reason.value] = out.get(t.exit_reason.value, 0) + 1
        return out


@dataclass
class SetupSimulator:
    """Drive a SetupStateEngine + build SimulatedTrade records.

    Usage:
        sim = SetupSimulator(instrument=InstrumentSpec(symbol="MNQ"))
        report = sim.run(setups=armed_setups, candles=bar_stream)

    The simulator owns its own SetupStateEngine instance per ``run()`` call —
    no state leaks between runs.
    """

    state_config: SetupStateEngineConfig | None = None
    instrument: InstrumentSpec | None = None
    tp1_partial_pct: Decimal = Decimal("0.5")  # mirrors state engine config

    def run(self, *, setups: list[Setup], candles: list[Candle]) -> SimulationReport:
        engine = SetupStateEngine(self.state_config)
        engine.register(setups)
        for bar in candles:
            engine.step(bar)

        trades: list[SimulatedTrade] = []
        expired = 0
        invalidated = 0
        for active in engine.closed_setups():
            if active.state == SetupState.EXPIRED:
                expired += 1
                continue
            if active.state == SetupState.INVALIDATED:
                invalidated += 1
                continue
            # state == CLOSED → must have filled then closed
            trade = self._build_trade(active)
            if trade is not None:
                trades.append(trade)

        return SimulationReport(
            bar_count=len(candles),
            setup_count=len(setups),
            trades=trades,
            expired_count=expired,
            invalidated_count=invalidated,
        )

    # ------------------------------------------------------------------
    # Trade builder
    # ------------------------------------------------------------------

    def _build_trade(self, active: _ActiveSetup) -> SimulatedTrade | None:
        s = active.setup
        triggered = self._first_with_reason(active.transitions, TransitionReason.TAP_TRIGGERED)
        filled = self._first_with_reason(active.transitions, TransitionReason.INSTANT_FILL)
        closing = self._closing_event(active.transitions)
        if triggered is None or filled is None or closing is None:
            return None

        partials = [ev for ev in active.transitions if ev.reason == TransitionReason.TP1_PARTIAL]
        partial_exits: list[tuple] = [  # type: ignore[type-arg]
            (
                ev.ts,
                ev.price_at_event if ev.price_at_event is not None else s.entry_price,
                self.tp1_partial_pct,
                ev.reason,
            )
            for ev in partials
        ]

        exit_price = closing.price_at_event if closing.price_at_event is not None else s.entry_price

        pnl_points = self._compute_pnl_points(
            direction=s.direction,
            entry_price=s.entry_price,
            exit_price=exit_price,
            partial_price=(
                partials[0].price_at_event
                if partials and partials[0].price_at_event is not None
                else None
            ),
            partial_pct=self.tp1_partial_pct if partials else None,
        )
        pnl_ticks = (
            pnl_points / self.instrument.tick_size if self.instrument else pnl_points * Decimal(4)
        )
        pnl_dollars = pnl_points * self.instrument.point_value_dollars if self.instrument else None

        return SimulatedTrade(
            setup_id=s.id,
            model_name=s.model_name,
            symbol=s.symbol,
            direction=s.direction,
            armed_ts=s.formation_ts,
            triggered_ts=triggered.ts,
            filled_ts=filled.ts,
            closed_ts=closing.ts,
            exit_reason=closing.reason,
            entry_price=s.entry_price,
            exit_price=exit_price,
            sl_price=s.sl_price,
            tp1_price=s.tp1_price,
            tp2_price=s.tp2_price,
            partial_exits=partial_exits,
            bars_in_trade=active.bars_since_filled,
            pnl_points=pnl_points,
            pnl_ticks=pnl_ticks,
            pnl_dollars=pnl_dollars,
        )

    @staticmethod
    def _first_with_reason(
        events: list[SetupTransitionEvent], reason: TransitionReason
    ) -> SetupTransitionEvent | None:
        for ev in events:
            if ev.reason == reason:
                return ev
        return None

    @staticmethod
    def _closing_event(
        events: list[SetupTransitionEvent],
    ) -> SetupTransitionEvent | None:
        for ev in reversed(events):
            if ev.reason in EXIT_REASONS and ev.to_state in (
                SetupState.CLOSED,
                SetupState.EXPIRED,
                SetupState.INVALIDATED,
            ):
                return ev
        return None

    @staticmethod
    def _compute_pnl_points(
        *,
        direction: FVGDirection,
        entry_price: Decimal,
        exit_price: Decimal,
        partial_price: Decimal | None,
        partial_pct: Decimal | None,
    ) -> Decimal:
        """Direction-respecting P&L with optional TP1 partial-close weighting.

        v0 model: TP1 closes ``partial_pct`` of position at ``partial_price``,
        the remaining ``1 - partial_pct`` closes at ``exit_price``.
        """
        if direction == FVGDirection.BULLISH:
            full_leg = exit_price - entry_price
            if partial_price is not None and partial_pct is not None:
                partial_leg = partial_price - entry_price
                return partial_pct * partial_leg + (Decimal(1) - partial_pct) * full_leg
            return full_leg
        full_leg = entry_price - exit_price
        if partial_price is not None and partial_pct is not None:
            partial_leg = entry_price - partial_price
            return partial_pct * partial_leg + (Decimal(1) - partial_pct) * full_leg
        return full_leg


__all__ = ["SetupSimulator", "SimulationReport"]
