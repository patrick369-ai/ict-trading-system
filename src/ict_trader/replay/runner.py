"""Bar-driven M1 replay runner built from public contracts."""

from __future__ import annotations

from collections.abc import AsyncIterable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..core import SetupModel
from ..data_pipeline.aggregator import bucket_start
from ..data_pipeline.models import Candle, Timeframe
from ..entry_engine.models import TradeCandidate
from ..execution_engine import (
    DeterministicPaperSimExecutor,
    ExecutionReport,
    OpenPositionView,
    PostFillBarStepMonitor,
)
from ..execution_engine.models import ExecutionReportStatus
from ..market_state.models import MarketStateSnapshot
from ..market_structure.models import EntityRef, EventFamily, EventStatus, MarketStructureEvent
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
    apply_execution_report_to_position_state,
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

    def __call__(self, snapshot: MarketStateSnapshot, /) -> TradingPlan | None: ...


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


class M1ClosedBarInput(BaseModel):
    """Pseudo-live closed-bar input envelope for one runner step."""

    model_config = ConfigDict(frozen=True)

    sequence: int = Field(ge=0)
    candle: Candle
    data_watermark: datetime
    as_of: datetime

    @field_validator("as_of", "data_watermark")
    @classmethod
    def _require_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("M1ClosedBarInput datetime fields must be timezone-aware")
        return value


class M1BarDrivenCandleResult(BaseModel):
    """Stable per-bar result envelope for M1 replay orchestration.

    ``execution_report`` is the entry-phase ``ExecutionReport`` produced by the
    paper-sim executor for this bar (or ``None`` when no entry fired).
    ``exit_execution_reports`` lists post-fill exit-phase reports produced by
    ``PostFillBarStepMonitor`` for this bar in priority order. ``position_state``
    is the terminal state for this bar after entry + any exit reports apply.
    ``post_fill_position_states`` is the ordered tuple of ``PositionState``
    snapshots for every position the monitor touched on this bar (including
    cross-bar ``open`` / ``partial`` positions opened on earlier bars).
    """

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
    exit_execution_reports: tuple[ExecutionReport, ...] = ()
    post_fill_position_states: tuple[PositionState, ...] = ()


class M1BarDrivenRunResult(BaseModel):
    """Result envelope for a finite bar-driven replay stream."""

    model_config = ConfigDict(frozen=True)

    results: tuple[M1BarDrivenCandleResult, ...]

    @property
    def last_result(self) -> M1BarDrivenCandleResult | None:
        if not self.results:
            return None
        return self.results[-1]


@dataclass
class _PseudoLiveRunState:
    closed_history: list[Candle] = field(default_factory=list)
    seen_keys: set[tuple[str, Timeframe, datetime]] = field(default_factory=set)
    expected_sequence: int = 0


@dataclass
class _ManagedPosition:
    """Cross-bar state for one ``open`` / ``partial`` position."""

    order_intent: OrderIntent
    risk_decision: RiskDecision
    position_state: PositionState
    entry_filled_quantity: Decimal
    exit_filled_total: Decimal = Decimal("0")
    tp1_partial_filled: bool = False


@dataclass
class _OpenPositionsState:
    """Cross-bar ``open`` / ``partial`` position registry consumed by the monitor."""

    by_order_intent_id: dict[UUID, _ManagedPosition] = field(default_factory=dict)


@dataclass
class _ProcessCandleContext:
    """Mutable accumulator for one ``process_candle`` invocation."""

    candle: Candle
    snapshot: MarketStateSnapshot | None = None
    plan: TradingPlan | None = None
    setup_decision: SetupDecision | None = None
    trade_candidate: TradeCandidate | None = None
    risk_decision: RiskDecision | None = None
    order_intent: OrderIntent | None = None
    execution_report: ExecutionReport | None = None
    position_state: PositionState | None = None
    trade_review: TradeReview | None = None
    failure_stage: ReplayStage | None = None
    skip_reason: str | None = None
    flow_rejection_reasons: list[str] = field(default_factory=list)
    exit_execution_reports: tuple[ExecutionReport, ...] = ()
    post_fill_position_states: tuple[PositionState, ...] = ()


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
    required_snapshot_timeframes: tuple[Timeframe, ...] = (Timeframe.M1,)
    flow_runner: TradingFlowRunner | None = None
    paper_executor: DeterministicPaperSimExecutor = field(
        default_factory=DeterministicPaperSimExecutor
    )
    post_fill_monitor: PostFillBarStepMonitor | None = None
    point_value: Decimal | None = None
    account_equity: Decimal | None = Decimal("100000")
    open_positions: int = 0
    current_daily_loss_pct: Decimal = Decimal("0")
    current_session: str | None = None

    def run(self, candles: Iterable[Candle]) -> M1BarDrivenRunResult:
        """Process a finite candle stream one bar at a time."""

        closed_history: list[Candle] = []
        positions_state = _OpenPositionsState()
        results: list[M1BarDrivenCandleResult] = []
        for candle in candles:
            result = self.process_candle(
                candle,
                history=tuple(closed_history),
                open_positions_state=positions_state,
            )
            results.append(result)
            if candle.is_closed and result.failure_stage != ReplayStage.DATA:
                closed_history.append(candle)
        return M1BarDrivenRunResult(results=tuple(results))

    def run_pseudo_live(self, steps: Iterable[M1ClosedBarInput]) -> M1BarDrivenRunResult:
        """Process explicit pseudo-live closed-bar steps without future leakage."""

        state = _PseudoLiveRunState()
        positions_state = _OpenPositionsState()
        results: list[M1BarDrivenCandleResult] = []
        for step in steps:
            results.append(
                self._process_pseudo_live_step(step, state, positions_state)
            )
        return M1BarDrivenRunResult(results=tuple(results))

    async def run_pseudo_live_async(
        self,
        steps: AsyncIterable[M1ClosedBarInput],
    ) -> M1BarDrivenRunResult:
        """Async variant of ``run_pseudo_live`` for recorded-live style feeds."""

        state = _PseudoLiveRunState()
        positions_state = _OpenPositionsState()
        results: list[M1BarDrivenCandleResult] = []
        async for step in steps:
            results.append(
                self._process_pseudo_live_step(step, state, positions_state)
            )
        return M1BarDrivenRunResult(results=tuple(results))

    def _process_pseudo_live_step(
        self,
        step: M1ClosedBarInput,
        state: _PseudoLiveRunState,
        open_positions_state: _OpenPositionsState | None = None,
    ) -> M1BarDrivenCandleResult:
        step_error = _closed_bar_input_contract_error(step, state.expected_sequence)
        if step_error is not None:
            return self._build_result(
                candle=step.candle,
                failure_stage=ReplayStage.DATA,
                skip_reason=_skip_reason(ReplayStage.DATA, step_error),
            )

        key = _candle_key(step.candle)
        if key in state.seen_keys:
            return self._build_result(
                candle=step.candle,
                failure_stage=ReplayStage.DATA,
                skip_reason=_skip_reason(
                    ReplayStage.DATA,
                    ("duplicate closed Candle timestamp " f"{step.candle.ts_utc.isoformat()}"),
                ),
            )

        result = self.process_candle(
            step.candle,
            history=tuple(state.closed_history),
            expected_data_watermark=step.data_watermark,
            expected_as_of=step.as_of,
            open_positions_state=open_positions_state,
        )
        if step.candle.is_closed and result.failure_stage != ReplayStage.DATA:
            state.closed_history.append(step.candle)
            state.seen_keys.add(key)
            state.expected_sequence += 1
        return result

    def process_candle(
        self,
        candle: Candle,
        *,
        history: tuple[Candle, ...] = (),
        expected_data_watermark: datetime | None = None,
        expected_as_of: datetime | None = None,
        open_positions_state: _OpenPositionsState | None = None,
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
        ctx = _ProcessCandleContext(candle=candle)
        try:
            ctx.snapshot = self.snapshot_provider(candle, closed_candles)
        except Exception as exc:  # pragma: no cover - defensive fail-closed guard
            ctx.failure_stage = ReplayStage.SNAPSHOT
            ctx.skip_reason = _skip_reason(
                ReplayStage.SNAPSHOT,
                f"snapshot provider raised {exc.__class__.__name__}: {exc}",
            )
            return self._finalize(ctx, open_positions_state)
        if ctx.snapshot is None:
            ctx.failure_stage = ReplayStage.SNAPSHOT
            ctx.skip_reason = _skip_reason(
                ReplayStage.SNAPSHOT, "snapshot provider returned None"
            )
            return self._finalize(ctx, open_positions_state)

        snapshot_error = _snapshot_contract_error(
            ctx.snapshot,
            candle,
            required_timeframes=self.required_snapshot_timeframes,
            expected_data_watermark=expected_data_watermark,
            expected_as_of=expected_as_of,
        )
        if snapshot_error is not None:
            ctx.failure_stage = ReplayStage.SNAPSHOT
            ctx.skip_reason = _skip_reason(ReplayStage.SNAPSHOT, snapshot_error)
            return self._finalize(ctx, open_positions_state)

        try:
            ctx.plan = self.plan_provider(ctx.snapshot)
        except Exception as exc:  # pragma: no cover - defensive fail-closed guard
            ctx.failure_stage = ReplayStage.PLAN
            ctx.skip_reason = _skip_reason(
                ReplayStage.PLAN,
                f"plan provider raised {exc.__class__.__name__}: {exc}",
            )
            return self._finalize(ctx, open_positions_state)
        if ctx.plan is None:
            ctx.failure_stage = ReplayStage.PLAN
            ctx.skip_reason = _skip_reason(ReplayStage.PLAN, "TradingPlan is required")
            ctx.flow_rejection_reasons = ["TradingPlan is required"]
            return self._finalize(ctx, open_positions_state)

        plan_error = _plan_contract_error(ctx.plan, ctx.snapshot)
        if plan_error is not None:
            ctx.failure_stage = ReplayStage.PLAN
            ctx.skip_reason = _skip_reason(ReplayStage.PLAN, plan_error)
            return self._finalize(ctx, open_positions_state)

        try:
            flow_result = self._run_flow(ctx.snapshot, ctx.plan)
        except Exception as exc:  # pragma: no cover - defensive fail-closed guard
            ctx.failure_stage = ReplayStage.SETUP
            ctx.skip_reason = _skip_reason(
                ReplayStage.SETUP,
                f"trading flow raised {exc.__class__.__name__}: {exc}",
            )
            return self._finalize(ctx, open_positions_state)

        ctx.setup_decision = flow_result.setup_decision
        ctx.trade_candidate = flow_result.trade_candidate
        ctx.risk_decision = flow_result.risk_decision
        ctx.order_intent = flow_result.order_intent
        ctx.flow_rejection_reasons = list(flow_result.rejection_reasons)

        failure_stage, skip_reason = _flow_failure(flow_result)
        if failure_stage == ReplayStage.SETUP:
            ctx.failure_stage = failure_stage
            ctx.skip_reason = skip_reason
            return self._finalize(ctx, open_positions_state)

        if flow_result.order_intent is None or flow_result.risk_decision is None:
            ctx.failure_stage = failure_stage or ReplayStage.ORDER
            ctx.skip_reason = skip_reason or _skip_reason(
                ReplayStage.ORDER,
                "OrderIntent and RiskDecision are required",
            )
            return self._finalize(ctx, open_positions_state)

        try:
            ctx.execution_report = self.paper_executor.execute(
                flow_result.order_intent,
                flow_result.risk_decision,
                candles=closed_candles,
                reported_at=ctx.snapshot.as_of,
            )
        except Exception as exc:  # pragma: no cover - defensive fail-closed guard
            ctx.failure_stage = ReplayStage.EXECUTION
            ctx.skip_reason = _skip_reason(
                ReplayStage.EXECUTION,
                f"paper-sim raised {exc.__class__.__name__}: {exc}",
            )
            return self._finalize(ctx, open_positions_state)

        try:
            ctx.position_state = build_position_state_from_execution_report(
                flow_result.order_intent,
                flow_result.risk_decision,
                ctx.execution_report,
            )
        except Exception as exc:  # pragma: no cover - defensive fail-closed guard
            ctx.failure_stage = ReplayStage.POSITION
            ctx.skip_reason = _skip_reason(
                ReplayStage.POSITION,
                f"position lifecycle raised {exc.__class__.__name__}: {exc}",
            )
            return self._finalize(ctx, open_positions_state)

        if failure_stage is None:
            failure_stage, skip_reason = _post_execution_failure(
                ctx.execution_report,
                ctx.position_state,
            )
        ctx.failure_stage = failure_stage
        ctx.skip_reason = skip_reason

        if (
            flow_result.setup_decision is not None
            and flow_result.trade_candidate is not None
            and ctx.position_state is not None
        ):
            try:
                ctx.trade_review = build_trade_review_skeleton(
                    ctx.plan,
                    flow_result.setup_decision,
                    flow_result.trade_candidate,
                    flow_result.risk_decision,
                    flow_result.order_intent,
                    ctx.position_state,
                    reviewed_at=ctx.snapshot.as_of + timedelta(minutes=1),
                    execution_notes=[
                        f"paper_sim_execution_report:{ctx.execution_report.id}"
                    ],
                    risk_notes=[
                        *flow_result.risk_decision.rejection_reasons,
                        *flow_result.risk_decision.notes,
                    ],
                )
            except Exception as exc:  # pragma: no cover - defensive fail-closed guard
                ctx.failure_stage = ReplayStage.REVIEW
                ctx.skip_reason = _skip_reason(
                    ReplayStage.REVIEW,
                    f"trade review raised {exc.__class__.__name__}: {exc}",
                )
                return self._finalize(ctx, open_positions_state)

        return self._finalize(ctx, open_positions_state)

    def _finalize(
        self,
        ctx: _ProcessCandleContext,
        open_positions_state: _OpenPositionsState | None,
    ) -> M1BarDrivenCandleResult:
        if open_positions_state is not None and self.post_fill_monitor is not None:
            try:
                (
                    final_position_state,
                    exit_reports,
                    post_fill_states,
                ) = self._apply_post_fill_monitor(
                    bar=ctx.candle,
                    open_positions_state=open_positions_state,
                    entry_position_state=ctx.position_state,
                    entry_order_intent=ctx.order_intent,
                    entry_risk_decision=ctx.risk_decision,
                    entry_execution_report=ctx.execution_report,
                )
                ctx.position_state = final_position_state
                ctx.exit_execution_reports = exit_reports
                ctx.post_fill_position_states = post_fill_states
            except Exception as exc:  # pragma: no cover - defensive fail-closed guard
                ctx.failure_stage = ReplayStage.POSITION
                ctx.skip_reason = _skip_reason(
                    ReplayStage.POSITION,
                    f"post-fill monitor raised {exc.__class__.__name__}: {exc}",
                )

        return self._build_result(
            candle=ctx.candle,
            snapshot=ctx.snapshot,
            plan=ctx.plan,
            setup_decision=ctx.setup_decision,
            trade_candidate=ctx.trade_candidate,
            risk_decision=ctx.risk_decision,
            order_intent=ctx.order_intent,
            execution_report=ctx.execution_report,
            position_state=ctx.position_state,
            trade_review=ctx.trade_review,
            failure_stage=ctx.failure_stage,
            skip_reason=ctx.skip_reason,
            flow_rejection_reasons=ctx.flow_rejection_reasons,
            exit_execution_reports=ctx.exit_execution_reports,
            post_fill_position_states=ctx.post_fill_position_states,
        )

    def _apply_post_fill_monitor(
        self,
        *,
        bar: Candle,
        open_positions_state: _OpenPositionsState,
        entry_position_state: PositionState | None,
        entry_order_intent: OrderIntent | None,
        entry_risk_decision: RiskDecision | None,
        entry_execution_report: ExecutionReport | None,
    ) -> tuple[
        PositionState | None,
        tuple[ExecutionReport, ...],
        tuple[PositionState, ...],
    ]:
        if self.post_fill_monitor is None:
            return entry_position_state, (), ()

        # Register the entry position (if any) into cross-bar state. Only
        # OPEN / PARTIAL positions enter the monitor; CLOSED / INVALIDATED /
        # CANCELLED stay out.
        entry_filled_qty = _entry_filled_quantity_from_report(entry_execution_report)
        if (
            entry_position_state is not None
            and entry_order_intent is not None
            and entry_risk_decision is not None
            and entry_filled_qty is not None
            and entry_position_state.status in {PositionStatus.OPEN, PositionStatus.PARTIAL}
        ):
            open_positions_state.by_order_intent_id[entry_order_intent.id] = _ManagedPosition(
                order_intent=entry_order_intent,
                risk_decision=entry_risk_decision,
                position_state=entry_position_state,
                entry_filled_quantity=entry_filled_qty,
                exit_filled_total=Decimal("0"),
                tp1_partial_filled=False,
            )

        active_managed: list[_ManagedPosition] = [
            managed
            for managed in open_positions_state.by_order_intent_id.values()
            if managed.position_state.status
            in {PositionStatus.OPEN, PositionStatus.PARTIAL}
        ]
        if not active_managed:
            return entry_position_state, (), ()

        views = [
            OpenPositionView(
                order_intent=managed.order_intent,
                risk_decision=managed.risk_decision,
                position_state=managed.position_state,
                entry_filled_quantity=managed.entry_filled_quantity,
                exit_filled_total=managed.exit_filled_total,
                tp1_partial_filled=managed.tp1_partial_filled,
                trailing_active=False,
            )
            for managed in active_managed
        ]

        exit_reports = tuple(
            self.post_fill_monitor.evaluate(bar, views, raw_ref=None)
        )

        # Apply each exit report to the corresponding managed position.
        for exit_report in exit_reports:
            managed = open_positions_state.by_order_intent_id[exit_report.order_intent_id]
            updated = apply_execution_report_to_position_state(
                managed.position_state,
                managed.order_intent,
                managed.risk_decision,
                exit_report,
                point_value=self.point_value,
                prior_exit_filled_quantity=managed.exit_filled_total,
            )
            assert exit_report.filled_quantity is not None  # guarded by ExecutionReport validator
            managed.position_state = updated
            managed.exit_filled_total = managed.exit_filled_total + exit_report.filled_quantity
            if exit_report.exit_reason is not None and str(exit_report.exit_reason) == "tp1_hit":
                managed.tp1_partial_filled = True

        # Compute the bar's terminal state for the entry position (if any).
        terminal_state = entry_position_state
        if entry_order_intent is not None:
            managed_entry = open_positions_state.by_order_intent_id.get(
                entry_order_intent.id
            )
            if managed_entry is not None:
                terminal_state = managed_entry.position_state

        post_fill_states = tuple(
            open_positions_state.by_order_intent_id[exit_report.order_intent_id].position_state
            for exit_report in exit_reports
        )
        return terminal_state, exit_reports, post_fill_states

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
        exit_execution_reports: tuple[ExecutionReport, ...] = (),
        post_fill_position_states: tuple[PositionState, ...] = (),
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
            exit_execution_reports=exit_execution_reports,
            post_fill_position_states=post_fill_position_states,
        )


def _entry_filled_quantity_from_report(
    execution_report: ExecutionReport | None,
) -> Decimal | None:
    if execution_report is None:
        return None
    if execution_report.status not in {
        ExecutionReportStatus.FILLED,
        ExecutionReportStatus.PARTIALLY_FILLED,
    }:
        return None
    return execution_report.filled_quantity


def _snapshot_contract_error(
    snapshot: MarketStateSnapshot,
    candle: Candle,
    *,
    required_timeframes: tuple[Timeframe, ...],
    expected_data_watermark: datetime | None,
    expected_as_of: datetime | None,
) -> str | None:
    if snapshot.symbol != candle.symbol:
        return "MarketStateSnapshot.symbol must match processed Candle.symbol"
    if snapshot.base_timeframe != candle.timeframe:
        return "MarketStateSnapshot.base_timeframe must match processed Candle.timeframe"
    if expected_data_watermark is not None and snapshot.data_watermark != expected_data_watermark:
        return (
            "MarketStateSnapshot.data_watermark must equal current closed-bar "
            f"watermark {expected_data_watermark.isoformat()}"
        )
    if expected_as_of is not None and snapshot.as_of < expected_as_of:
        return (
            "MarketStateSnapshot.as_of must be at or after processed Candle close "
            f"{expected_as_of.isoformat()}"
        )
    if snapshot.data_watermark > snapshot.as_of:
        return "MarketStateSnapshot.data_watermark cannot be later than MarketStateSnapshot.as_of"
    if snapshot.build_warnings:
        return "MarketStateSnapshot.build_warnings must be empty"
    for timeframe in _unique_timeframes(required_timeframes):
        timeframe_error = _required_timeframe_error(snapshot, candle, timeframe)
        if timeframe_error is not None:
            return timeframe_error
    return None


def _history_contract_error(history: tuple[Candle, ...], candle: Candle) -> str | None:
    previous_ts: datetime | None = None
    seen_history: set[datetime] = set()
    for prior in history:
        if not prior.is_closed:
            return "history contains non-closed Candle"
        if prior.symbol != candle.symbol:
            return "history Candle.symbol must match processed Candle.symbol"
        if prior.timeframe != candle.timeframe:
            return "history Candle.timeframe must match processed Candle.timeframe"
        if prior.ts_utc in seen_history:
            return f"history has duplicate Candle timestamp {prior.ts_utc.isoformat()}"
        if previous_ts is not None and prior.ts_utc < previous_ts:
            return "history candles must be sorted by ts_utc ascending"
        if prior.ts_utc >= candle.ts_utc:
            return "history candles must be older than processed Candle"
        seen_history.add(prior.ts_utc)
        previous_ts = prior.ts_utc
    return None


def _plan_contract_error(plan: TradingPlan, snapshot: MarketStateSnapshot) -> str | None:
    if plan.symbol != snapshot.symbol:
        return "TradingPlan.symbol must match MarketStateSnapshot.symbol"
    if not plan.allowed_directions:
        return "TradingPlan.allowed_directions is required"
    if plan.no_trade_conditions:
        return "TradingPlan.no_trade_conditions must be empty"
    dol_error = _plan_draw_on_liquidity_error(plan, snapshot)
    if dol_error is not None:
        return dol_error
    return None


def _required_timeframe_error(
    snapshot: MarketStateSnapshot,
    candle: Candle,
    timeframe: Timeframe,
) -> str | None:
    candles = snapshot.recent_candles.get(timeframe)
    if not candles:
        return f"MarketStateSnapshot.recent_candles missing required timeframe {timeframe.value}"

    state = snapshot.timeframe_states.get(timeframe)
    if state is None:
        return f"MarketStateSnapshot.timeframe_states missing required timeframe {timeframe.value}"
    if state.timeframe != timeframe:
        return f"TimeframeState.timeframe must be {timeframe.value}"

    previous_ts: datetime | None = None
    seen_ts: set[datetime] = set()
    for recent in candles:
        if recent.symbol != snapshot.symbol:
            return (
                f"MarketStateSnapshot.recent_candles[{timeframe.value}].symbol "
                "must match snapshot.symbol"
            )
        if recent.timeframe != timeframe:
            return (
                f"MarketStateSnapshot.recent_candles[{timeframe.value}] "
                f"must contain {timeframe.value} candles"
            )
        if not recent.is_closed:
            return f"MarketStateSnapshot.recent_candles[{timeframe.value}] contains open Candle"
        if recent.ts_utc in seen_ts:
            return (
                f"MarketStateSnapshot.recent_candles[{timeframe.value}] "
                f"has duplicate timestamp {recent.ts_utc.isoformat()}"
            )
        if previous_ts is not None and recent.ts_utc < previous_ts:
            return f"MarketStateSnapshot.recent_candles[{timeframe.value}] must be sorted"
        if _candle_close_at(recent) > snapshot.as_of:
            return (
                f"MarketStateSnapshot.recent_candles[{timeframe.value}] leaks future "
                f"bucket ending {_candle_close_at(recent).isoformat()}"
            )
        seen_ts.add(recent.ts_utc)
        previous_ts = recent.ts_utc

    latest = max(candles, key=lambda recent: recent.ts_utc)
    if state.last_closed_candle_at != latest.ts_utc:
        return (
            "TimeframeState.last_closed_candle_at must align latest "
            f"recent_candles[{timeframe.value}]"
        )

    latest_closed_at = _candle_close_at(latest)
    current_bucket_start = bucket_start(_candle_close_at(candle), timeframe)
    if latest_closed_at < current_bucket_start:
        return (
            f"MarketStateSnapshot.recent_candles[{timeframe.value}] is stale: "
            f"latest bucket ended {latest_closed_at.isoformat()} before "
            f"current {timeframe.value} bucket {current_bucket_start.isoformat()}"
        )
    return None


def _plan_draw_on_liquidity_error(
    plan: TradingPlan,
    snapshot: MarketStateSnapshot,
) -> str | None:
    target = plan.draw_on_liquidity
    if target is None:
        return "TradingPlan.draw_on_liquidity is required"

    event: MarketStructureEvent | None
    if isinstance(target, EntityRef):
        event = snapshot.resolve_ref(target)
        if event is None:
            return "TradingPlan.draw_on_liquidity EntityRef cannot be resolved in snapshot"
    else:
        event = _resolve_plan_decimal_target(snapshot, target)
        if event is None:
            return (
                "TradingPlan.draw_on_liquidity Decimal cannot be traced to "
                "snapshot liquidity/key_level"
            )

    if event.status != EventStatus.CONFIRMED:
        return "TradingPlan.draw_on_liquidity must reference confirmed liquidity/key_level"
    if event.family not in {EventFamily.LIQUIDITY, EventFamily.KEY_LEVEL}:
        return "TradingPlan.draw_on_liquidity must reference liquidity/key_level"
    if event.direction is not None and event.direction not in plan.allowed_directions:
        return "TradingPlan.draw_on_liquidity direction conflicts with allowed_directions"
    return None


def _resolve_plan_decimal_target(
    snapshot: MarketStateSnapshot,
    target: Decimal,
) -> MarketStructureEvent | None:
    matches = [
        event
        for event in [*snapshot.active_events, *snapshot.recent_events]
        if event.family in {EventFamily.LIQUIDITY, EventFamily.KEY_LEVEL}
        and _event_has_price(event, target)
    ]
    if not matches:
        return None
    return max(matches, key=lambda event: event.confirmed_at or event.formed_at)


def _event_has_price(event: MarketStructureEvent, target: Decimal) -> bool:
    if event.price_level == target:
        return True
    zone = event.price_zone
    return zone is not None and target in {zone.top, zone.bottom, zone.ce}


def _candle_close_at(candle: Candle) -> datetime:
    return candle.ts_utc + timedelta(seconds=candle.timeframe.seconds())


def _candle_key(candle: Candle) -> tuple[str, Timeframe, datetime]:
    return (candle.symbol, candle.timeframe, candle.ts_utc)


def _closed_bar_input_contract_error(
    step: M1ClosedBarInput,
    expected_sequence: int,
) -> str | None:
    if step.sequence < expected_sequence:
        return (
            "closed-bar input sequence is stale or duplicate: "
            f"expected {expected_sequence}, got {step.sequence}"
        )
    if step.sequence > expected_sequence:
        return (
            "closed-bar input sequence must advance by one: "
            f"expected {expected_sequence}, got {step.sequence}"
        )
    if step.data_watermark != step.candle.ts_utc:
        return (
            "closed-bar input data_watermark must equal Candle.ts_utc "
            f"{step.candle.ts_utc.isoformat()}"
        )
    close_at = _candle_close_at(step.candle)
    if step.as_of < close_at:
        return "closed-bar input as_of must be at or after Candle close " f"{close_at.isoformat()}"
    return None


def _unique_timeframes(timeframes: Iterable[Timeframe]) -> tuple[Timeframe, ...]:
    out: list[Timeframe] = []
    seen: set[Timeframe] = set()
    for timeframe in timeframes:
        if timeframe in seen:
            continue
        out.append(timeframe)
        seen.add(timeframe)
    return tuple(out)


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
    "M1ClosedBarInput",
    "M1BarDrivenReplayMetadata",
    "M1BarDrivenRunResult",
    "M1BarDrivenRunner",
    "PlanProvider",
    "SnapshotProvider",
    "TradingFlowRunner",
]
