"""Local offline smoke command for M1 entry setup runner wiring."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from ..core import SetupModel
from ..data_pipeline.models import Candle, CandleSeries
from ..entry_engine.models import TradeCandidate
from ..execution_engine.models import ExecutionReport
from ..market_state.models import MarketStateSnapshot
from ..order_engine.models import OrderIntent
from ..planning.models import TradingPlan
from ..risk_engine.models import RiskDecision
from ..setup_engine.models import SetupDecision
from ..trade_manager.models import PositionState, TradeReview
from .observability import ReplayStage
from .runner import M1BarDrivenCandleResult, M1BarDrivenReplayMetadata, M1BarDrivenRunner


class EntrySetup(StrEnum):
    """Entry setups supported by the local smoke command."""

    UNICORN = "unicorn"
    OTE = "ote"

    @property
    def setup_model(self) -> SetupModel:
        if self == EntrySetup.UNICORN:
            return SetupModel.UNICORN
        return SetupModel.OTE


class EntrySetupSmokeSummary(BaseModel):
    """Machine-readable summary for CLI and QA gates."""

    model_config = ConfigDict(frozen=True)

    setup: EntrySetup
    scenario_id: str
    replay_source_id: str
    replay_source_path: str
    symbol: str | None = None
    as_of: datetime | None = None
    failure_stage: str | None = None
    skip_reason: str | None = None
    setup_decision_status: str | None = None
    candidate_id: str | None = None
    risk_status: str | None = None
    order_status: str | None = None
    execution_status: str | None = None
    position_status: str | None = None
    review_id: str | None = None
    audit_stage_statuses: dict[str, str] = Field(default_factory=dict)
    audit_stage_subject_statuses: dict[str, str | None] = Field(default_factory=dict)
    flow_rejection_reasons: list[str] = Field(default_factory=list)


class _EntrySetupReplayFixture(Protocol):
    replay_source_id: str
    replay_scenario_id: str
    replay_source_path: Path
    candle_series: CandleSeries

    def build_snapshot(self) -> MarketStateSnapshot: ...

    def build_trading_plan(self, snapshot: MarketStateSnapshot) -> TradingPlan: ...


def run_entry_setup_smoke(setup: EntrySetup | str) -> EntrySetupSmokeSummary:
    """Run one repo-local fixture through the public M1 bar-driven runner."""

    setup_choice = EntrySetup(setup)
    fixture = _load_fixture(setup_choice)
    result = _run_fixture(fixture, setup_choice)
    return _build_summary(fixture, setup_choice, result)


def _load_fixture(setup: EntrySetup) -> _EntrySetupReplayFixture:
    try:
        from tests.fixtures.m1_ote_replay import m1_ote_bullish_replay_fixture
        from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "entry setup smoke requires repo-local tests.fixtures replay data"
        ) from exc

    if setup == EntrySetup.UNICORN:
        return m1_unicorn_bullish_replay_fixture()
    return m1_ote_bullish_replay_fixture()


def _run_fixture(
    fixture: _EntrySetupReplayFixture,
    setup: EntrySetup,
) -> M1BarDrivenCandleResult:
    snapshot = fixture.build_snapshot()
    final_candle = fixture.candle_series.candles[-1]

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        if candle.ts_utc != final_candle.ts_utc:
            return None
        return snapshot

    def plan_provider(current_snapshot: MarketStateSnapshot) -> TradingPlan:
        return fixture.build_trading_plan(current_snapshot)

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=plan_provider,
        replay_metadata=_metadata(fixture),
        setup_model=setup.setup_model,
    )
    run_result = runner.run(fixture.candle_series.candles)
    result = run_result.last_result
    if result is None:
        raise RuntimeError("entry setup smoke fixture did not produce replay results")
    return result


def _metadata(fixture: _EntrySetupReplayFixture) -> M1BarDrivenReplayMetadata:
    return M1BarDrivenReplayMetadata(
        replay_source_id=fixture.replay_source_id,
        replay_scenario_id=fixture.replay_scenario_id,
        replay_source_path=str(fixture.replay_source_path),
        candle_series_id=fixture.candle_series.id,
    )


def _build_summary(
    fixture: _EntrySetupReplayFixture,
    setup: EntrySetup,
    result: M1BarDrivenCandleResult,
) -> EntrySetupSmokeSummary:
    return EntrySetupSmokeSummary(
        setup=setup,
        scenario_id=fixture.replay_scenario_id,
        replay_source_id=fixture.replay_source_id,
        replay_source_path=str(fixture.replay_source_path),
        symbol=result.snapshot.symbol if result.snapshot is not None else result.processed_candle.symbol,
        as_of=result.snapshot.as_of if result.snapshot is not None else None,
        failure_stage=_stage(result.failure_stage),
        skip_reason=result.skip_reason,
        setup_decision_status=_status(result.setup_decision),
        candidate_id=_object_id(result.trade_candidate),
        risk_status=_status(result.risk_decision),
        order_status=_status(result.order_intent),
        execution_status=_status(result.execution_report),
        position_status=_status(result.position_state),
        review_id=_object_id(result.trade_review),
        audit_stage_statuses=result.audit_summary.stage_statuses(),
        audit_stage_subject_statuses={
            stage.stage.value: stage.subject_status for stage in result.audit_summary.stages
        },
        flow_rejection_reasons=list(result.flow_rejection_reasons),
    )


def _stage(stage: ReplayStage | None) -> str | None:
    if stage is None:
        return None
    return stage.value


def _status(
    value: SetupDecision
    | RiskDecision
    | OrderIntent
    | ExecutionReport
    | PositionState
    | None,
) -> str | None:
    if value is None:
        return None
    return value.status.value


def _object_id(value: TradeCandidate | TradeReview | None) -> str | None:
    if value is None:
        return None
    return str(value.id)


def _parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a local offline M1 entry setup smoke replay."
    )
    parser.add_argument(
        "--setup",
        choices=[setup.value for setup in EntrySetup],
        required=True,
        help="Entry setup fixture to run.",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Emit one-line JSON instead of pretty-printed JSON.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    summary = run_entry_setup_smoke(args.setup)
    json.dump(
        summary.model_dump(mode="json"),
        sys.stdout,
        indent=None if args.compact else 2,
        sort_keys=True,
    )
    sys.stdout.write("\n")
    return 0 if summary.failure_stage is None else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "EntrySetup",
    "EntrySetupSmokeSummary",
    "main",
    "run_entry_setup_smoke",
]
