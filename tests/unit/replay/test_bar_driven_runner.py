"""Runner-focused tests for the M1 bar-driven replay entrypoint."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from datetime import datetime, timedelta
from decimal import Decimal
from typing import cast
from uuid import uuid4

import pytest

import ict_trader.replay.runner as runner_module
from ict_trader.core import SetupModel
from ict_trader.data_pipeline import (
    ClosedBarSourceError,
    ClosedBarSourceStep,
    ClosedBarSourceStream,
    async_iter_closed_bar_source_steps_from_candles,
    iter_closed_bar_source_steps_from_candles,
)
from ict_trader.data_pipeline.models import Candle, CandleSeries, Timeframe
from ict_trader.execution_engine import DeterministicPaperSimExecutor, ExecutionReport
from ict_trader.execution_engine.models import ExecutionReportStatus
from ict_trader.market_state import build_detector_backed_snapshot, build_market_state_snapshot
from ict_trader.market_state.models import MarketStateSnapshot
from ict_trader.market_structure import Direction, EntityRef, EventFamily, EventStatus
from ict_trader.order_engine.models import OrderIntent, OrderIntentStatus
from ict_trader.planning import (
    DailyProfile,
    MarketRegime,
    ProfileNarrativeInput,
    RiskBudget,
    SessionPermission,
    SessionState,
    WeeklyProfile,
    build_trading_plan_from_profile_inputs,
)
from ict_trader.planning.flow import UnicornTradingFlowResult, run_unicorn_trading_flow
from ict_trader.planning.models import TradingPlan
from ict_trader.replay import (
    M1BarDrivenCandleResult,
    M1BarDrivenReplayMetadata,
    M1BarDrivenRunner,
    M1ClosedBarInput,
    ReplayStage,
    ReplayStageStatus,
    async_m1_closed_bar_inputs_from_source_steps,
    compare_pseudo_live_final_boundary,
    m1_closed_bar_as_of,
    m1_closed_bar_input_from_candle,
    m1_closed_bar_inputs_from_candles,
    m1_closed_bar_inputs_from_source_steps,
    m1_closed_bar_inputs_from_source_stream,
    project_m1_replay_business_boundary,
)
from ict_trader.replay.runner import TradingFlowRunner
from ict_trader.risk_engine.models import RiskDecisionStatus
from ict_trader.setup_engine.models import SetupDecision, SetupDecisionStatus
from ict_trader.trade_manager.models import PositionState, PositionStatus
from tests.fixtures.m1_htf_replay import (
    OFFLINE_HTF_AGGREGATION_AS_OF,
    build_offline_htf_m1_candle_series,
    build_offline_htf_recent_candles,
)
from tests.fixtures.m1_ote_replay import M1OTEReplayFixture, m1_ote_bullish_replay_fixture
from tests.fixtures.m1_replay_data import (
    M1_USER_ES_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
    M1_USER_NQ_06_26_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
    M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID,
    M1_USER_NQ_06_26_UNICORN_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
    M1_USER_YM_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
    load_m1_local_historical_bar_stream,
    load_m1_local_historical_dataset,
)
from tests.fixtures.m1_unicorn_replay import (
    SCENARIO_ID as UNICORN_SCENARIO_ID,
)
from tests.fixtures.m1_unicorn_replay import (
    M1UnicornReplayFixture,
    m1_unicorn_bullish_replay_fixture,
)

ReplayFixture = M1UnicornReplayFixture | M1OTEReplayFixture
PlanFactory = Callable[[MarketStateSnapshot], TradingPlan | None]
MTF_REQUIRED_TIMEFRAMES = (Timeframe.M1, Timeframe.M5, Timeframe.M15, Timeframe.H1)


def test_forming_bar_skips_without_calling_snapshot_or_plan_provider() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    forming_bar = fixture.candle_series.candles[-1].model_copy(
        update={"is_closed": False},
    )

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        raise AssertionError("snapshot provider must not be called for forming bars")

    def plan_provider(snapshot: MarketStateSnapshot) -> TradingPlan | None:
        raise AssertionError("plan provider must not be called for forming bars")

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=plan_provider,
        replay_metadata=_metadata(fixture),
    )

    result = runner.process_candle(forming_bar)

    assert result.processed_candle == forming_bar
    assert result.failure_stage == ReplayStage.DATA
    assert result.skip_reason == "[data] Candle.is_closed is False"
    assert result.snapshot is None
    assert result.order_intent is None
    assert result.execution_report is None
    assert result.audit_summary.stage("snapshot").status == ReplayStageStatus.MISSING


def test_invalid_stream_history_skips_as_data_failure() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    final_candle = fixture.candle_series.candles[-1]

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        raise AssertionError("snapshot provider must not be called for invalid stream history")

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=lambda snapshot: fixture.build_trading_plan(snapshot),
        replay_metadata=_metadata(fixture),
    )

    result = runner.process_candle(final_candle, history=(final_candle,))

    assert result.failure_stage == ReplayStage.DATA
    assert result.skip_reason == "[data] history candles must be older than processed Candle"
    assert result.snapshot is None
    assert result.execution_report is None


def test_unicorn_closed_bar_reaches_paper_sim_position_review_and_audit_summary() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    result = _run_fixture(fixture, SetupModel.UNICORN)

    assert result.failure_stage is None
    assert result.skip_reason is None
    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.CONFIRMED
    assert result.trade_candidate is not None
    assert result.risk_decision is not None
    assert result.risk_decision.status == RiskDecisionStatus.APPROVED
    assert result.order_intent is not None
    assert result.order_intent.status == OrderIntentStatus.READY
    assert result.execution_report is not None
    assert result.execution_report.status == ExecutionReportStatus.FILLED
    assert result.execution_report.filled_at is not None
    assert result.position_state is not None
    assert result.position_state.status == PositionStatus.OPEN
    assert result.trade_review is not None
    assert result.trade_review.order_intent_id == result.order_intent.id

    for stage in (
        "data",
        "snapshot",
        "plan",
        "setup",
        "risk",
        "order",
        "execution",
        "position",
        "review",
    ):
        assert result.audit_summary.stage(stage).status == ReplayStageStatus.PASS


def test_ote_closed_bar_uses_same_runner_entrypoint() -> None:
    fixture = m1_ote_bullish_replay_fixture()
    result = _run_fixture(fixture, SetupModel.OTE)

    assert result.setup_model == SetupModel.OTE
    assert result.failure_stage is None
    assert result.setup_decision is not None
    assert result.setup_decision.setup_model == SetupModel.OTE
    assert result.execution_report is not None
    assert result.execution_report.status == ExecutionReportStatus.FILLED
    assert result.position_state is not None
    assert result.position_state.status == PositionStatus.OPEN


def test_local_historical_bar_stream_drives_runner_to_review_audit() -> None:
    dataset = load_m1_local_historical_dataset(UNICORN_SCENARIO_ID)
    stream = load_m1_local_historical_bar_stream(UNICORN_SCENARIO_ID)
    fixture = m1_unicorn_bullish_replay_fixture(dataset)
    snapshot = fixture.build_snapshot()
    final_candle = fixture.candle_series.candles[-1]

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        assert closed_candles[-1] == candle
        if candle.ts_utc != final_candle.ts_utc:
            return None
        assert tuple(bar.ts_utc for bar in closed_candles) == tuple(
            bar.ts_utc for bar in fixture.candle_series.candles
        )
        return snapshot

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=fixture.build_trading_plan,
        replay_metadata=_metadata(fixture),
        setup_model=SetupModel.UNICORN,
    )

    run_result = runner.run(stream.iter_candles())
    result = run_result.last_result

    assert len(run_result.results) == len(fixture.candle_series.candles)
    assert all(prior.failure_stage == ReplayStage.SNAPSHOT for prior in run_result.results[:-1])
    assert result is not None
    assert result.failure_stage is None
    assert result.skip_reason is None
    assert result.execution_report is not None
    assert result.execution_report.status == ExecutionReportStatus.FILLED
    assert result.position_state is not None
    assert result.position_state.status == PositionStatus.OPEN
    assert result.trade_review is not None
    assert result.audit_summary.stage_statuses() == {
        "data": "pass",
        "snapshot": "pass",
        "plan": "pass",
        "setup": "pass",
        "risk": "pass",
        "order": "pass",
        "execution": "pass",
        "position": "pass",
        "review": "pass",
    }


def test_pseudo_live_steps_skip_forming_and_duplicate_without_advancing_history() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    first, second, third = fixture.candle_series.candles[:3]
    forming_third = third.model_copy(update={"is_closed": False})
    provider_calls: list[tuple[datetime, tuple[datetime, ...]]] = []

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        provider_calls.append((candle.ts_utc, tuple(bar.ts_utc for bar in closed_candles)))
        return None

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=lambda snapshot: fixture.build_trading_plan(snapshot),
        replay_metadata=_metadata(fixture),
    )

    result = runner.run_pseudo_live(
        (
            _step(0, first),
            _step(1, second),
            _step(2, forming_third),
            _step(2, second),
            _step(2, third),
        )
    )

    assert [item.failure_stage for item in result.results] == [
        ReplayStage.SNAPSHOT,
        ReplayStage.SNAPSHOT,
        ReplayStage.DATA,
        ReplayStage.DATA,
        ReplayStage.SNAPSHOT,
    ]
    assert result.results[2].skip_reason == "[data] Candle.is_closed is False"
    assert result.results[3].skip_reason == (
        f"[data] duplicate closed Candle timestamp {second.ts_utc.isoformat()}"
    )
    assert provider_calls == [
        (first.ts_utc, (first.ts_utc,)),
        (second.ts_utc, (first.ts_utc, second.ts_utc)),
        (third.ts_utc, (first.ts_utc, second.ts_utc, third.ts_utc)),
    ]


def test_pseudo_live_sequence_gap_fails_at_data_without_advancing_history() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    first, second = fixture.candle_series.candles[:2]
    provider_calls: list[tuple[datetime, tuple[datetime, ...]]] = []

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        provider_calls.append((candle.ts_utc, tuple(bar.ts_utc for bar in closed_candles)))
        return None

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=lambda snapshot: fixture.build_trading_plan(snapshot),
        replay_metadata=_metadata(fixture),
    )

    result = runner.run_pseudo_live(
        (
            _step(0, first),
            _step(2, second),
            _step(1, second),
        )
    )

    assert [item.failure_stage for item in result.results] == [
        ReplayStage.SNAPSHOT,
        ReplayStage.DATA,
        ReplayStage.SNAPSHOT,
    ]
    assert result.results[1].skip_reason == (
        "[data] closed-bar input sequence must advance by one: expected 1, got 2"
    )
    assert provider_calls == [
        (first.ts_utc, (first.ts_utc,)),
        (second.ts_utc, (first.ts_utc, second.ts_utc)),
    ]


def test_pseudo_live_stale_data_watermark_fails_before_snapshot_provider() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    first = fixture.candle_series.candles[0]

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        raise AssertionError("snapshot provider must not be called for stale watermark")

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=lambda snapshot: fixture.build_trading_plan(snapshot),
        replay_metadata=_metadata(fixture),
    )

    result = runner.run_pseudo_live(
        (
            M1ClosedBarInput(
                sequence=0,
                candle=first,
                data_watermark=first.ts_utc - timedelta(minutes=1),
                as_of=_closed_bar_as_of(first),
            ),
        )
    ).last_result

    assert result is not None
    assert result.failure_stage == ReplayStage.DATA
    assert result.skip_reason == (
        "[data] closed-bar input data_watermark must equal Candle.ts_utc "
        f"{first.ts_utc.isoformat()}"
    )
    assert result.snapshot is None
    assert result.plan is None
    assert result.order_intent is None


def test_pseudo_live_as_of_before_close_fails_before_snapshot_provider() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    first = fixture.candle_series.candles[0]

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        raise AssertionError("snapshot provider must not be called before bar close")

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=lambda snapshot: fixture.build_trading_plan(snapshot),
        replay_metadata=_metadata(fixture),
    )

    result = runner.run_pseudo_live(
        (
            M1ClosedBarInput(
                sequence=0,
                candle=first,
                data_watermark=first.ts_utc,
                as_of=first.ts_utc,
            ),
        )
    ).last_result

    assert result is not None
    assert result.failure_stage == ReplayStage.DATA
    assert result.skip_reason == (
        "[data] closed-bar input as_of must be at or after Candle close "
        f"{_closed_bar_as_of(first).isoformat()}"
    )
    assert result.snapshot is None
    assert result.plan is None
    assert result.order_intent is None


def test_snapshot_watermark_must_match_processed_closed_bar_to_block_lookahead() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    current_candle = fixture.candle_series.candles[-2]
    lookahead_snapshot = fixture.build_snapshot()

    def plan_provider(snapshot: MarketStateSnapshot) -> TradingPlan | None:
        raise AssertionError("plan provider must not be called for lookahead snapshot")

    runner = M1BarDrivenRunner(
        snapshot_provider=lambda candle, closed_candles: lookahead_snapshot,
        plan_provider=plan_provider,
        replay_metadata=_metadata(fixture),
    )

    result = runner.process_candle(
        current_candle,
        history=fixture.candle_series.candles[:-2],
        expected_data_watermark=current_candle.ts_utc,
        expected_as_of=_closed_bar_as_of(current_candle),
    )

    assert result.failure_stage == ReplayStage.SNAPSHOT
    assert result.skip_reason == (
        "[snapshot] MarketStateSnapshot.data_watermark must equal current closed-bar "
        f"watermark {current_candle.ts_utc.isoformat()}"
    )
    assert result.plan is None
    assert result.setup_decision is None
    assert result.order_intent is None


def test_pseudo_live_snapshot_watermark_lookahead_stops_before_plan_provider() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    current_candle = fixture.candle_series.candles[-2]
    lookahead_snapshot = fixture.build_snapshot()

    def plan_provider(snapshot: MarketStateSnapshot) -> TradingPlan | None:
        raise AssertionError("plan provider must not be called for lookahead snapshot")

    runner = M1BarDrivenRunner(
        snapshot_provider=lambda candle, closed_candles: lookahead_snapshot,
        plan_provider=plan_provider,
        replay_metadata=_metadata(fixture),
    )

    result = runner.run_pseudo_live((_step(0, current_candle),)).last_result

    assert result is not None
    assert result.failure_stage == ReplayStage.SNAPSHOT
    assert result.skip_reason == (
        "[snapshot] MarketStateSnapshot.data_watermark must equal current closed-bar "
        f"watermark {current_candle.ts_utc.isoformat()}"
    )
    assert result.plan is None
    assert result.setup_decision is None
    assert result.order_intent is None


def test_snapshot_as_of_must_not_precede_processed_candle_close() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    final_candle = fixture.candle_series.candles[-1]
    early_snapshot = fixture.build_snapshot().model_copy(
        update={
            "as_of": final_candle.ts_utc,
            "data_watermark": final_candle.ts_utc,
        }
    )

    def plan_provider(snapshot: MarketStateSnapshot) -> TradingPlan | None:
        raise AssertionError("plan provider must not be called for early as_of snapshot")

    runner = M1BarDrivenRunner(
        snapshot_provider=lambda candle, closed_candles: early_snapshot,
        plan_provider=plan_provider,
        replay_metadata=_metadata(fixture),
    )

    result = runner.process_candle(
        final_candle,
        history=fixture.candle_series.candles[:-1],
        expected_data_watermark=final_candle.ts_utc,
        expected_as_of=_closed_bar_as_of(final_candle),
    )

    expected_close = _closed_bar_as_of(final_candle)
    assert result.failure_stage == ReplayStage.SNAPSHOT
    assert result.skip_reason == (
        "[snapshot] MarketStateSnapshot.as_of must be at or after processed Candle close "
        f"{expected_close.isoformat()}"
    )
    assert result.plan is None
    assert result.setup_decision is None
    assert result.order_intent is None


@pytest.mark.parametrize(
    ("dataset_id", "setup_model", "fixture_factory"),
    [
        (
            M1_USER_NQ_06_26_UNICORN_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            SetupModel.UNICORN,
            m1_unicorn_bullish_replay_fixture,
        ),
        (
            M1_USER_NQ_06_26_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            SetupModel.OTE,
            m1_ote_bullish_replay_fixture,
        ),
    ],
)
def test_setup_evidence_pseudo_live_final_boundary_matches_direct_batch_replay(
    dataset_id: str,
    setup_model: SetupModel,
    fixture_factory: Callable[[object], ReplayFixture],
) -> None:
    dataset = load_m1_local_historical_dataset(dataset_id)
    fixture = fixture_factory(dataset)
    final_candle = fixture.candle_series.candles[-1]
    snapshot = fixture.build_snapshot()

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        assert closed_candles[-1] == candle
        assert tuple(bar.ts_utc for bar in closed_candles) == tuple(
            bar.ts_utc for bar in fixture.candle_series.candles[: len(closed_candles)]
        )
        if candle.ts_utc != final_candle.ts_utc:
            return None
        return snapshot

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=fixture.build_trading_plan,
        replay_metadata=_metadata(fixture),
        setup_model=setup_model,
    )

    comparison = compare_pseudo_live_final_boundary(runner, fixture.candle_series.candles)

    assert comparison.equivalent
    assert comparison.pseudo_live.processed_candle == final_candle
    assert comparison.direct_batch.processed_candle == final_candle
    assert comparison.pseudo_live_boundary.setup_status == "confirmed"
    assert comparison.pseudo_live_boundary.order is not None
    assert comparison.pseudo_live_boundary.order[0] == "ready"
    assert comparison.pseudo_live_boundary == comparison.direct_batch_boundary


@pytest.mark.parametrize(
    ("dataset_id", "setup_model"),
    [
        (
            M1_USER_ES_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            SetupModel.UNICORN,
        ),
        (
            M1_USER_ES_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            SetupModel.OTE,
        ),
        (
            M1_USER_YM_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            SetupModel.UNICORN,
        ),
        (
            M1_USER_YM_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            SetupModel.OTE,
        ),
    ],
)
def test_es_ym_detector_setup_evidence_pseudo_live_final_boundary_matches_direct_batch(
    dataset_id: str,
    setup_model: SetupModel,
) -> None:
    stream = load_m1_local_historical_bar_stream(dataset_id)
    dataset = load_m1_local_historical_dataset(dataset_id)
    candles = tuple(stream.iter_candles())
    final_candle = candles[-1]
    snapshot = cast(MarketStateSnapshot, build_detector_backed_snapshot(candles))

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        assert closed_candles[-1] == candle
        assert tuple(bar.ts_utc for bar in closed_candles) == tuple(
            bar.ts_utc for bar in candles[: len(closed_candles)]
        )
        if candle.ts_utc != final_candle.ts_utc:
            return None
        return snapshot

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=lambda current_snapshot: _build_structured_setup_evidence_plan(
            current_snapshot,
            setup_model=setup_model,
        ),
        replay_metadata=M1BarDrivenReplayMetadata(
            replay_source_id=stream.source_id,
            replay_scenario_id=dataset_id,
            replay_source_path=str(dataset.source_path),
            candle_series_id=stream.series.id,
        ),
        setup_model=setup_model,
    )

    comparison = compare_pseudo_live_final_boundary(runner, candles)

    assert comparison.equivalent
    assert comparison.pseudo_live.processed_candle == final_candle
    assert comparison.direct_batch.processed_candle == final_candle
    assert comparison.pseudo_live_boundary.failure_stage is None
    assert comparison.pseudo_live_boundary.setup_status == "confirmed"
    assert comparison.pseudo_live_boundary.order is not None
    assert comparison.pseudo_live_boundary.order[0] == "ready"
    assert comparison.pseudo_live_boundary.has_review
    assert all(
        status == "pass" for status in comparison.pseudo_live_boundary.audit_stage_statuses.values()
    )
    assert comparison.pseudo_live_boundary == comparison.direct_batch_boundary


def test_closed_bar_source_steps_map_to_pseudo_live_runner_input() -> None:
    stream = load_m1_local_historical_bar_stream(M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID)
    dataset = load_m1_local_historical_dataset(M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID)
    fixture = m1_unicorn_bullish_replay_fixture(dataset)
    final_candle = fixture.candle_series.candles[-1]
    snapshot = fixture.build_snapshot()

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        if candle.ts_utc != final_candle.ts_utc:
            return None
        assert tuple(bar.ts_utc for bar in closed_candles) == tuple(
            step.candle.ts_utc for step in stream.iter_closed_bar_steps()
        )
        return snapshot

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=fixture.build_trading_plan,
        replay_metadata=_metadata(fixture),
        setup_model=SetupModel.UNICORN,
    )

    mapped_steps = tuple(m1_closed_bar_inputs_from_source_steps(stream.iter_closed_bar_steps()))
    result = runner.run_pseudo_live(mapped_steps).last_result
    batch = runner.process_candle(
        final_candle,
        history=fixture.candle_series.candles[:-1],
        expected_data_watermark=final_candle.ts_utc,
        expected_as_of=_closed_bar_as_of(final_candle),
    )

    assert [step.sequence for step in mapped_steps] == list(range(len(mapped_steps)))
    assert [step.data_watermark for step in mapped_steps] == [
        step.candle.ts_utc for step in mapped_steps
    ]
    assert all(step.as_of == _closed_bar_as_of(step.candle) for step in mapped_steps)
    assert result is not None
    assert _boundary(result) == _boundary(batch)


def test_source_agnostic_closed_bar_stream_explicit_es_setup_evidence_reaches_review() -> None:
    dataset_id = M1_USER_ES_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID
    stream = load_m1_local_historical_bar_stream(dataset_id)
    dataset = load_m1_local_historical_dataset(dataset_id)
    candles = tuple(stream.iter_candles())
    final_candle = candles[-1]
    snapshot = cast(MarketStateSnapshot, build_detector_backed_snapshot(candles))

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        assert closed_candles[-1] == candle
        assert tuple(bar.ts_utc for bar in closed_candles) == tuple(
            bar.ts_utc for bar in candles[: len(closed_candles)]
        )
        if candle.ts_utc != final_candle.ts_utc:
            return None
        return snapshot

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=lambda current_snapshot: _build_structured_setup_evidence_plan(
            current_snapshot,
            setup_model=SetupModel.UNICORN,
        ),
        replay_metadata=M1BarDrivenReplayMetadata(
            replay_source_id=stream.source_id,
            replay_scenario_id=dataset_id,
            replay_source_path=str(dataset.source_path),
            candle_series_id=stream.series.id,
        ),
        setup_model=SetupModel.UNICORN,
    )

    source_stream = ClosedBarSourceStream.from_series(
        stream.series,
        source_id=stream.source_id,
        dataset_id=dataset_id,
        as_of=stream.as_of,
        final_data_watermark=stream.final_data_watermark,
        source_path=stream.source_path,
    )
    result = runner.run_pseudo_live(
        m1_closed_bar_inputs_from_source_stream(source_stream)
    ).last_result

    assert result is not None
    assert result.failure_stage is None
    assert result.skip_reason is None
    assert result.trade_review is not None
    assert result.audit_summary.stage_statuses() == {
        "data": "pass",
        "snapshot": "pass",
        "plan": "pass",
        "setup": "pass",
        "risk": "pass",
        "order": "pass",
        "execution": "pass",
        "position": "pass",
        "review": "pass",
    }


@pytest.mark.asyncio
async def test_async_closed_candle_feed_skips_forming_update_and_advances_closed_sequence() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    first, second, third = fixture.candle_series.candles[:3]
    forming_second = second.model_copy(update={"is_closed": False})
    emitted_sequences: list[int] = []
    emitted_watermarks: list[datetime] = []
    provider_calls: list[tuple[datetime, tuple[datetime, ...]]] = []

    async def candle_feed() -> AsyncIterator[Candle]:
        for candle in (first, forming_second, second, third):
            yield candle

    async def source_steps() -> AsyncIterator[ClosedBarSourceStep]:
        async for step in async_iter_closed_bar_source_steps_from_candles(
            candle_feed(),
            source_id="unit-async-closed-candles",
            dataset_id="unit-async-closed-candles",
            series_id=fixture.candle_series.id,
            series_source_id=fixture.candle_series.source_id,
            open_bar_policy="skip",
        ):
            emitted_sequences.append(step.sequence)
            emitted_watermarks.append(step.data_watermark)
            yield step

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        provider_calls.append((candle.ts_utc, tuple(bar.ts_utc for bar in closed_candles)))
        return None

    def plan_provider(snapshot: MarketStateSnapshot) -> TradingPlan | None:
        raise AssertionError("plan provider must not run when snapshot is unavailable")

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=plan_provider,
        replay_metadata=_metadata(fixture),
    )

    result = await runner.run_pseudo_live_async(
        async_m1_closed_bar_inputs_from_source_steps(source_steps())
    )

    assert [item.processed_candle for item in result.results] == [first, second, third]
    assert [item.failure_stage for item in result.results] == [
        ReplayStage.SNAPSHOT,
        ReplayStage.SNAPSHOT,
        ReplayStage.SNAPSHOT,
    ]
    assert emitted_sequences == [0, 1, 2]
    assert emitted_watermarks == [first.ts_utc, second.ts_utc, third.ts_utc]
    assert provider_calls == [
        (first.ts_utc, (first.ts_utc,)),
        (second.ts_utc, (first.ts_utc, second.ts_utc)),
        (third.ts_utc, (first.ts_utc, second.ts_utc, third.ts_utc)),
    ]


def test_iterator_closed_candle_feed_fails_closed_on_forming_bar_by_default() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    first, second = fixture.candle_series.candles[:2]
    forming_second = second.model_copy(update={"is_closed": False})

    with pytest.raises(ClosedBarSourceError) as exc:
        list(
            iter_closed_bar_source_steps_from_candles(
                (first, forming_second),
                source_id="unit-iterator-closed-candles",
                dataset_id="unit-iterator-closed-candles",
            )
        )

    assert str(exc.value).startswith("[data]")
    assert "open candle" in str(exc.value)


def test_candle_stream_steps_map_to_pseudo_live_runner_input() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()

    mapped_steps = tuple(m1_closed_bar_inputs_from_candles(fixture.candle_series.candles))

    assert [step.sequence for step in mapped_steps] == list(
        range(len(fixture.candle_series.candles))
    )
    assert [step.candle for step in mapped_steps] == list(fixture.candle_series.candles)
    assert [step.data_watermark for step in mapped_steps] == [
        candle.ts_utc for candle in fixture.candle_series.candles
    ]
    assert [step.as_of for step in mapped_steps] == [
        _closed_bar_as_of(candle) for candle in fixture.candle_series.candles
    ]


def test_multitimeframe_snapshot_and_plan_provider_wiring_reaches_flow_contracts() -> None:
    series, snapshot, fixture = _multitimeframe_snapshot()
    final_candle = series.candles[-1]
    plan = fixture.build_trading_plan(snapshot)

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot:
        assert closed_candles[-1] == candle
        assert set(snapshot.recent_candles) == set(MTF_REQUIRED_TIMEFRAMES)
        return snapshot

    def plan_provider(current_snapshot: MarketStateSnapshot) -> TradingPlan:
        assert current_snapshot == snapshot
        assert set(current_snapshot.timeframe_states) == set(MTF_REQUIRED_TIMEFRAMES)
        return plan

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=plan_provider,
        replay_metadata=_metadata(fixture),
        required_snapshot_timeframes=MTF_REQUIRED_TIMEFRAMES,
    )

    result = runner.process_candle(final_candle, history=series.candles[:-1])

    assert result.snapshot == snapshot
    assert result.plan == plan
    assert result.audit_summary.stage("snapshot").status == ReplayStageStatus.PASS
    assert result.audit_summary.stage("plan").status == ReplayStageStatus.PASS
    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.CONFIRMED
    assert result.risk_decision is not None
    assert result.risk_decision.status == RiskDecisionStatus.APPROVED
    assert result.order_intent is not None
    assert result.order_intent.status == OrderIntentStatus.READY
    assert result.execution_report is not None
    assert result.execution_report.status == ExecutionReportStatus.EXPIRED
    assert result.failure_stage == ReplayStage.EXECUTION
    assert result.skip_reason == "[execution] ExecutionReport.status is expired"


def test_multitimeframe_structured_profile_plan_provider_reaches_review_audit() -> None:
    series, snapshot, fixture = _executable_multitimeframe_snapshot()
    final_candle = series.candles[-1]

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot:
        assert candle == final_candle
        assert closed_candles[-1] == final_candle
        assert set(snapshot.recent_candles) == set(MTF_REQUIRED_TIMEFRAMES)
        return snapshot

    def plan_provider(current_snapshot: MarketStateSnapshot) -> TradingPlan:
        assert set(current_snapshot.timeframe_states) == set(MTF_REQUIRED_TIMEFRAMES)
        build_result = build_trading_plan_from_profile_inputs(
            snapshot=current_snapshot,
            profile_input=ProfileNarrativeInput(
                generated_at=current_snapshot.as_of,
                directional_bias=Direction.BULLISH,
                draw_on_liquidity=current_snapshot.liquidity_map.nearest_bsl,
                weekly_profile=WeeklyProfile.I_CLASSIC_TUESDAY_LOW,
                daily_profile=DailyProfile.T1_TREND_BULLISH_OLHC,
                session_state=SessionState(
                    session="NY",
                    permission=SessionPermission.ALLOWED,
                    direction=Direction.BULLISH,
                    reason="offline MTF replay fixture",
                ),
                market_regime=MarketRegime.TRENDING,
                reasoning="deterministic offline HTF profile input",
            ),
            risk_budget=RiskBudget(
                max_risk_pct_per_trade=Decimal("1"),
                max_daily_loss_pct=Decimal("3"),
                max_open_positions=1,
                allow_new_positions=True,
            ),
            allowed_setups=[SetupModel.UNICORN],
            required_setups=[SetupModel.UNICORN],
            current_session="NY",
            allowed_sessions=["NY"],
        )
        assert build_result.accepted
        assert build_result.narrative is not None
        assert build_result.plan is not None
        assert build_result.plan.narrative_id == build_result.narrative.id
        return build_result.plan

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=plan_provider,
        replay_metadata=_metadata(fixture),
        required_snapshot_timeframes=MTF_REQUIRED_TIMEFRAMES,
    )

    result = runner.process_candle(final_candle, history=series.candles[:-1])

    assert result.failure_stage is None
    assert result.skip_reason is None
    assert result.plan is not None
    assert result.plan.narrative_id is not None
    assert result.execution_report is not None
    assert result.execution_report.status == ExecutionReportStatus.FILLED
    assert result.position_state is not None
    assert result.position_state.status == PositionStatus.OPEN
    assert result.trade_review is not None
    assert result.audit_summary.stage_statuses() == {
        "data": "pass",
        "snapshot": "pass",
        "plan": "pass",
        "setup": "pass",
        "risk": "pass",
        "order": "pass",
        "execution": "pass",
        "position": "pass",
        "review": "pass",
    }


def test_multitimeframe_missing_htf_context_fails_before_plan_provider() -> None:
    series, snapshot, fixture = _multitimeframe_snapshot()
    recent_candles = dict(snapshot.recent_candles)
    del recent_candles[Timeframe.H1]
    missing_h1_snapshot = snapshot.model_copy(update={"recent_candles": recent_candles})

    def plan_provider(current_snapshot: MarketStateSnapshot) -> TradingPlan:
        raise AssertionError("plan provider must not be called for incomplete HTF snapshot")

    runner = M1BarDrivenRunner(
        snapshot_provider=lambda candle, closed_candles: missing_h1_snapshot,
        plan_provider=plan_provider,
        replay_metadata=_metadata(fixture),
        required_snapshot_timeframes=MTF_REQUIRED_TIMEFRAMES,
    )

    result = runner.process_candle(series.candles[-1], history=series.candles[:-1])

    assert result.failure_stage == ReplayStage.SNAPSHOT
    assert (
        result.skip_reason
        == "[snapshot] MarketStateSnapshot.recent_candles missing required timeframe 1h"
    )
    assert result.plan is None
    assert result.setup_decision is None
    assert result.order_intent is None


def test_multitimeframe_stale_htf_context_fails_before_plan_provider() -> None:
    series, snapshot, fixture = _multitimeframe_snapshot()
    stale_m5 = snapshot.recent_candles[Timeframe.M5][:-1]
    recent_candles = dict(snapshot.recent_candles)
    recent_candles[Timeframe.M5] = stale_m5
    timeframe_states = dict(snapshot.timeframe_states)
    timeframe_states[Timeframe.M5] = timeframe_states[Timeframe.M5].model_copy(
        update={"last_closed_candle_at": stale_m5[-1].ts_utc}
    )
    stale_snapshot = snapshot.model_copy(
        update={
            "recent_candles": recent_candles,
            "timeframe_states": timeframe_states,
        }
    )

    def plan_provider(current_snapshot: MarketStateSnapshot) -> TradingPlan:
        raise AssertionError("plan provider must not be called for stale HTF snapshot")

    runner = M1BarDrivenRunner(
        snapshot_provider=lambda candle, closed_candles: stale_snapshot,
        plan_provider=plan_provider,
        replay_metadata=_metadata(fixture),
        required_snapshot_timeframes=MTF_REQUIRED_TIMEFRAMES,
    )

    result = runner.process_candle(series.candles[-1], history=series.candles[:-1])

    assert result.failure_stage == ReplayStage.SNAPSHOT
    assert result.skip_reason is not None
    assert result.skip_reason.startswith(
        "[snapshot] MarketStateSnapshot.recent_candles[5m] is stale"
    )
    assert result.plan is None
    assert result.setup_decision is None
    assert result.order_intent is None


@pytest.mark.parametrize(
    ("plan_factory", "expected_reason"),
    [
        (
            lambda snapshot, fixture: fixture.build_trading_plan(
                snapshot,
                allowed_directions=[],
            ),
            "[plan] TradingPlan.allowed_directions is required",
        ),
        (
            lambda snapshot, fixture: fixture.build_trading_plan(snapshot).model_copy(
                update={"draw_on_liquidity": None}
            ),
            "[plan] TradingPlan.draw_on_liquidity is required",
        ),
        (
            lambda snapshot, fixture: fixture.build_trading_plan(snapshot).model_copy(
                update={
                    "draw_on_liquidity": EntityRef(
                        kind="market_structure_event",
                        id=uuid4(),
                        context="market_structure",
                    )
                }
            ),
            "[plan] TradingPlan.draw_on_liquidity EntityRef cannot be resolved in snapshot",
        ),
        (
            lambda snapshot, fixture: fixture.build_trading_plan(snapshot).model_copy(
                update={"draw_on_liquidity": _first_event_ref(snapshot, EventFamily.STRUCTURE)}
            ),
            "[plan] TradingPlan.draw_on_liquidity must reference liquidity/key_level",
        ),
    ],
)
def test_multitimeframe_plan_contract_failures_stop_before_setup(
    plan_factory: Callable[[MarketStateSnapshot, M1UnicornReplayFixture], TradingPlan],
    expected_reason: str,
) -> None:
    series, snapshot, fixture = _multitimeframe_snapshot()
    plan = plan_factory(snapshot, fixture)

    result = _run_multitimeframe_plan_guard(series, snapshot, fixture, plan)

    assert result.failure_stage == ReplayStage.PLAN
    assert result.skip_reason == expected_reason
    assert result.setup_decision is None
    assert result.trade_candidate is None
    assert result.risk_decision is None
    assert result.order_intent is None
    assert result.execution_report is None


def test_multitimeframe_non_confirmed_dol_stops_before_setup() -> None:
    series, snapshot, fixture = _multitimeframe_snapshot()
    target_ref = snapshot.liquidity_map.nearest_bsl
    assert target_ref is not None
    active_events = [
        event.model_copy(update={"status": EventStatus.CANDIDATE})
        if event.ref == target_ref
        else event
        for event in snapshot.active_events
    ]
    non_confirmed_snapshot = snapshot.model_copy(update={"active_events": active_events})
    plan = fixture.build_trading_plan(non_confirmed_snapshot)

    result = _run_multitimeframe_plan_guard(series, non_confirmed_snapshot, fixture, plan)

    assert result.failure_stage == ReplayStage.PLAN
    assert (
        result.skip_reason
        == "[plan] TradingPlan.draw_on_liquidity must reference confirmed liquidity/key_level"
    )
    assert result.setup_decision is None
    assert result.order_intent is None


def test_no_trade_plan_fails_at_plan_before_setup_order_or_execution() -> None:
    series, snapshot, fixture = _multitimeframe_snapshot()
    no_trade_plan = fixture.build_trading_plan(
        snapshot,
        no_trade_conditions=["HTF narrative no-trade"],
    )

    def flow_runner(
        snapshot: MarketStateSnapshot,
        plan: TradingPlan | None,
        *,
        account_equity: Decimal | None,
        open_positions: int,
        current_daily_loss_pct: Decimal,
        current_session: str | None,
        decided_at: datetime | None,
    ) -> UnicornTradingFlowResult:
        raise AssertionError("trading flow must not be called for no-trade plan")

    runner = M1BarDrivenRunner(
        snapshot_provider=lambda candle, closed_candles: snapshot,
        plan_provider=lambda current_snapshot: no_trade_plan,
        replay_metadata=_metadata(fixture),
        required_snapshot_timeframes=MTF_REQUIRED_TIMEFRAMES,
        flow_runner=flow_runner,
    )

    result = runner.process_candle(series.candles[-1], history=series.candles[:-1])

    assert result.failure_stage == ReplayStage.PLAN
    assert result.skip_reason == "[plan] TradingPlan.no_trade_conditions must be empty"
    assert result.setup_decision is None
    assert result.trade_candidate is None
    assert result.risk_decision is None
    assert result.order_intent is None
    assert result.execution_report is None


def test_snapshot_contract_failure_stage_is_not_inferred_from_summary_presence() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    final_candle = fixture.candle_series.candles[-1]
    wrong_symbol_snapshot = fixture.build_snapshot().model_copy(update={"symbol": "ES"})

    runner = M1BarDrivenRunner(
        snapshot_provider=lambda candle, closed_candles: wrong_symbol_snapshot,
        plan_provider=fixture.build_trading_plan,
        replay_metadata=_metadata(fixture),
    )

    result = runner.process_candle(
        final_candle,
        history=fixture.candle_series.candles[:-1],
    )

    assert result.failure_stage == ReplayStage.SNAPSHOT
    assert (
        result.skip_reason
        == "[snapshot] MarketStateSnapshot.symbol must match processed Candle.symbol"
    )
    assert result.snapshot == wrong_symbol_snapshot
    assert result.setup_decision is None
    assert result.audit_summary.stage("snapshot").status == ReplayStageStatus.PASS
    assert result.audit_summary.stage("setup").status == ReplayStageStatus.MISSING


def test_no_plan_fails_closed_before_setup_order_or_execution() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    result = _run_fixture(fixture, SetupModel.UNICORN, plan_factory=lambda snapshot: None)

    assert result.failure_stage == ReplayStage.PLAN
    assert result.skip_reason == "[plan] TradingPlan is required"
    assert result.setup_decision is None
    assert result.trade_candidate is None
    assert result.risk_decision is None
    assert result.order_intent is None
    assert result.execution_report is None
    assert result.position_state is None
    assert result.trade_review is None
    assert result.audit_summary.stage("snapshot").status == ReplayStageStatus.PASS
    assert result.audit_summary.stage("plan").status == ReplayStageStatus.MISSING


def test_no_setup_fails_closed_without_execution_or_position() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()

    def plan_factory(snapshot: MarketStateSnapshot) -> TradingPlan:
        return fixture.build_trading_plan(snapshot, allowed_setups=[SetupModel.OTE])

    result = _run_fixture(fixture, SetupModel.UNICORN, plan_factory=plan_factory)

    assert result.failure_stage == ReplayStage.SETUP
    assert result.skip_reason is not None
    assert result.skip_reason.startswith("[setup]")
    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.NOT_APPLICABLE
    assert result.trade_candidate is None
    assert result.risk_decision is None
    assert result.order_intent is None
    assert result.execution_report is None
    assert result.position_state is None
    assert result.trade_review is None


def test_risk_reject_produces_rejected_execution_invalidated_position_and_review() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()

    def plan_factory(snapshot: MarketStateSnapshot) -> TradingPlan:
        return fixture.build_trading_plan(snapshot, allow_new_positions=False)

    result = _run_fixture(fixture, SetupModel.UNICORN, plan_factory=plan_factory)

    assert result.failure_stage == ReplayStage.RISK
    assert result.skip_reason is not None
    assert result.skip_reason.startswith("[risk]")
    assert result.trade_candidate is not None
    assert result.risk_decision is not None
    assert result.risk_decision.status == RiskDecisionStatus.REJECTED
    assert result.order_intent is not None
    assert result.order_intent.status == OrderIntentStatus.REJECTED
    assert result.execution_report is not None
    assert result.execution_report.status == ExecutionReportStatus.REJECTED
    assert result.execution_report.filled_at is None
    assert result.position_state is not None
    assert result.position_state.status == PositionStatus.INVALIDATED
    assert result.position_state.opened_at is None
    assert result.trade_review is not None
    assert result.trade_review.risk_notes


def test_order_reject_produces_rejected_execution_without_open_position() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()

    def order_rejecting_flow(
        snapshot: MarketStateSnapshot,
        plan: TradingPlan | None,
        *,
        account_equity: Decimal | None,
        open_positions: int,
        current_daily_loss_pct: Decimal,
        current_session: str | None,
        decided_at: datetime | None,
    ) -> UnicornTradingFlowResult:
        result = run_unicorn_trading_flow(
            snapshot,
            plan,
            account_equity=account_equity,
            open_positions=open_positions,
            current_daily_loss_pct=current_daily_loss_pct,
            current_session=current_session,
            decided_at=decided_at,
        )
        assert result.order_intent is not None
        rejected_order = _with_order_status(result.order_intent, OrderIntentStatus.REJECTED)
        return UnicornTradingFlowResult(
            setup_decision=result.setup_decision,
            trade_candidate=result.trade_candidate,
            risk_decision=result.risk_decision,
            order_intent=rejected_order,
            rejection_reasons=["forced order rejection"],
        )

    result = _run_fixture(
        fixture,
        SetupModel.UNICORN,
        flow_runner=order_rejecting_flow,
    )

    assert result.failure_stage == ReplayStage.ORDER
    assert result.skip_reason == "[order] OrderIntent.status is rejected"
    assert result.risk_decision is not None
    assert result.risk_decision.status == RiskDecisionStatus.APPROVED
    assert result.order_intent is not None
    assert result.order_intent.status == OrderIntentStatus.REJECTED
    assert result.execution_report is not None
    assert result.execution_report.status == ExecutionReportStatus.REJECTED
    assert result.execution_report.filled_at is None
    assert result.position_state is not None
    assert result.position_state.status == PositionStatus.INVALIDATED
    assert result.position_state.opened_at is None


def test_execution_provider_error_reports_execution_stage_without_a_summary_object() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    final_candle = fixture.candle_series.candles[-1]

    class RaisingPaperExecutor(DeterministicPaperSimExecutor):
        def execute(self, *args: object, **kwargs: object) -> ExecutionReport:
            raise RuntimeError("paper sim unavailable")

    runner = M1BarDrivenRunner(
        snapshot_provider=lambda candle, closed_candles: snapshot,
        plan_provider=fixture.build_trading_plan,
        replay_metadata=_metadata(fixture),
        paper_executor=RaisingPaperExecutor(),
    )

    result = runner.process_candle(
        final_candle,
        history=fixture.candle_series.candles[:-1],
    )

    assert result.failure_stage == ReplayStage.EXECUTION
    assert result.skip_reason == "[execution] paper-sim raised RuntimeError: paper sim unavailable"
    assert result.order_intent is not None
    assert result.execution_report is None
    assert result.position_state is None
    assert result.trade_review is None
    assert result.audit_summary.stage("order").status == ReplayStageStatus.PASS
    assert result.audit_summary.stage("execution").status == ReplayStageStatus.NOT_APPLICABLE
    assert result.audit_summary.stage("position").status == ReplayStageStatus.MISSING


def test_position_lifecycle_error_reports_position_stage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = m1_unicorn_bullish_replay_fixture()

    def raise_position_error(*args: object, **kwargs: object) -> object:
        raise RuntimeError("position lifecycle unavailable")

    monkeypatch.setattr(
        runner_module,
        "build_position_state_from_execution_report",
        raise_position_error,
    )

    result = _run_fixture(fixture, SetupModel.UNICORN)

    assert result.failure_stage == ReplayStage.POSITION
    assert (
        result.skip_reason
        == "[position] position lifecycle raised RuntimeError: position lifecycle unavailable"
    )
    assert result.execution_report is not None
    assert result.execution_report.status == ExecutionReportStatus.FILLED
    assert result.position_state is None
    assert result.trade_review is None
    assert result.audit_summary.stage("execution").status == ReplayStageStatus.PASS
    assert result.audit_summary.stage("position").status == ReplayStageStatus.MISSING


def test_review_builder_error_reports_review_stage(monkeypatch: pytest.MonkeyPatch) -> None:
    fixture = m1_unicorn_bullish_replay_fixture()

    def raise_review_error(*args: object, **kwargs: object) -> object:
        raise RuntimeError("review builder unavailable")

    monkeypatch.setattr(runner_module, "build_trade_review_skeleton", raise_review_error)

    result = _run_fixture(fixture, SetupModel.UNICORN)

    assert result.failure_stage == ReplayStage.REVIEW
    assert (
        result.skip_reason
        == "[review] trade review raised RuntimeError: review builder unavailable"
    )
    assert result.execution_report is not None
    assert result.position_state is not None
    assert result.position_state.status == PositionStatus.OPEN
    assert result.trade_review is None
    assert result.audit_summary.stage("position").status == ReplayStageStatus.PASS
    assert result.audit_summary.stage("review").status == ReplayStageStatus.MISSING


def _step(sequence: int, candle: Candle) -> M1ClosedBarInput:
    return m1_closed_bar_input_from_candle(sequence, candle)


def _closed_bar_as_of(candle: Candle) -> datetime:
    return m1_closed_bar_as_of(candle)


def _object_status(value: SetupDecision | PositionState | None) -> str | None:
    if value is None:
        return None
    return str(value.status.value)


def _boundary(result: M1BarDrivenCandleResult) -> object:
    return project_m1_replay_business_boundary(result)


def _build_structured_setup_evidence_plan(
    snapshot: MarketStateSnapshot,
    *,
    setup_model: SetupModel,
) -> TradingPlan:
    direction = snapshot.structure_map.current_direction
    assert direction in {Direction.BULLISH, Direction.BEARISH}
    draw_on_liquidity = (
        snapshot.liquidity_map.nearest_ssl
        if direction == Direction.BEARISH
        else snapshot.liquidity_map.nearest_bsl
    )
    weekly_profile = (
        WeeklyProfile.II_CLASSIC_TUESDAY_HIGH
        if direction == Direction.BEARISH
        else WeeklyProfile.I_CLASSIC_TUESDAY_LOW
    )
    daily_profile = (
        DailyProfile.T2_TREND_BEARISH_OHLC
        if direction == Direction.BEARISH
        else DailyProfile.T1_TREND_BULLISH_OLHC
    )
    build_result = build_trading_plan_from_profile_inputs(
        snapshot=snapshot,
        profile_input=ProfileNarrativeInput(
            generated_at=snapshot.as_of,
            directional_bias=direction,
            draw_on_liquidity=draw_on_liquidity,
            confidence=0.8,
            weekly_profile=weekly_profile,
            daily_profile=daily_profile,
            session_state=SessionState(
                session="NY",
                permission=SessionPermission.ALLOWED,
                direction=direction,
                reason="deterministic ES/YM setup evidence input",
            ),
            market_regime=MarketRegime.TRENDING,
            reasoning="deterministic ES/YM setup evidence input",
        ),
        risk_budget=RiskBudget(
            max_risk_pct_per_trade=Decimal("1"),
            max_daily_loss_pct=Decimal("3"),
            max_open_positions=1,
            allow_new_positions=True,
        ),
        allowed_setups=[setup_model],
        required_setups=[setup_model],
        current_session="NY",
        allowed_sessions=["NY"],
    )
    assert build_result.accepted
    assert build_result.plan is not None
    return build_result.plan


def _run_fixture(
    fixture: ReplayFixture,
    setup_model: SetupModel,
    *,
    plan_factory: PlanFactory | None = None,
    flow_runner: TradingFlowRunner | None = None,
) -> M1BarDrivenCandleResult:
    snapshot = fixture.build_snapshot()
    final_candle = fixture.candle_series.candles[-1]

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot:
        assert candle == final_candle
        assert closed_candles[-1] == final_candle
        return snapshot

    def default_plan_factory(current_snapshot: MarketStateSnapshot) -> TradingPlan:
        return fixture.build_trading_plan(current_snapshot)

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=plan_factory or default_plan_factory,
        replay_metadata=_metadata(fixture),
        setup_model=setup_model,
        flow_runner=flow_runner,
    )
    return runner.process_candle(
        final_candle,
        history=fixture.candle_series.candles[:-1],
    )


def _metadata(fixture: ReplayFixture) -> M1BarDrivenReplayMetadata:
    return M1BarDrivenReplayMetadata(
        replay_source_id=fixture.replay_source_id,
        replay_scenario_id=fixture.replay_scenario_id,
        replay_source_path=str(fixture.replay_source_path),
        candle_series_id=fixture.candle_series.id,
    )


def _multitimeframe_snapshot() -> tuple[CandleSeries, MarketStateSnapshot, M1UnicornReplayFixture]:
    series = build_offline_htf_m1_candle_series()
    recent_candles = build_offline_htf_recent_candles(series)
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = build_market_state_snapshot(
        symbol=series.symbol,
        as_of=OFFLINE_HTF_AGGREGATION_AS_OF,
        base_timeframe=Timeframe.M1,
        data_watermark=series.candles[-1].ts_utc,
        events=fixture.detector_events,
        recent_candles=recent_candles,
    )
    return series, snapshot, fixture


def _executable_multitimeframe_snapshot() -> (
    tuple[
        CandleSeries,
        MarketStateSnapshot,
        M1UnicornReplayFixture,
    ]
):
    source = build_offline_htf_m1_candle_series()
    candles = tuple(
        candle.model_copy(
            update={
                "open": Decimal("18400"),
                "high": Decimal("18500"),
                "low": Decimal("18300"),
                "close": Decimal("18400.5"),
            }
        )
        for candle in source.candles
    )
    series = source.model_copy(update={"candles": candles})
    recent_candles = build_offline_htf_recent_candles(series)
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = build_market_state_snapshot(
        symbol=series.symbol,
        as_of=OFFLINE_HTF_AGGREGATION_AS_OF,
        base_timeframe=Timeframe.M1,
        data_watermark=series.candles[-1].ts_utc,
        events=fixture.detector_events,
        recent_candles=recent_candles,
    )
    return series, snapshot, fixture


def _run_multitimeframe_plan_guard(
    series: CandleSeries,
    snapshot: MarketStateSnapshot,
    fixture: M1UnicornReplayFixture,
    plan: TradingPlan,
) -> M1BarDrivenCandleResult:
    def flow_runner(
        snapshot: MarketStateSnapshot,
        plan: TradingPlan | None,
        *,
        account_equity: Decimal | None,
        open_positions: int,
        current_daily_loss_pct: Decimal,
        current_session: str | None,
        decided_at: datetime | None,
    ) -> UnicornTradingFlowResult:
        raise AssertionError("trading flow must not be called for invalid plan")

    runner = M1BarDrivenRunner(
        snapshot_provider=lambda candle, closed_candles: snapshot,
        plan_provider=lambda current_snapshot: plan,
        replay_metadata=_metadata(fixture),
        required_snapshot_timeframes=MTF_REQUIRED_TIMEFRAMES,
        flow_runner=flow_runner,
    )
    return runner.process_candle(series.candles[-1], history=series.candles[:-1])


def _first_event_ref(snapshot: MarketStateSnapshot, family: EventFamily) -> EntityRef:
    for event in snapshot.active_events:
        if event.family == family:
            return event.ref
    raise AssertionError(f"snapshot missing {family.value} event")


def _with_order_status(order_intent: OrderIntent, status: OrderIntentStatus) -> OrderIntent:
    payload = order_intent.model_dump()
    payload["status"] = status
    return OrderIntent(**payload)
