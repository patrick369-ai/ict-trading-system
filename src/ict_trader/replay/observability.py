"""Stable replay audit summaries for M1 acceptance observability."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..core import SetupModel
from ..entry_engine.models import TradeCandidate
from ..execution_engine.models import ExecutionReport
from ..market_state.models import MarketStateSnapshot
from ..market_structure.models import EntityRef
from ..order_engine.models import OrderIntent
from ..planning.models import TradingPlan
from ..risk_engine.models import RiskDecision
from ..setup_engine.models import SetupDecision
from ..trade_manager.models import PositionState, TradeReview


class ReplayStage(StrEnum):
    """M1 replay stages used by acceptance failure prefixes."""

    DATA = "data"
    SNAPSHOT = "snapshot"
    PLAN = "plan"
    SETUP = "setup"
    RISK = "risk"
    ORDER = "order"
    EXECUTION = "execution"
    POSITION = "position"
    REVIEW = "review"


class ReplayStageStatus(StrEnum):
    """Machine-checkable status for one replay stage summary."""

    PASS = "pass"
    FAIL = "fail"
    MISSING = "missing"
    NOT_APPLICABLE = "not_applicable"


class ReplayStageSummary(BaseModel):
    """Compact stage-level trace used by QA gates and issue review."""

    model_config = ConfigDict(frozen=True)

    stage: ReplayStage
    status: ReplayStageStatus
    subject_id: str | None = None
    subject_status: str | None = None
    trace_ids: dict[str, str] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)

    @field_validator("subject_id", "subject_status")
    @classmethod
    def _strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class ReplayAuditSummary(BaseModel):
    """Deterministic replay trace surface for acceptance and review."""

    model_config = ConfigDict(frozen=True)

    replay_source_id: str
    replay_scenario_id: str
    replay_source_path: str
    setup_model: str
    symbol: str | None = None
    as_of: datetime | None = None
    stages: tuple[ReplayStageSummary, ...]

    @model_validator(mode="after")
    def _require_unique_stages(self) -> ReplayAuditSummary:
        seen: set[ReplayStage] = set()
        duplicates: list[str] = []
        for summary in self.stages:
            if summary.stage in seen:
                duplicates.append(summary.stage.value)
            seen.add(summary.stage)
        if duplicates:
            raise ValueError(f"ReplayAuditSummary has duplicate stages: {duplicates}")
        return self

    def stage(self, stage: ReplayStage | str) -> ReplayStageSummary:
        """Return one stage summary by enum or prefix string."""

        wanted = ReplayStage(stage)
        for summary in self.stages:
            if summary.stage == wanted:
                return summary
        raise KeyError(wanted.value)

    def stage_statuses(self) -> dict[str, str]:
        """Return a stable stage -> status map for assertions and issue comments."""

        return {summary.stage.value: summary.status.value for summary in self.stages}


def build_replay_audit_summary(
    *,
    replay_source_id: str,
    replay_scenario_id: str,
    replay_source_path: str | Path,
    setup_model: SetupModel | str,
    candle_series_id: object | None = None,
    snapshot: MarketStateSnapshot | None = None,
    plan: TradingPlan | None = None,
    setup_decision: SetupDecision | None = None,
    trade_candidate: TradeCandidate | None = None,
    risk_decision: RiskDecision | None = None,
    order_intent: OrderIntent | None = None,
    execution_report: ExecutionReport | None = None,
    position_state: PositionState | None = None,
    trade_review: TradeReview | None = None,
) -> ReplayAuditSummary:
    """Build a deterministic audit summary without changing trading semantics."""

    setup_name = setup_model.value if isinstance(setup_model, SetupModel) else setup_model
    stages = (
        _data_stage(
            replay_source_id=replay_source_id,
            replay_scenario_id=replay_scenario_id,
            candle_series_id=candle_series_id,
        ),
        _snapshot_stage(snapshot),
        _plan_stage(plan),
        _setup_stage(setup_decision, trade_candidate),
        _risk_stage(risk_decision),
        _order_stage(order_intent),
        _execution_stage(execution_report),
        _position_stage(position_state),
        _review_stage(trade_review),
    )
    return ReplayAuditSummary(
        replay_source_id=replay_source_id,
        replay_scenario_id=replay_scenario_id,
        replay_source_path=str(replay_source_path),
        setup_model=setup_name,
        symbol=snapshot.symbol if snapshot is not None else None,
        as_of=snapshot.as_of if snapshot is not None else None,
        stages=stages,
    )


def _data_stage(
    *,
    replay_source_id: str,
    replay_scenario_id: str,
    candle_series_id: object | None,
) -> ReplayStageSummary:
    missing = [
        name
        for name, value in {
            "replay_source_id": replay_source_id,
            "replay_scenario_id": replay_scenario_id,
        }.items()
        if not value
    ]
    trace_ids = {
        "replay_source_id": replay_source_id,
        "replay_scenario_id": replay_scenario_id,
    }
    _put_if_present(trace_ids, "candle_series_id", candle_series_id)
    return ReplayStageSummary(
        stage=ReplayStage.DATA,
        status=ReplayStageStatus.FAIL if missing else ReplayStageStatus.PASS,
        subject_id=replay_scenario_id,
        subject_status="fixture",
        trace_ids=trace_ids,
        notes=[f"missing {name}" for name in missing],
    )


def _snapshot_stage(snapshot: MarketStateSnapshot | None) -> ReplayStageSummary:
    if snapshot is None:
        return _missing_stage(ReplayStage.SNAPSHOT)
    return ReplayStageSummary(
        stage=ReplayStage.SNAPSHOT,
        status=ReplayStageStatus.FAIL if snapshot.build_warnings else ReplayStageStatus.PASS,
        subject_id=str(snapshot.id),
        subject_status="build_warnings"
        if snapshot.build_warnings
        else "ready",
        trace_ids={
            "snapshot_id": str(snapshot.id),
            "data_watermark": snapshot.data_watermark.isoformat(),
            "base_timeframe": snapshot.base_timeframe.value,
        },
        notes=list(snapshot.build_warnings),
    )


def _plan_stage(plan: TradingPlan | None) -> ReplayStageSummary:
    if plan is None:
        return _missing_stage(ReplayStage.PLAN)
    trace_ids = {
        "plan_id": str(plan.id),
        "allowed_setups": ",".join(setup.value for setup in plan.allowed_setups),
        "allowed_directions": ",".join(direction.value for direction in plan.allowed_directions),
    }
    if isinstance(plan.draw_on_liquidity, EntityRef):
        trace_ids["draw_on_liquidity_ref"] = _ref_id(plan.draw_on_liquidity)
    elif plan.draw_on_liquidity is not None:
        trace_ids["draw_on_liquidity_price"] = str(plan.draw_on_liquidity)
    return ReplayStageSummary(
        stage=ReplayStage.PLAN,
        status=ReplayStageStatus.PASS,
        subject_id=str(plan.id),
        subject_status="ready",
        trace_ids=trace_ids,
        notes=list(plan.no_trade_conditions),
    )


def _setup_stage(
    setup_decision: SetupDecision | None,
    trade_candidate: TradeCandidate | None,
) -> ReplayStageSummary:
    if setup_decision is None:
        return _missing_stage(ReplayStage.SETUP)
    trace_ids = {
        "setup_decision_id": str(setup_decision.id),
        "snapshot_id": str(setup_decision.snapshot_id),
        "plan_id": str(setup_decision.plan_id),
        "evidence_refs": ",".join(_ref_id(ref) for ref in setup_decision.evidence),
    }
    _put_if_present(trace_ids, "candidate_id", _object_id(trade_candidate))
    return ReplayStageSummary(
        stage=ReplayStage.SETUP,
        status=ReplayStageStatus.PASS,
        subject_id=str(setup_decision.id),
        subject_status=setup_decision.status.value,
        trace_ids=trace_ids,
        notes=[*setup_decision.missing_requirements, *setup_decision.invalidation],
    )


def _risk_stage(risk_decision: RiskDecision | None) -> ReplayStageSummary:
    if risk_decision is None:
        return _missing_stage(ReplayStage.RISK)
    return ReplayStageSummary(
        stage=ReplayStage.RISK,
        status=ReplayStageStatus.PASS,
        subject_id=str(risk_decision.id),
        subject_status=risk_decision.status.value,
        trace_ids={
            "risk_decision_id": str(risk_decision.id),
            "candidate_id": str(risk_decision.candidate_id),
        },
        notes=[*risk_decision.rejection_reasons, *risk_decision.notes],
    )


def _order_stage(order_intent: OrderIntent | None) -> ReplayStageSummary:
    if order_intent is None:
        return _missing_stage(ReplayStage.ORDER)
    return ReplayStageSummary(
        stage=ReplayStage.ORDER,
        status=ReplayStageStatus.PASS,
        subject_id=str(order_intent.id),
        subject_status=order_intent.status.value,
        trace_ids={
            "order_intent_id": str(order_intent.id),
            "candidate_id": str(order_intent.candidate_id),
            "risk_decision_id": str(order_intent.risk_decision_id),
        },
    )


def _execution_stage(execution_report: ExecutionReport | None) -> ReplayStageSummary:
    if execution_report is None:
        return ReplayStageSummary(
            stage=ReplayStage.EXECUTION,
            status=ReplayStageStatus.NOT_APPLICABLE,
            subject_status="not_run",
            notes=["execution_report not produced for this replay path"],
        )
    trace_ids = {
        "execution_report_id": str(execution_report.id),
        "order_intent_id": str(execution_report.order_intent_id),
        "source": execution_report.source.value,
    }
    if execution_report.raw_ref is not None:
        trace_ids["raw_ref"] = _ref_id(execution_report.raw_ref)
    return ReplayStageSummary(
        stage=ReplayStage.EXECUTION,
        status=ReplayStageStatus.PASS,
        subject_id=str(execution_report.id),
        subject_status=execution_report.status.value,
        trace_ids=trace_ids,
        notes=list(execution_report.rejection_reasons),
    )


def _position_stage(position_state: PositionState | None) -> ReplayStageSummary:
    if position_state is None:
        return _missing_stage(ReplayStage.POSITION)
    return ReplayStageSummary(
        stage=ReplayStage.POSITION,
        status=ReplayStageStatus.PASS,
        subject_id=str(position_state.id),
        subject_status=position_state.status.value,
        trace_ids={
            "position_state_id": str(position_state.id),
            "order_intent_id": str(position_state.order_intent_id),
            "lifecycle_events": ",".join(_ref_id(ref) for ref in position_state.lifecycle_events),
        },
    )


def _review_stage(trade_review: TradeReview | None) -> ReplayStageSummary:
    if trade_review is None:
        return _missing_stage(ReplayStage.REVIEW)
    return ReplayStageSummary(
        stage=ReplayStage.REVIEW,
        status=ReplayStageStatus.PASS,
        subject_id=str(trade_review.id),
        subject_status=trade_review.plan_adherence,
        trace_ids={
            "trade_review_id": str(trade_review.id),
            "position_state_id": str(trade_review.position_state_id),
            "plan_id": str(trade_review.plan_id),
            "setup_decision_id": str(trade_review.setup_decision_id),
            "candidate_id": str(trade_review.candidate_id),
            "risk_decision_id": str(trade_review.risk_decision_id),
            "order_intent_id": str(trade_review.order_intent_id),
        },
        notes=[*trade_review.execution_notes, *trade_review.risk_notes],
    )


def _missing_stage(stage: ReplayStage) -> ReplayStageSummary:
    return ReplayStageSummary(stage=stage, status=ReplayStageStatus.MISSING)


def _put_if_present(target: dict[str, str], key: str, value: object | None) -> None:
    if value is not None:
        target[key] = str(value)


def _object_id(value: Any | None) -> str | None:
    if value is None:
        return None
    object_id = getattr(value, "id", None)
    if object_id is None:
        return None
    return str(object_id)


def _ref_id(ref: EntityRef) -> str:
    return f"{ref.context}:{ref.kind}:{ref.id}"


__all__ = [
    "ReplayAuditSummary",
    "ReplayStage",
    "ReplayStageStatus",
    "ReplayStageSummary",
    "build_replay_audit_summary",
]
