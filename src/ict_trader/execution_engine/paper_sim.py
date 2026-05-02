"""Internal deterministic paper-sim executor for M1 replay gates."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from ..data_pipeline.models import Candle, CandleSeries
from ..market_structure.models import EntityRef
from ..order_engine.models import OrderIntent, OrderIntentStatus, OrderSide, OrderType
from ..risk_engine.models import RiskDecision, RiskDecisionStatus
from .models import ExecutionReport, ExecutionReportStatus, ExecutionSource

_EXECUTABLE_ORDER_STATUSES = {OrderIntentStatus.READY}


@dataclass(frozen=True)
class DeterministicPaperSimExecutor:
    """Fill only from local deterministic candle evidence.

    The executor does not submit live orders and does not read broker state. It
    creates an ``ExecutionReport`` from the public ``OrderIntent`` and
    ``RiskDecision`` contracts, then uses the supplied local replay candles to
    decide whether the entry price was touched.
    """

    source: ExecutionSource = ExecutionSource.PAPER_SIM
    fees: Decimal = Decimal("0")
    slippage: Decimal = Decimal("0")

    def execute(
        self,
        order_intent: OrderIntent,
        risk_decision: RiskDecision,
        *,
        candle_series: CandleSeries | None = None,
        candles: Iterable[Candle] | None = None,
        reported_at: datetime | None = None,
        fill_quantity: Decimal | None = None,
    ) -> ExecutionReport:
        if self.source == ExecutionSource.BROKER:
            raise ValueError("DeterministicPaperSimExecutor cannot use broker source")

        replay_candles = _resolve_candles(candle_series=candle_series, candles=candles)
        report_time = reported_at or _default_reported_at(replay_candles)
        raw_ref = _candle_series_ref(candle_series)

        non_fill_report = _non_fill_report_for_blocked_path(
            order_intent,
            risk_decision,
            source=self.source,
            reported_at=report_time,
            raw_ref=raw_ref,
        )
        if non_fill_report is not None:
            return non_fill_report

        touch = _first_entry_touch(order_intent, replay_candles, reported_at=report_time)
        if touch is None:
            return ExecutionReport(
                order_intent_id=order_intent.id,
                symbol=order_intent.symbol,
                side=order_intent.side,
                status=ExecutionReportStatus.EXPIRED,
                source=self.source,
                reported_at=report_time,
                raw_ref=raw_ref,
            )

        actual_fill_quantity = fill_quantity or order_intent.quantity
        if actual_fill_quantity <= 0:
            raise ValueError("paper-sim fill_quantity must be positive")
        if actual_fill_quantity > order_intent.quantity:
            raise ValueError("paper-sim fill_quantity cannot exceed OrderIntent.quantity")

        status = (
            ExecutionReportStatus.PARTIALLY_FILLED
            if actual_fill_quantity < order_intent.quantity
            else ExecutionReportStatus.FILLED
        )
        return ExecutionReport(
            order_intent_id=order_intent.id,
            symbol=order_intent.symbol,
            side=order_intent.side,
            status=status,
            source=self.source,
            reported_at=report_time,
            filled_at=touch.ts_utc,
            filled_quantity=actual_fill_quantity,
            avg_fill_price=_fill_price(order_intent, self.slippage),
            fees=self.fees,
            slippage=self.slippage,
            raw_ref=raw_ref,
        )


def simulate_paper_execution(
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
    *,
    candle_series: CandleSeries | None = None,
    candles: Iterable[Candle] | None = None,
    reported_at: datetime | None = None,
    fill_quantity: Decimal | None = None,
) -> ExecutionReport:
    """Convenience wrapper around ``DeterministicPaperSimExecutor``."""

    return DeterministicPaperSimExecutor().execute(
        order_intent,
        risk_decision,
        candle_series=candle_series,
        candles=candles,
        reported_at=reported_at,
        fill_quantity=fill_quantity,
    )


def _non_fill_report_for_blocked_path(
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
    *,
    source: ExecutionSource,
    reported_at: datetime,
    raw_ref: EntityRef | None,
) -> ExecutionReport | None:
    rejection_reasons = _execution_rejection_reasons(order_intent, risk_decision)
    if rejection_reasons:
        return ExecutionReport(
            order_intent_id=order_intent.id,
            symbol=order_intent.symbol,
            side=order_intent.side,
            status=ExecutionReportStatus.REJECTED,
            source=source,
            reported_at=reported_at,
            rejection_reasons=rejection_reasons,
            raw_ref=raw_ref,
        )

    if order_intent.status == OrderIntentStatus.CANCELLED:
        return ExecutionReport(
            order_intent_id=order_intent.id,
            symbol=order_intent.symbol,
            side=order_intent.side,
            status=ExecutionReportStatus.CANCELLED,
            source=source,
            reported_at=reported_at,
            raw_ref=raw_ref,
        )

    return None


def _execution_rejection_reasons(
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
) -> list[str]:
    reasons: list[str] = []
    if order_intent.risk_decision_id != risk_decision.id:
        reasons.append("OrderIntent.risk_decision_id must match RiskDecision.id")
    if risk_decision.status != RiskDecisionStatus.APPROVED:
        reasons.extend(risk_decision.rejection_reasons)
        reasons.append(f"RiskDecision.status is {risk_decision.status.value}")
    if order_intent.status == OrderIntentStatus.REJECTED:
        reasons.append("OrderIntent.status is rejected")
    elif order_intent.status not in _EXECUTABLE_ORDER_STATUSES | {OrderIntentStatus.CANCELLED}:
        reasons.append("only ready OrderIntent can enter paper-sim execution")
    if order_intent.quantity <= 0:
        reasons.append("paper-sim execution requires positive OrderIntent.quantity")
    return reasons


def _first_entry_touch(
    order_intent: OrderIntent,
    candles: Sequence[Candle],
    *,
    reported_at: datetime,
) -> Candle | None:
    for candle in candles:
        if candle.symbol != order_intent.symbol:
            continue
        if candle.ts_utc > reported_at:
            continue
        if order_intent.order_type == OrderType.MARKET:
            return candle
        if candle.low <= order_intent.entry_price <= candle.high:
            return candle
    return None


def _fill_price(order_intent: OrderIntent, slippage: Decimal) -> Decimal:
    base_price = order_intent.entry_price
    if order_intent.side == OrderSide.BUY:
        return base_price + slippage
    return base_price - slippage


def _resolve_candles(
    *,
    candle_series: CandleSeries | None,
    candles: Iterable[Candle] | None,
) -> tuple[Candle, ...]:
    if candle_series is not None:
        return candle_series.candles
    if candles is None:
        return ()
    return tuple(candles)


def _default_reported_at(candles: Sequence[Candle]) -> datetime:
    if candles:
        return candles[-1].ts_utc
    return datetime.now(UTC)


def _candle_series_ref(candle_series: CandleSeries | None) -> EntityRef | None:
    if candle_series is None:
        return None
    return EntityRef(kind="candle_series", id=candle_series.id, context="market_data")


__all__ = ["DeterministicPaperSimExecutor", "simulate_paper_execution"]
