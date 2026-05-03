"""Bar-driven M1 replay runner built from public contracts."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..core import SetupModel
from ..data_pipeline.models import Candle
from ..entry_engine.models import TradeCandidate
from ..execution_engine import DeterministicPaperSimExecutor, ExecutionReport
from ..execution_engine.models import ExecutionReportStatus
from ..market_state.models import MarketStateSnapshot
from ..order_engine.models import OrderIntent, OrderIntentStatus
from ..planning.flow import (
    OTETradingFlowResult,
    UnicornTradingFlowResult,
    run_ote_trading_flow,
    run_unicorn_trading_flow,
)
from ..planning.models import TradingPlan
from ..risk_engine.models import RiskDecision, RiskDecisionStatus
from ..setup_engine.models import SetupDecision, SetupDecisionStatus
from ..trade_manager import (
    PositionState,
    PositionStatus,
    TradeReview,
    build_position_state_from_execution_report,
    build_trade_review_skeleton,
)
from .observability import ReplayAuditSummary, ReplayStage, build_replay_audit_summary

FlowResult = UnicornTradingFlowResult | OTETradingFlowResult


class SnapshotProvider(Protocol):
    """Hydrate one public ``MarketStateSnapshot`` for a closed replay candle."""

    def __call__(
        self,
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None: ...


class PlanProvider(Protocol):
    """Return the current public ``TradingPlan`` for a snapshot."""

    def __call__(self, snapshot: MarketStateSnapshot) -> TradingPlan | None: ...


class TradingFlowRunner(Protocol):
    """Run one setup-specific public M1 trading flow."""

    def __call__(
        self,
        snapshot: MarketStateSnapshot,
        plan: TradingPlan | None,
        *,
        account_equity: Decimal | None,
        open_positions: int,
        current_daily_loss_pct: Decimal,
        current_session: str | None,
        decided_at: datetime | None,
    ) -> FlowResult: ...


class M1BarDrivenReplayMetadata(BaseModel):
    """Stable replay identifiers needed by ``ReplayAuditSummary``."""

    model_config = ConfigDict(frozen=True)

    replay_source_id: str
    replay_scenario_id: str
    replay_source_path: str
    candle_series_id: UUID | str | None = None

    @field_validator("replay_source_id", "replay_scenario_id", "replay_source_path")
    @classmethod
    def _require_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("bar-driven replay metadata fields must be non-empty")
        return stripped


class M1BarDrivenCandleResult(BaseModel):
    """Stable per-bar result envelope for M1 replay orchestration."""

    model_config = ConfigDict(frozen=True)

    processed_candle: Candle
    setup_model: SetupModel
    snapshot: MarketStateSnapshot | None = None
    plan: TradingPlan | None = None
    setup_decision: SetupDecision | None = None
    trade_candidate: TradeCandidate | None = None
    risk_decision: RiskDecision | None = None
    order_intent: OrderIntent | None = None
    execution_report: ExecutionReport | None = None
    position_state: PositionState | None = None
    trade_review: TradeReview | None = None
    audit_summary: ReplayAuditSummary
    failure_stage: ReplayStage | None = None
    skip_reason: str | None = None
    flow_rejection_reasons: list[str] = Field(default_factory=list)


class M1BarDrivenRunResult(BaseModel):
    """Result envelope for a finite bar-driven replay stream."""

    model_config = ConfigDict(frozen=True)

    results: tuple[M1BarDrivenCandleResult, ...]

    @property
    def last_result(self) -> M1BarDrivenCandleResult | None:
        if not self.results:
            return None
        return self.results[-1]


@dataclass(frozen=True)
class M1BarDrivenRunner:
    """Thin orchestration entrypoint for closed-bar M1 replay.

    The runner only consumes normalized candles plus injected public
    ``MarketStateSnapshot`` / ``TradingPlan`` providers. It does not read
    detector internals, create orders without ``RiskDecision``, or touch broker
    capabilities.
    """

    snapshot_provider: SnapshotProvider
    plan_provider: PlanProvider
    replay_metadata: M1BarDrivenReplayMetadata
    setup_model: SetupModel = SetupModel.UNICORN
    flow_runner: TradingFlowRunner | None = None
    paper_executor: DeterministicPaperSimExecutor = field(
        default_factory=DeterministicPaperSimExecutor
    )
    account_equity: Decimal | None = Decimal("100000")
    open_positions: int = 0
    current_daily_loss_pct: Decimal = Decimal("0")
    current_session: str | None = None

    def run(self, candles: Iterable[Candle]) -> M1BarDrivenRunResult:
        """Process a finite candle stream one bar at a time."""

        closed_history: list[Candle] = []
        results: list[M1BarDrivenCandleResult] = []
        for candle in candles:
            result = self.process_candle(candle, history=tuple(closed_history))
            results.append(result)
            if candle.is_closed:
                closed_history.append(candle)
        return M1BarDrivenRunResult(results=tuple(results))

    def process_candle(
        self,
        candle: Candle,
        *,
        history: tuple[Candle, ...] = (),
    ) -> M1BarDrivenCandleResult:
        """Process one candle and return a traceable result envelope."""

        if not candle.is_closed:
            return self._build_result(
                candle=candle,
                failure_stage=ReplayStage.DATA,
                skip_reason=_skip_reason(ReplayStage.DATA, "Candle.is_closed is False"),
            )

        history_error = _history_contract_error(history, candle)
        if history_error is not None:
            return self._build_result(
                candle=candle,
                failure_stage=ReplayStage.DATA,
                skip_reason=_skip_reason(ReplayStage.DATA, history_error),
            )

        closed_candles = (*history, candle)
        try:
            snapshot = self.snapshot_provider(candle, closed_candles)
        except Exception as exc:  # pragma: no cover - defensive fail-closed guard
            return self._build_result(
                candle=candle,
                failure_stage=ReplayStage.SNAPSHOT,
                skip_reason=_skip_reason(
                    ReplayStage.SNAPSHOT,
                    f"snapshot provider raised {exc.__class__.__name__}: {exc}",
                ),
            )
        if snapshot is None:
            return self._build_result(
                candle=candle,
                failure_stage=ReplayStage.SNAPSHOT,
                skip_reason=_skip_reason(ReplayStage.SNAPSHOT, "snapshot provider returned None"),
            )

        snapshot_error = _snapshot_contract_error(snapshot, candle)
        if snapshot_error is not None:
            return self._build_result(
                candle=candle,
                snapshot=snapshot,
                failure_stage=ReplayStage.SNAPSHOT,
                skip_reason=_skip_reason(ReplayStage.SNAPSHOT, snapshot_error),
            )

        try:
            plan = self.plan_provider(snapshot)
        except Exception as exc:  # pragma: no cover - defensive fail-closed guard
            return self._build_result(
                candle=candle,
                snapshot=snapshot,
                failure_stage=ReplayStage.PLAN,
                skip_reason=_skip_reason(
                    ReplayStage.PLAN,
                    f"plan provider raised {exc.__class__.__name__}: {exc}",
                ),
            )
        if plan is None:
            return self._build_result(
                candle=candle,
                snapshot=snapshot,
                failure_stage=ReplayStage.PLAN,
                skip_reason=_skip_reason(ReplayStage.PLAN, "TradingPlan is required"),
                flow_rejection_reasons=["TradingPlan is required"],
            )

        plan_error = _plan_contract_error(plan, snapshot)
        if plan_error is not None:
            return self._build_result(
                candle=candle,
                snapshot=snapshot,
                plan=plan,
                failure_stage=ReplayStage.PLAN,
                skip_reason=_skip_reason(ReplayStage.PLAN, plan_error),
            )

        try:
            flow_result = self._run_flow(snapshot, plan)
        except Exception as exc:  # pragma: no cover - defensive fail-closed guard
            return self._build_result(
                candle=candle,
                snapshot=snapshot,
                plan=plan,
                failure_stage=ReplayStage.SETUP,
                skip_reason=_skip_reason(
                    ReplayStage.SETUP,
                    f"trading flow raised {exc.__class__.__name__}: {exc}",
                ),
            )

        failure_stage, skip_reason = _flow_failure(flow_result)
        if failure_stage == ReplayStage.SETUP:
            return self._build_result(
                candle=candle,
                snapshot=snapshot,
                plan=plan,
                setup_decision=flow_result.setup_decision,
                trade_candidate=flow_result.trade_candidate,
                risk_decision=flow_result.risk_decision,
                order_intent=flow_result.order_intent,
                failure_stage=failure_stage,
                skip_reason=skip_reason,
                flow_rejection_reasons=flow_result.rejection_reasons,
            )

        execution_report: ExecutionReport | None = None
        position_state: PositionState | None = None
        trade_review: TradeReview | None = None

        if flow_result.order_intent is None or flow_result.risk_decision is None:
            return self._build_result(
                candle=candle,
                snapshot=snapshot,
                plan=plan,
                setup_decision=flow_result.setup_decision,
                trade_candidate=flow_result.trade_candidate,
                risk_decision=flow_result.risk_decision,
                order_intent=flow_result.order_intent,
                failure_stage=failure_stage or ReplayStage.ORDER,
                skip_reason=skip_reason
                or _skip_reason(ReplayStage.ORDER, "OrderIntent and RiskDecision are required"),
                flow_rejection_reasons=flow_result.rejection_reasons,
            )

        try:
            execution_report = self.paper_executor.execute(
                flow_result.order_intent,
                flow_result.risk_decision,
                candles=closed_candles,
                reported_at=snapshot.as_of,
            )
        except Exception as exc:  # pragma: no cover - defensive fail-closed guard
            return self._build_result(
                candle=candle,
                snapshot=snapshot,
                plan=plan,
                setup_decision=flow_result.setup_decision,
                trade_candidate=flow_result.trade_candidate,
                risk_decision=flow_result.risk_decision,
                order_intent=flow_result.order_intent,
                failure_stage=ReplayStage.EXECUTION,
                skip_reason=_skip_reason(
                    ReplayStage.EXECUTION,
                    f"paper-sim raised {exc.__class__.__name__}: {exc}",
                ),
                flow_rejection_reasons=flow_result.rejection_reasons,
            )

        try:
            position_state = build_position_state_from_execution_report(
                flow_result.order_intent,
                flow_result.risk_decision,
                execution_report,
            )
        except Exception as exc:  # pragma: no cover - defensive fail-closed guard
            return self._build_result(
                candle=candle,
                snapshot=snapshot,
                plan=plan,
                setup_decision=flow_result.setup_decision,
                trade_candidate=flow_result.trade_candidate,
                risk_decision=flow_result.risk_decision,
                order_intent=flow_result.order_intent,
                execution_report=execution_report,
                failure_stage=ReplayStage.POSITION,
                skip_reason=_skip_reason(
                    ReplayStage.POSITION,
                    f"position lifecycle raised {exc.__class__.__name__}: {exc}",
                ),
                flow_rejection_reasons=flow_result.rejection_reasons,
            )

        if failure_stage is None:
            failure_stage, skip_reason = _post_execution_failure(
                execution_report,
                position_state,
            )

        if flow_result.setup_decision is not None and flow_result.trade_candidate is not None:
            try:
                trade_review = build_trade_review_skeleton(
                    plan,
                    flow_result.setup_decision,
                    flow_result.trade_candidate,
                    flow_result.risk_decision,
                    flow_result.order_intent,
                    position_state,
                    reviewed_at=snapshot.as_of + timedelta(minutes=1),
                    execution_notes=[f"paper_sim_execution_report:{execution_report.id}"],
                    risk_notes=[
                        *flow_result.risk_decision.rejection_reasons,
                        *flow_result.risk_decision.notes,
                    ],
                )
            except Exception as exc:  # pragma: no cover - defensive fail-closed guard
                return self._build_result(
                    candle=candle,
                    snapshot=snapshot,
                    plan=plan,
                    setup_decision=flow_result.setup_decision,
                    trade_candidate=flow_result.trade_candidate,
                    risk_decision=flow_result.risk_decision,
                    order_intent=flow_result.order_intent,
                    execution_report=execution_report,
                    position_state=position_state,
                    failure_stage=ReplayStage.REVIEW,
                    skip_reason=_skip_reason(
                        ReplayStage.REVIEW,
                        f"trade review raised {exc.__class__.__name__}: {exc}",
                    ),
                    flow_rejection_reasons=flow_result.rejection_reasons,
                )

        return self._build_result(
            candle=candle,
            snapshot=snapshot,
            plan=plan,
            setup_decision=flow_result.setup_decision,
            trade_candidate=flow_result.trade_candidate,
            risk_decision=flow_result.risk_decision,
            order_intent=flow_result.order_intent,
            execution_report=execution_report,
            position_state=position_state,
            trade_review=trade_review,
            failure_stage=failure_stage,
            skip_reason=skip_reason,
            flow_rejection_reasons=flow_result.rejection_reasons,
        )

    def _run_flow(
        self,
        snapshot: MarketStateSnapshot,
        plan: TradingPlan,
    ) -> FlowResult:
        runner = self.flow_runner or self._default_flow_runner
        return runner(
            snapshot,
            plan,
            account_equity=self.account_equity,
            open_positions=self.open_positions,
            current_daily_loss_pct=self.current_daily_loss_pct,
            current_session=self.current_session,
            decided_at=snapshot.as_of,
        )

    def _default_flow_runner(
        self,
        snapshot: MarketStateSnapshot,
        plan: TradingPlan | None,
        *,
        account_equity: Decimal | None,
        open_positions: int,
        current_daily_loss_pct: Decimal,
        current_session: str | None,
        decided_at: datetime | None,
    ) -> FlowResult:
        if self.setup_model == SetupModel.UNICORN:
            return run_unicorn_trading_flow(
                snapshot,
                plan,
                account_equity=account_equity,
                open_positions=open_positions,
                current_daily_loss_pct=current_daily_loss_pct,
                current_session=current_session,
                decided_at=decided_at,
            )
        if self.setup_model == SetupModel.OTE:
            return run_ote_trading_flow(
                snapshot,
                plan,
                account_equity=account_equity,
                open_positions=open_positions,
                current_daily_loss_pct=current_daily_loss_pct,
                current_session=current_session,
                decided_at=decided_at,
            )
        raise ValueError(f"unsupported setup_model: {self.setup_model}")

    def _build_result(
        self,
        *,
        candle: Candle,
        snapshot: MarketStateSnapshot | None = None,
        plan: TradingPlan | None = None,
        setup_decision: SetupDecision | None = None,
        trade_candidate: TradeCandidate | None = None,
        risk_decision: RiskDecision | None = None,
        order_intent: OrderIntent | None = None,
        execution_report: ExecutionReport | None = None,
        position_state: PositionState | None = None,
        trade_review: TradeReview | None = None,
        failure_stage: ReplayStage | None = None,
        skip_reason: str | None = None,
        flow_rejection_reasons: list[str] | None = None,
    ) -> M1BarDrivenCandleResult:
        audit_summary = build_replay_audit_summary(
            replay_source_id=self.replay_metadata.replay_source_id,
            replay_scenario_id=self.replay_metadata.replay_scenario_id,
            replay_source_path=self.replay_metadata.replay_source_path,
            candle_series_id=self.replay_metadata.candle_series_id,
            setup_model=self.setup_model,
            snapshot=snapshot,
            plan=plan,
            setup_decision=setup_decision,
            trade_candidate=trade_candidate,
            risk_decision=risk_decision,
            order_intent=order_intent,
            execution_report=execution_report,
            position_state=position_state,
            trade_review=trade_review,
        )
        return M1BarDrivenCandleResult(
            processed_candle=candle,
            setup_model=self.setup_model,
            snapshot=snapshot,
            plan=plan,
            setup_decision=setup_decision,
            trade_candidate=trade_candidate,
            risk_decision=risk_decision,
            order_intent=order_intent,
            execution_report=execution_report,
            position_state=position_state,
            trade_review=trade_review,
            audit_summary=audit_summary,
            failure_stage=failure_stage,
            skip_reason=skip_reason,
            flow_rejection_reasons=list(flow_rejection_reasons or []),
        )


def _snapshot_contract_error(snapshot: MarketStateSnapshot, candle: Candle) -> str | None:
    if snapshot.symbol != candle.symbol:
        return "MarketStateSnapshot.symbol must match processed Candle.symbol"
    if snapshot.base_timeframe != candle.timeframe:
        return "MarketStateSnapshot.base_timeframe must match processed Candle.timeframe"
    if snapshot.build_warnings:
        return "MarketStateSnapshot.build_warnings must be empty"
    return None


def _history_contract_error(history: tuple[Candle, ...], candle: Candle) -> str | None:
    previous_ts: datetime | None = None
    for prior in history:
        if not prior.is_closed:
            return "history contains non-closed Candle"
        if prior.symbol != candle.symbol:
            return "history Candle.symbol must match processed Candle.symbol"
        if prior.timeframe != candle.timeframe:
            return "history Candle.timeframe must match processed Candle.timeframe"
        if previous_ts is not None and prior.ts_utc < previous_ts:
            return "history candles must be sorted by ts_utc ascending"
        if prior.ts_utc >= candle.ts_utc:
            return "history candles must be older than processed Candle"
        previous_ts = prior.ts_utc
    return None


def _plan_contract_error(plan: TradingPlan, snapshot: MarketStateSnapshot) -> str | None:
    if plan.symbol != snapshot.symbol:
        return "TradingPlan.symbol must match MarketStateSnapshot.symbol"
    return None


def _flow_failure(flow_result: FlowResult) -> tuple[ReplayStage | None, str | None]:
    setup_decision = flow_result.setup_decision
    if setup_decision is None:
        return ReplayStage.SETUP, _skip_reason(ReplayStage.SETUP, "SetupDecision is required")
    if setup_decision.status != SetupDecisionStatus.CONFIRMED:
        return ReplayStage.SETUP, _skip_reason(
            ReplayStage.SETUP,
            _join_reasons(
                flow_result.rejection_reasons,
                fallback=f"SetupDecision.status is {setup_decision.status.value}",
            ),
        )
    if flow_result.trade_candidate is None:
        return ReplayStage.SETUP, _skip_reason(ReplayStage.SETUP, "TradeCandidate is required")

    risk_decision = flow_result.risk_decision
    if risk_decision is None:
        return ReplayStage.RISK, _skip_reason(ReplayStage.RISK, "RiskDecision is required")
    if risk_decision.status != RiskDecisionStatus.APPROVED:
        return ReplayStage.RISK, _skip_reason(
            ReplayStage.RISK,
            _join_reasons(
                [*risk_decision.rejection_reasons, *risk_decision.notes],
                fallback=f"RiskDecision.status is {risk_decision.status.value}",
            ),
        )

    order_intent = flow_result.order_intent
    if order_intent is None:
        return ReplayStage.ORDER, _skip_reason(ReplayStage.ORDER, "OrderIntent is required")
    if order_intent.status != OrderIntentStatus.READY:
        return ReplayStage.ORDER, _skip_reason(
            ReplayStage.ORDER,
            f"OrderIntent.status is {order_intent.status.value}",
        )
    return None, None


def _post_execution_failure(
    execution_report: ExecutionReport,
    position_state: PositionState,
) -> tuple[ReplayStage | None, str | None]:
    if execution_report.status not in {
        ExecutionReportStatus.FILLED,
        ExecutionReportStatus.PARTIALLY_FILLED,
    }:
        return ReplayStage.EXECUTION, _skip_reason(
            ReplayStage.EXECUTION,
            f"ExecutionReport.status is {execution_report.status.value}",
        )
    if position_state.status not in {
        PositionStatus.OPEN,
        PositionStatus.PARTIAL,
        PositionStatus.CLOSED,
    }:
        return ReplayStage.POSITION, _skip_reason(
            ReplayStage.POSITION,
            f"PositionState.status is {position_state.status.value}",
        )
    return None, None


def _skip_reason(stage: ReplayStage, reason: str) -> str:
    return f"[{stage.value}] {reason}"


def _join_reasons(reasons: Iterable[str], *, fallback: str) -> str:
    cleaned = [reason for reason in reasons if reason]
    if not cleaned:
        return fallback
    return "; ".join(cleaned)


__all__ = [
    "M1BarDrivenCandleResult",
    "M1BarDrivenReplayMetadata",
    "M1BarDrivenRunResult",
    "M1BarDrivenRunner",
    "PlanProvider",
    "SnapshotProvider",
    "TradingFlowRunner",
]
