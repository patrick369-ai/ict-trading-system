"""Post-fill bar-step SL/TP/EOD monitor for M2 paper-sim path.

Implements ``docs/m1/contracts.md`` §6.5.2 ``PostFillBarStepMonitor`` contract.

The monitor is stateless: it receives a closed bar plus the caller's snapshot of
currently ``open`` / ``partial`` ``PositionState`` views and emits zero or more
exit-phase ``ExecutionReport`` instances in deterministic, priority-ordered
sequence (SL > TP1 > TP2 > Trailing(disabled) > EOD). All §6.5.2.5 fail-closed
edge cases ``raise`` — the monitor never silently accepts a contract violation.

The monitor does **not** read detector internals, ``MarketStateSnapshot``,
``MarketNarrative``, ``TradingPlan``, or broker / LLM state; it consumes only the
public ``OrderIntent`` / ``RiskDecision`` / ``PositionState`` / closed ``Candle``
contracts.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import ROUND_FLOOR, Decimal
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from ..data_pipeline.models import Candle
from ..market_structure.models import EntityRef
from ..order_engine.models import OrderIntent, OrderSide
from ..risk_engine.models import RiskDecision
from ..trade_manager.models import PositionState, PositionStatus
from .models import (
    ExecutionExitReason,
    ExecutionIntentPhase,
    ExecutionReport,
    ExecutionReportStatus,
    ExecutionSource,
)

_NY_TZ = ZoneInfo("America/New_York")
_DEFAULT_EOD_TIME_NY = time(15, 55)  # ADR-009 NY 15:55 ET force-close
_DEFAULT_TP1_PARTIAL_PCT = Decimal("0.5")


@dataclass(frozen=True)
class PostFillMonitorConfig:
    """Tunable knobs for the post-fill monitor.

    ``eod_close_time_ny`` and ``tp1_partial_pct`` track ADR-009 + SOP yaml
    defaults aligned with ``setup_engine.engine.SetupStateEngineConfig``. M2
    spec keeps trailing disabled; flipping it on requires a CCR.
    """

    eod_close_time_ny: time = _DEFAULT_EOD_TIME_NY
    tp1_partial_pct: Decimal = _DEFAULT_TP1_PARTIAL_PCT


@dataclass(frozen=True)
class OpenPositionView:
    """Public snapshot of one ``open`` / ``partial`` position at bar boundary.

    The caller (``M1BarDrivenRunner`` or wrapper) constructs one view per
    position before each closed-bar evaluation. The monitor reads only what is
    here; it does not query state stores or inspect detector internals.

    ``entry_filled_quantity`` is the entry phase fill total seen so far (from
    ``filled`` or ``partially_filled`` entry-phase ExecutionReports).
    ``exit_filled_total`` accumulates exit-phase ``filled_quantity`` already
    applied to the position (it must never exceed ``entry_filled_quantity``).
    ``tp1_partial_filled`` records whether this position has already produced a
    ``tp1_hit`` exit report (the monitor must not re-fire TP1).
    ``trailing_active`` must be ``False`` until a CCR introduces the trailing
    policy field; setting it ``True`` makes the monitor fail-closed.
    """

    order_intent: OrderIntent
    risk_decision: RiskDecision
    position_state: PositionState
    entry_filled_quantity: Decimal
    exit_filled_total: Decimal = Decimal("0")
    tp1_partial_filled: bool = False
    trailing_active: bool = False


@dataclass(frozen=True)
class PostFillBarStepMonitor:
    """Stateless bar-step exit monitor.

    See ``docs/m1/contracts.md`` §6.5.2 for the full contract.
    """

    config: PostFillMonitorConfig = PostFillMonitorConfig()
    source: ExecutionSource = ExecutionSource.PAPER_SIM

    def evaluate(
        self,
        bar: Candle,
        open_positions: Iterable[OpenPositionView],
        *,
        raw_ref: EntityRef | None = None,
    ) -> list[ExecutionReport]:
        """Return exit ``ExecutionReport``s triggered by ``bar`` for each view.

        ``raw_ref`` is the optional ``CandleSeries`` reference for paper-sim /
        replay traceability; it must not point at a broker confirmation.
        Cross-position evaluation order is ``OrderIntent.id`` UUID ascending.
        """

        _validate_source(self.source)
        _validate_bar(bar)

        sorted_views = sorted(open_positions, key=lambda v: v.order_intent.id)
        if not sorted_views:
            return []

        filled_at = _bar_close_at(bar)
        triggered_by = _candle_ref(bar)
        reports: list[ExecutionReport] = []

        for view in sorted_views:
            _validate_view(view, bar)
            reports.extend(
                self._evaluate_one(
                    bar,
                    view,
                    filled_at=filled_at,
                    triggered_by=triggered_by,
                    raw_ref=raw_ref,
                )
            )
        return reports

    def _evaluate_one(
        self,
        bar: Candle,
        view: OpenPositionView,
        *,
        filled_at: datetime,
        triggered_by: EntityRef,
        raw_ref: EntityRef | None,
    ) -> list[ExecutionReport]:
        order = view.order_intent
        side = order.side
        remaining = view.entry_filled_quantity - view.exit_filled_total
        if remaining <= 0:
            raise ValueError(
                "OpenPositionView remaining quantity must be positive; got "
                f"entry={view.entry_filled_quantity} exits={view.exit_filled_total}"
            )

        # 1. SL hit (priority over TP same bar — conservative pessimistic).
        if _bar_envelope_hits(bar, order.stop_price, side, is_stop=True):
            return [
                self._exit_report(
                    view=view,
                    status=ExecutionReportStatus.FILLED,
                    reason=ExecutionExitReason.SL_HIT,
                    filled_quantity=remaining,
                    avg_fill_price=order.stop_price,
                    filled_at=filled_at,
                    triggered_by=triggered_by,
                    raw_ref=raw_ref,
                    cumulative_after=view.exit_filled_total + remaining,
                )
            ]

        reports: list[ExecutionReport] = []
        running_exit_total = view.exit_filled_total
        running_remaining = remaining
        tp1_already_partial = view.tp1_partial_filled

        # 2. TP1 partial (only when not yet partial-filled).
        tp1_price = order.target_prices[0]
        if not tp1_already_partial and _bar_envelope_hits(
            bar, tp1_price, side, is_stop=False
        ):
            tp1_qty = _tp1_partial_quantity(
                view.entry_filled_quantity,
                self.config.tp1_partial_pct,
                running_remaining,
            )
            if tp1_qty > 0:
                running_exit_total = running_exit_total + tp1_qty
                running_remaining = running_remaining - tp1_qty
                status = (
                    ExecutionReportStatus.FILLED
                    if running_remaining == 0
                    else ExecutionReportStatus.PARTIALLY_FILLED
                )
                reports.append(
                    self._exit_report(
                        view=view,
                        status=status,
                        reason=ExecutionExitReason.TP1_HIT,
                        filled_quantity=tp1_qty,
                        avg_fill_price=tp1_price,
                        filled_at=filled_at,
                        triggered_by=triggered_by,
                        raw_ref=raw_ref,
                        cumulative_after=running_exit_total,
                    )
                )
                tp1_already_partial = True
                if running_remaining == 0:
                    return reports

        # 3. TP2 hit (final close) — only when target_prices has a second level.
        if len(order.target_prices) >= 2:
            tp2_price = order.target_prices[1]
            if _bar_envelope_hits(bar, tp2_price, side, is_stop=False):
                running_exit_total = running_exit_total + running_remaining
                reports.append(
                    self._exit_report(
                        view=view,
                        status=ExecutionReportStatus.FILLED,
                        reason=ExecutionExitReason.TP2_HIT,
                        filled_quantity=running_remaining,
                        avg_fill_price=tp2_price,
                        filled_at=filled_at,
                        triggered_by=triggered_by,
                        raw_ref=raw_ref,
                        cumulative_after=running_exit_total,
                    )
                )
                return reports

        # 4. Trailing SL update — disabled in M2 spec; the trailing_active gate
        # already raised in _validate_view if it was set without a CCR.

        # 5. EOD force close.
        if _is_eod_bar(bar, self.config.eod_close_time_ny):
            running_exit_total = running_exit_total + running_remaining
            reports.append(
                self._exit_report(
                    view=view,
                    status=ExecutionReportStatus.FILLED,
                    reason=ExecutionExitReason.EOD_FORCE_CLOSE,
                    filled_quantity=running_remaining,
                    avg_fill_price=bar.close,
                    filled_at=filled_at,
                    triggered_by=triggered_by,
                    raw_ref=raw_ref,
                    cumulative_after=running_exit_total,
                )
            )

        return reports

    def _exit_report(
        self,
        *,
        view: OpenPositionView,
        status: ExecutionReportStatus,
        reason: ExecutionExitReason,
        filled_quantity: Decimal,
        avg_fill_price: Decimal,
        filled_at: datetime,
        triggered_by: EntityRef,
        raw_ref: EntityRef | None,
        cumulative_after: Decimal,
    ) -> ExecutionReport:
        if cumulative_after > view.entry_filled_quantity:
            raise ValueError(
                "cumulative exit filled_quantity would exceed entry filled total: "
                f"entry={view.entry_filled_quantity} cumulative_exit={cumulative_after}"
            )
        return ExecutionReport(
            order_intent_id=view.order_intent.id,
            symbol=view.order_intent.symbol,
            side=view.order_intent.side,
            status=status,
            source=self.source,
            reported_at=filled_at,
            filled_at=filled_at,
            filled_quantity=filled_quantity,
            avg_fill_price=avg_fill_price,
            fees=Decimal("0"),
            slippage=Decimal("0"),
            raw_ref=raw_ref,
            intent_phase=ExecutionIntentPhase.EXIT,
            exit_reason=reason,
            triggered_by=triggered_by,
        )


def _validate_source(source: ExecutionSource) -> None:
    if source == ExecutionSource.BROKER:
        raise ValueError(
            "PostFillBarStepMonitor cannot use broker source; broker post-fill "
            "projection requires a future CCR"
        )


def _validate_bar(bar: Candle) -> None:
    if not bar.is_closed:
        raise ValueError("PostFillBarStepMonitor requires Candle.is_closed=True")
    if bar.ts_utc.tzinfo is None or bar.ts_utc.utcoffset() is None:
        raise ValueError("Candle.ts_utc must be timezone-aware")
    if bar.ts_utc.utcoffset() != timedelta(0):
        raise ValueError("Candle.ts_utc must be UTC")
    for label, value in (
        ("Candle.high", bar.high),
        ("Candle.low", bar.low),
        ("Candle.close", bar.close),
    ):
        if not value.is_finite():
            raise ValueError(f"{label} must be a finite Decimal")
    if bar.high < bar.low:
        raise ValueError(
            f"Candle.high ({bar.high}) cannot be less than Candle.low ({bar.low})"
        )


def _validate_view(view: OpenPositionView, bar: Candle) -> None:
    order = view.order_intent
    position = view.position_state
    if order.symbol != bar.symbol:
        raise ValueError(
            f"OrderIntent.symbol ({order.symbol}) must match Candle.symbol "
            f"({bar.symbol})"
        )
    if position.symbol != bar.symbol:
        raise ValueError(
            f"PositionState.symbol ({position.symbol}) must match Candle.symbol "
            f"({bar.symbol})"
        )
    if position.order_intent_id != order.id:
        raise ValueError("PositionState.order_intent_id must match OrderIntent.id")
    if position.status not in {PositionStatus.OPEN, PositionStatus.PARTIAL}:
        raise ValueError(
            f"PostFillBarStepMonitor requires open/partial PositionState; got "
            f"{position.status.value}"
        )
    if order.stop_price is None:
        raise ValueError("OrderIntent.stop_price is required for monitor input")
    if not order.target_prices:
        raise ValueError("OrderIntent.target_prices must contain at least one level")
    if view.entry_filled_quantity <= 0:
        raise ValueError(
            "OpenPositionView.entry_filled_quantity must be positive"
        )
    if view.exit_filled_total < 0:
        raise ValueError("OpenPositionView.exit_filled_total cannot be negative")
    if view.exit_filled_total > view.entry_filled_quantity:
        raise ValueError(
            "OpenPositionView.exit_filled_total cannot exceed entry_filled_quantity"
        )
    if view.trailing_active:
        raise ValueError(
            "trailing SL is disabled in M2; enabling trailing requires a CCR"
        )


def _bar_envelope_hits(
    bar: Candle,
    price: Decimal,
    side: OrderSide,
    *,
    is_stop: bool,
) -> bool:
    # Long position: SL is below entry → bar.low <= sl triggers stop.
    #                TP is above entry → bar.high >= tp triggers target.
    # Short position: mirrored.
    if side == OrderSide.BUY:
        return bar.low <= price if is_stop else bar.high >= price
    return bar.high >= price if is_stop else bar.low <= price


def _tp1_partial_quantity(
    entry_quantity: Decimal,
    partial_pct: Decimal,
    remaining: Decimal,
) -> Decimal:
    if partial_pct <= 0 or partial_pct >= 1:
        raise ValueError("tp1_partial_pct must be in (0, 1)")
    raw = entry_quantity * partial_pct
    floored = raw.quantize(Decimal("1"), rounding=ROUND_FLOOR)
    if floored <= 0:
        return Decimal("0")
    if floored > remaining:
        return remaining
    return floored


def _is_eod_bar(bar: Candle, eod_close_time_ny: time) -> bool:
    ny_dt = bar.ts_utc.astimezone(_NY_TZ)
    return ny_dt.time() >= eod_close_time_ny


def _bar_close_at(bar: Candle) -> datetime:
    return bar.ts_utc + timedelta(seconds=bar.timeframe.seconds())


def _candle_ref(bar: Candle) -> EntityRef:
    candle_id = uuid5(
        NAMESPACE_URL,
        f"candle:{bar.symbol}:{bar.timeframe.value}:{bar.ts_utc.isoformat()}",
    )
    return EntityRef(kind="candle", id=candle_id, context="market_data")


__all__ = [
    "OpenPositionView",
    "PostFillBarStepMonitor",
    "PostFillMonitorConfig",
]
