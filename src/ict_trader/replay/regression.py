"""Reusable replay regression helpers for pseudo-live boundary checks."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ..data_pipeline.models import Candle
from .closed_bar_adapter import (
    m1_closed_bar_as_of,
    m1_closed_bar_inputs_from_candles,
)
from .runner import (
    M1BarDrivenCandleResult,
    M1BarDrivenRunner,
    M1ClosedBarInput,
)


class M1ReplayBusinessBoundary(BaseModel):
    """Stable business-facing replay boundary, excluding random object ids."""

    model_config = ConfigDict(frozen=True)

    failure_stage: str | None = None
    skip_reason: str | None = None
    setup_status: str | None = None
    setup_direction: str | None = None
    candidate: tuple[str, str, Decimal, Decimal, tuple[Decimal, ...]] | None = None
    risk: tuple[str, Decimal | None, Decimal | None] | None = None
    order: tuple[str, str, Decimal, Decimal, Decimal, tuple[Decimal, ...]] | None = None
    execution: tuple[str, Decimal | None, Decimal | None] | None = None
    position_status: str | None = None
    has_review: bool = False
    audit_stage_statuses: dict[str, str] = Field(default_factory=dict)


class M1PseudoLiveFinalBoundaryRegressionResult(BaseModel):
    """Direct-batch vs pseudo-live final-bar boundary comparison."""

    model_config = ConfigDict(frozen=True)

    pseudo_live: M1BarDrivenCandleResult
    direct_batch: M1BarDrivenCandleResult
    pseudo_live_boundary: M1ReplayBusinessBoundary
    direct_batch_boundary: M1ReplayBusinessBoundary

    @property
    def equivalent(self) -> bool:
        return self.pseudo_live_boundary == self.direct_batch_boundary


def project_m1_replay_business_boundary(
    result: M1BarDrivenCandleResult,
) -> M1ReplayBusinessBoundary:
    """Project one runner result to deterministic business fields only."""

    candidate = result.trade_candidate
    risk = result.risk_decision
    order = result.order_intent
    execution = result.execution_report
    setup = result.setup_decision
    position = result.position_state

    return M1ReplayBusinessBoundary(
        failure_stage=result.failure_stage.value if result.failure_stage else None,
        skip_reason=result.skip_reason,
        setup_status=setup.status.value if setup is not None else None,
        setup_direction=(
            setup.direction.value if setup is not None and setup.direction is not None else None
        ),
        candidate=None
        if candidate is None
        else (
            candidate.symbol,
            candidate.direction.value,
            candidate.entry_price,
            candidate.stop_price,
            tuple(candidate.target_prices),
        ),
        risk=None
        if risk is None
        else (risk.status.value, risk.account_risk_pct, risk.position_size),
        order=None
        if order is None
        else (
            order.status.value,
            order.side.value,
            order.quantity,
            order.entry_price,
            order.stop_price,
            tuple(order.target_prices),
        ),
        execution=None
        if execution is None
        else (
            execution.status.value,
            execution.filled_quantity,
            execution.avg_fill_price,
        ),
        position_status=position.status.value if position is not None else None,
        has_review=result.trade_review is not None,
        audit_stage_statuses=result.audit_summary.stage_statuses(),
    )


def compare_pseudo_live_final_boundary(
    runner: M1BarDrivenRunner,
    candles: Iterable[Candle],
    *,
    steps: Iterable[M1ClosedBarInput] | None = None,
) -> M1PseudoLiveFinalBoundaryRegressionResult:
    """Run one candle slice through pseudo-live and direct final-bar paths."""

    candle_tuple = tuple(candles)
    if not candle_tuple:
        raise ValueError("pseudo-live final-boundary regression requires at least one Candle")

    step_tuple = (
        tuple(steps)
        if steps is not None
        else tuple(m1_closed_bar_inputs_from_candles(candle_tuple))
    )
    pseudo_live = runner.run_pseudo_live(step_tuple).last_result
    if pseudo_live is None:
        raise ValueError("pseudo-live final-boundary regression produced no result")

    final_candle = candle_tuple[-1]
    direct_batch = runner.process_candle(
        final_candle,
        history=candle_tuple[:-1],
        expected_data_watermark=final_candle.ts_utc,
        expected_as_of=m1_closed_bar_as_of(final_candle),
    )
    return M1PseudoLiveFinalBoundaryRegressionResult(
        pseudo_live=pseudo_live,
        direct_batch=direct_batch,
        pseudo_live_boundary=project_m1_replay_business_boundary(pseudo_live),
        direct_batch_boundary=project_m1_replay_business_boundary(direct_batch),
    )


__all__ = [
    "M1PseudoLiveFinalBoundaryRegressionResult",
    "M1ReplayBusinessBoundary",
    "compare_pseudo_live_final_boundary",
    "project_m1_replay_business_boundary",
]
