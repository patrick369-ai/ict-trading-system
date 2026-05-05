"""Local offline smoke command for M1 entry setup runner wiring."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from ..core import SetupModel
from ..data_pipeline import (
    ClosedBarSourceStream,
    LocalHistoricalCandleDataset,
    LocalHistoricalCandleSource,
    LocalHistoricalDataError,
    closed_bar_as_of,
)
from ..data_pipeline.models import Candle, CandleSeries
from ..entry_engine.models import TradeCandidate
from ..execution_engine.models import ExecutionReport
from ..market_state import build_detector_backed_snapshot
from ..market_state.models import MarketStateSnapshot
from ..market_structure import Direction, EntityRef, MarketStructureInputError
from ..order_engine.models import OrderIntent
from ..planning import (
    DailyProfile,
    DeterministicTradingPlanProvider,
    MarketRegime,
    ProfileNarrativeInput,
    RiskBudget,
    SessionPermission,
    SessionState,
    TradingPlan,
    TradingPlanProviderResult,
    TradingPlanSourceKind,
    WeeklyProfile,
)
from ..risk_engine.models import RiskDecision
from ..setup_engine.models import SetupDecision
from ..trade_manager.models import PositionState, TradeReview
from .closed_bar_adapter import m1_closed_bar_inputs_from_source_stream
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


class EntrySetupReplaySource(StrEnum):
    """Replay candle sources supported by the local smoke command."""

    FIXTURE = "fixture"
    LOCAL_HISTORICAL = "local_historical"


class EntrySetupSnapshotSource(StrEnum):
    """Snapshot provider sources supported by the local smoke command."""

    DETECTOR = "detector"
    FIXTURE = "fixture"
    NONE = "none"


class EntrySetupPlanSource(StrEnum):
    """TradingPlan provider sources supported by the local smoke command."""

    FIXTURE = "fixture"
    STRUCTURED = "structured"
    NONE = "none"


class EntrySetupRunnerMode(StrEnum):
    """Runner orchestration modes supported by the local smoke command."""

    BATCH = "batch"
    PSEUDO_LIVE = "pseudo_live"


class EntrySetupSmokeSummary(BaseModel):
    """Machine-readable summary for CLI and QA gates."""

    model_config = ConfigDict(frozen=True)

    setup: EntrySetup
    scenario_id: str
    replay_source_kind: EntrySetupReplaySource = EntrySetupReplaySource.FIXTURE
    replay_provider: str = "repo_fixture"
    replay_source_id: str
    replay_source_path: str
    manifest_path: str | None = None
    data_slice_id: str | None = None
    data_slice_paths: tuple[str, ...] = Field(default_factory=tuple)
    snapshot_source: EntrySetupSnapshotSource = EntrySetupSnapshotSource.FIXTURE
    snapshot_provider: str | None = None
    snapshot_source_id: str | None = None
    snapshot_source_path: str | None = None
    plan_source: EntrySetupPlanSource = EntrySetupPlanSource.FIXTURE
    plan_provider: str | None = None
    plan_source_id: str | None = None
    plan_source_path: str | None = None
    plan_build_status: str | None = None
    plan_rejection_reasons: list[str] = Field(default_factory=list)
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
    @property
    def replay_source_id(self) -> str: ...

    @property
    def replay_scenario_id(self) -> str: ...

    @property
    def replay_source_path(self) -> Path: ...

    @property
    def candle_series(self) -> CandleSeries: ...

    def build_snapshot(self) -> MarketStateSnapshot: ...

    def build_trading_plan(self, snapshot: MarketStateSnapshot) -> TradingPlan: ...


@dataclass(frozen=True)
class _EntrySetupSmokeContext:
    setup: EntrySetup
    scenario_id: str
    replay_source_kind: EntrySetupReplaySource
    replay_provider: str
    replay_source_id: str
    replay_source_path: Path
    manifest_path: Path | None
    data_slice_id: str | None
    data_slice_paths: tuple[Path, ...]
    snapshot_source: EntrySetupSnapshotSource
    snapshot_provider: str | None
    snapshot_source_id: str | None
    snapshot_source_path: Path | None
    plan_source: EntrySetupPlanSource
    plan_provider: str | None
    plan_source_id: str | None
    plan_source_path: Path | None
    candle_series: CandleSeries
    candles: tuple[Candle, ...]
    fixture: _EntrySetupReplayFixture | None = None


@dataclass(frozen=True)
class _EntrySetupSmokeRun:
    result: M1BarDrivenCandleResult
    plan_build_status: str | None = None
    plan_rejection_reasons: tuple[str, ...] = ()


def run_entry_setup_smoke(
    setup: EntrySetup | str,
    *,
    replay_source: EntrySetupReplaySource | str = EntrySetupReplaySource.FIXTURE,
    manifest_path: Path | str | None = None,
    dataset_id: str | None = None,
    snapshot_source: EntrySetupSnapshotSource | str | None = None,
    plan_source: EntrySetupPlanSource | str | None = None,
    runner_mode: EntrySetupRunnerMode | str = EntrySetupRunnerMode.BATCH,
) -> EntrySetupSmokeSummary:
    """Run one repo-local fixture through the public M1 bar-driven runner."""

    setup_choice = EntrySetup(setup)
    replay_source_choice = EntrySetupReplaySource(replay_source)
    snapshot_source_choice = _resolve_snapshot_source(replay_source_choice, snapshot_source)
    plan_source_choice = _resolve_plan_source(replay_source_choice, plan_source)
    runner_mode_choice = EntrySetupRunnerMode(runner_mode)
    try:
        context = _load_context(
            setup_choice,
            replay_source=replay_source_choice,
            manifest_path=manifest_path,
            dataset_id=dataset_id,
            snapshot_source=snapshot_source_choice,
            plan_source=plan_source_choice,
        )
    except LocalHistoricalDataError as exc:
        if replay_source_choice != EntrySetupReplaySource.LOCAL_HISTORICAL:
            raise
        return _build_data_failure_summary(
            setup_choice,
            replay_source=replay_source_choice,
            manifest_path=manifest_path,
            dataset_id=dataset_id,
            snapshot_source=snapshot_source_choice,
            plan_source=plan_source_choice,
            skip_reason=str(exc),
        )

    try:
        run = _run_context(context, runner_mode=runner_mode_choice)
    except MarketStructureInputError as exc:
        return _build_context_data_failure_summary(context, _data_skip_reason(str(exc)))
    return _build_summary(context, run)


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


def _load_context(
    setup: EntrySetup,
    *,
    replay_source: EntrySetupReplaySource,
    manifest_path: Path | str | None,
    dataset_id: str | None,
    snapshot_source: EntrySetupSnapshotSource,
    plan_source: EntrySetupPlanSource,
) -> _EntrySetupSmokeContext:
    if replay_source == EntrySetupReplaySource.FIXTURE:
        fixture = _load_fixture(setup)
        return _fixture_context(
            setup,
            fixture=fixture,
            snapshot_source=snapshot_source,
            plan_source=plan_source,
        )
    return _local_historical_context(
        setup,
        manifest_path=manifest_path,
        dataset_id=dataset_id,
        snapshot_source=snapshot_source,
        plan_source=plan_source,
    )


def _fixture_context(
    setup: EntrySetup,
    *,
    fixture: _EntrySetupReplayFixture,
    snapshot_source: EntrySetupSnapshotSource,
    plan_source: EntrySetupPlanSource,
) -> _EntrySetupSmokeContext:
    provider_name = _fixture_provider_name(setup)
    return _EntrySetupSmokeContext(
        setup=setup,
        scenario_id=fixture.replay_scenario_id,
        replay_source_kind=EntrySetupReplaySource.FIXTURE,
        replay_provider=provider_name,
        replay_source_id=fixture.replay_source_id,
        replay_source_path=fixture.replay_source_path,
        manifest_path=None,
        data_slice_id=fixture.replay_scenario_id,
        data_slice_paths=(fixture.replay_source_path,),
        snapshot_source=snapshot_source,
        snapshot_provider=_snapshot_provider_name(setup, snapshot_source),
        snapshot_source_id=fixture.replay_scenario_id
        if snapshot_source != EntrySetupSnapshotSource.NONE
        else None,
        snapshot_source_path=fixture.replay_source_path
        if snapshot_source != EntrySetupSnapshotSource.NONE
        else None,
        plan_source=plan_source,
        plan_provider=_plan_provider_name(setup, plan_source),
        plan_source_id=_plan_source_id(setup, fixture.replay_scenario_id, plan_source),
        plan_source_path=fixture.replay_source_path
        if plan_source != EntrySetupPlanSource.NONE
        else None,
        candle_series=fixture.candle_series,
        candles=tuple(fixture.candle_series.candles),
        fixture=fixture,
    )


def _local_historical_context(
    setup: EntrySetup,
    *,
    manifest_path: Path | str | None,
    dataset_id: str | None,
    snapshot_source: EntrySetupSnapshotSource,
    plan_source: EntrySetupPlanSource,
) -> _EntrySetupSmokeContext:
    manifest = Path(manifest_path) if manifest_path is not None else _default_manifest_path()
    requested_dataset_id = dataset_id or _default_realdata_dataset_id()
    source = LocalHistoricalCandleSource(manifest)
    dataset = source.load_dataset(requested_dataset_id)
    stream = source.load_bar_stream(requested_dataset_id)
    candles = tuple(stream.iter_candles())
    fixture = (
        _load_fixture_for_dataset(setup, dataset)
        if snapshot_source == EntrySetupSnapshotSource.FIXTURE
        or plan_source == EntrySetupPlanSource.FIXTURE
        else None
    )
    return _EntrySetupSmokeContext(
        setup=setup,
        scenario_id=dataset.dataset_id,
        replay_source_kind=EntrySetupReplaySource.LOCAL_HISTORICAL,
        replay_provider="ict_trader.data_pipeline.LocalHistoricalCandleSource.load_bar_stream",
        replay_source_id=stream.source_id,
        replay_source_path=dataset.source_path,
        manifest_path=dataset.source_path,
        data_slice_id=dataset.dataset_id,
        data_slice_paths=_local_historical_data_paths(dataset.source_path, dataset.dataset_id),
        snapshot_source=snapshot_source,
        snapshot_provider=_snapshot_provider_name(setup, snapshot_source),
        snapshot_source_id=_snapshot_source_id(dataset, fixture, snapshot_source),
        snapshot_source_path=_snapshot_source_path(dataset, fixture, snapshot_source),
        plan_source=plan_source,
        plan_provider=_plan_provider_name(setup, plan_source),
        plan_source_id=_plan_source_id(setup, dataset.dataset_id, plan_source),
        plan_source_path=_plan_source_path(dataset, fixture, plan_source),
        candle_series=stream.series,
        candles=candles,
        fixture=fixture,
    )


def _load_fixture_for_dataset(
    setup: EntrySetup,
    dataset: LocalHistoricalCandleDataset,
) -> _EntrySetupReplayFixture:
    try:
        from tests.fixtures.m1_ote_replay import m1_ote_bullish_replay_fixture
        from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "entry setup smoke requires repo-local tests.fixtures replay data"
        ) from exc

    if setup == EntrySetup.UNICORN:
        return m1_unicorn_bullish_replay_fixture(dataset)
    return m1_ote_bullish_replay_fixture(dataset)


def _run_context(
    context: _EntrySetupSmokeContext,
    *,
    runner_mode: EntrySetupRunnerMode,
) -> _EntrySetupSmokeRun:
    fixture_snapshot: MarketStateSnapshot | None = (
        context.fixture.build_snapshot()
        if (
            context.fixture is not None
            and context.snapshot_source == EntrySetupSnapshotSource.FIXTURE
        )
        else None
    )
    detector_snapshot: MarketStateSnapshot | None = (
        build_detector_backed_snapshot(context.candles)
        if context.snapshot_source == EntrySetupSnapshotSource.DETECTOR
        else None
    )
    final_candle = context.candles[-1]

    def snapshot_provider(
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        if candle.ts_utc != final_candle.ts_utc:
            return None
        if context.snapshot_source == EntrySetupSnapshotSource.DETECTOR:
            return detector_snapshot
        return fixture_snapshot

    plan_results: list[TradingPlanProviderResult] = []

    def plan_provider(current_snapshot: MarketStateSnapshot) -> TradingPlan | None:
        if context.plan_source == EntrySetupPlanSource.NONE:
            return None
        if context.plan_source == EntrySetupPlanSource.FIXTURE:
            if context.fixture is None:
                return None
            return context.fixture.build_trading_plan(current_snapshot)

        provider = _structured_plan_provider(context, current_snapshot)
        provider_result = provider.build(current_snapshot)
        plan_results.append(provider_result)
        return provider_result.plan

    runner = M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=plan_provider,
        replay_metadata=_metadata(context),
        setup_model=context.setup.setup_model,
    )
    if runner_mode == EntrySetupRunnerMode.PSEUDO_LIVE:
        run_result = runner.run_pseudo_live(
            m1_closed_bar_inputs_from_source_stream(_closed_bar_source_stream(context))
        )
    else:
        run_result = runner.run(context.candles)
    result = run_result.last_result
    if result is None:
        raise RuntimeError("entry setup smoke fixture did not produce replay results")
    provider_result = plan_results[-1] if plan_results else None
    return _EntrySetupSmokeRun(
        result=result,
        plan_build_status=provider_result.status.value if provider_result is not None else None,
        plan_rejection_reasons=tuple(
            provider_result.rejection_reasons if provider_result is not None else ()
        ),
    )


def _closed_bar_source_stream(context: _EntrySetupSmokeContext) -> ClosedBarSourceStream:
    final_candle = context.candles[-1]
    return ClosedBarSourceStream(
        source_id=context.replay_source_id,
        source_path=context.replay_source_path,
        dataset_id=context.data_slice_id or context.scenario_id,
        as_of=closed_bar_as_of(final_candle),
        final_data_watermark=final_candle.ts_utc,
        series=context.candle_series,
    )


def _metadata(context: _EntrySetupSmokeContext) -> M1BarDrivenReplayMetadata:
    return M1BarDrivenReplayMetadata(
        replay_source_id=context.replay_source_id,
        replay_scenario_id=context.scenario_id,
        replay_source_path=str(context.replay_source_path),
        candle_series_id=context.candle_series.id,
    )


def _build_summary(
    context: _EntrySetupSmokeContext,
    run: _EntrySetupSmokeRun,
) -> EntrySetupSmokeSummary:
    result = run.result
    return EntrySetupSmokeSummary(
        setup=context.setup,
        scenario_id=context.scenario_id,
        replay_source_kind=context.replay_source_kind,
        replay_provider=context.replay_provider,
        replay_source_id=context.replay_source_id,
        replay_source_path=str(context.replay_source_path),
        manifest_path=_path_str(context.manifest_path),
        data_slice_id=context.data_slice_id,
        data_slice_paths=tuple(str(path) for path in context.data_slice_paths),
        snapshot_source=context.snapshot_source,
        snapshot_provider=context.snapshot_provider,
        snapshot_source_id=context.snapshot_source_id,
        snapshot_source_path=_path_str(context.snapshot_source_path),
        plan_source=context.plan_source,
        plan_provider=context.plan_provider,
        plan_source_id=context.plan_source_id,
        plan_source_path=_path_str(context.plan_source_path),
        plan_build_status=run.plan_build_status,
        plan_rejection_reasons=list(run.plan_rejection_reasons),
        symbol=(
            result.snapshot.symbol
            if result.snapshot is not None
            else result.processed_candle.symbol
        ),
        as_of=result.snapshot.as_of if result.snapshot is not None else None,
        failure_stage=_stage(result.failure_stage),
        skip_reason=_structured_plan_skip_reason(context, run, result),
        setup_decision_status=_status(result.setup_decision),
        candidate_id=_object_id(result.trade_candidate),
        risk_status=_status(result.risk_decision),
        order_status=_status(result.order_intent),
        execution_status=_status(result.execution_report),
        position_status=_status(result.position_state),
        review_id=_object_id(result.trade_review),
        audit_stage_statuses=result.audit_summary.stage_statuses(),
        audit_stage_subject_statuses=_subject_statuses(context, result),
        flow_rejection_reasons=list(result.flow_rejection_reasons),
    )


def _build_data_failure_summary(
    setup: EntrySetup,
    *,
    replay_source: EntrySetupReplaySource,
    manifest_path: Path | str | None,
    dataset_id: str | None,
    snapshot_source: EntrySetupSnapshotSource,
    plan_source: EntrySetupPlanSource,
    skip_reason: str,
) -> EntrySetupSmokeSummary:
    manifest = Path(manifest_path) if manifest_path is not None else _default_manifest_path()
    data_slice_id = dataset_id or _default_realdata_dataset_id()
    return EntrySetupSmokeSummary(
        setup=setup,
        scenario_id=data_slice_id,
        replay_source_kind=replay_source,
        replay_provider="ict_trader.data_pipeline.LocalHistoricalCandleSource.load_bar_stream",
        replay_source_id="local_historical:unloaded",
        replay_source_path=str(manifest),
        manifest_path=str(manifest),
        data_slice_id=data_slice_id,
        snapshot_source=snapshot_source,
        snapshot_provider=_snapshot_provider_name(setup, snapshot_source),
        snapshot_source_id=data_slice_id
        if snapshot_source == EntrySetupSnapshotSource.DETECTOR
        else None,
        snapshot_source_path=str(manifest)
        if snapshot_source == EntrySetupSnapshotSource.DETECTOR
        else None,
        plan_source=plan_source,
        plan_provider=_plan_provider_name(setup, plan_source),
        plan_source_id=_plan_source_id(setup, data_slice_id, plan_source),
        plan_source_path=str(manifest) if plan_source != EntrySetupPlanSource.NONE else None,
        failure_stage=ReplayStage.DATA.value,
        skip_reason=_data_skip_reason(skip_reason),
        audit_stage_statuses={
            "data": "fail",
            "snapshot": "missing",
            "plan": "missing",
            "setup": "missing",
            "risk": "missing",
            "order": "missing",
            "execution": "not_applicable",
            "position": "not_applicable",
            "review": "not_applicable",
        },
        audit_stage_subject_statuses={
            "data": "unloaded",
            "snapshot": None,
            "plan": None,
            "setup": None,
            "risk": None,
            "order": None,
            "execution": "not_run",
            "position": "not_run",
            "review": "not_run",
        },
    )


def _build_context_data_failure_summary(
    context: _EntrySetupSmokeContext,
    skip_reason: str,
) -> EntrySetupSmokeSummary:
    return EntrySetupSmokeSummary(
        setup=context.setup,
        scenario_id=context.scenario_id,
        replay_source_kind=context.replay_source_kind,
        replay_provider=context.replay_provider,
        replay_source_id=context.replay_source_id,
        replay_source_path=str(context.replay_source_path),
        manifest_path=_path_str(context.manifest_path),
        data_slice_id=context.data_slice_id,
        data_slice_paths=tuple(str(path) for path in context.data_slice_paths),
        snapshot_source=context.snapshot_source,
        snapshot_provider=context.snapshot_provider,
        snapshot_source_id=context.snapshot_source_id,
        snapshot_source_path=_path_str(context.snapshot_source_path),
        plan_source=context.plan_source,
        plan_provider=context.plan_provider,
        plan_source_id=context.plan_source_id,
        plan_source_path=_path_str(context.plan_source_path),
        symbol=context.candle_series.symbol,
        failure_stage=ReplayStage.DATA.value,
        skip_reason=_data_skip_reason(skip_reason),
        audit_stage_statuses={
            "data": "fail",
            "snapshot": "missing",
            "plan": "missing",
            "setup": "missing",
            "risk": "missing",
            "order": "missing",
            "execution": "not_applicable",
            "position": "not_applicable",
            "review": "not_applicable",
        },
        audit_stage_subject_statuses={
            "data": context.replay_source_kind.value,
            "snapshot": None,
            "plan": None,
            "setup": None,
            "risk": None,
            "order": None,
            "execution": "not_run",
            "position": "not_run",
            "review": "not_run",
        },
    )


def _data_skip_reason(reason: str) -> str:
    if reason.startswith("[data]"):
        return reason
    return f"[data] {reason}"


def _resolve_snapshot_source(
    replay_source: EntrySetupReplaySource,
    value: EntrySetupSnapshotSource | str | None,
) -> EntrySetupSnapshotSource:
    if value is not None:
        return EntrySetupSnapshotSource(value)
    if replay_source == EntrySetupReplaySource.FIXTURE:
        return EntrySetupSnapshotSource.FIXTURE
    return EntrySetupSnapshotSource.DETECTOR


def _resolve_plan_source(
    replay_source: EntrySetupReplaySource,
    value: EntrySetupPlanSource | str | None,
) -> EntrySetupPlanSource:
    if value is not None:
        return EntrySetupPlanSource(value)
    if replay_source == EntrySetupReplaySource.FIXTURE:
        return EntrySetupPlanSource.FIXTURE
    return EntrySetupPlanSource.NONE


def _default_manifest_path() -> Path:
    try:
        from tests.fixtures.m1_replay_data import M1_LOCAL_HISTORICAL_MANIFEST_PATH
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "local historical replay source requires repo-local tests.fixtures replay data"
        ) from exc
    return M1_LOCAL_HISTORICAL_MANIFEST_PATH


def _default_realdata_dataset_id() -> str:
    try:
        from tests.fixtures.m1_replay_data import M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "local historical replay source requires repo-local tests.fixtures replay data"
        ) from exc
    return M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID


def _local_historical_data_paths(manifest_path: Path, dataset_id: str) -> tuple[Path, ...]:
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ()
    datasets = payload.get("datasets")
    if not isinstance(datasets, list):
        return ()
    for dataset in datasets:
        if not isinstance(dataset, dict) or dataset.get("dataset_id") != dataset_id:
            continue
        files = dataset.get("files")
        if not isinstance(files, list):
            return ()
        paths: list[Path] = []
        for file_entry in files:
            if not isinstance(file_entry, dict):
                continue
            raw_path = file_entry.get("path")
            if not isinstance(raw_path, str):
                continue
            paths.append(manifest_path.parent / raw_path)
        return tuple(paths)
    return ()


def _fixture_provider_name(setup: EntrySetup) -> str:
    if setup == EntrySetup.UNICORN:
        return "tests.fixtures.m1_unicorn_replay.m1_unicorn_bullish_replay_fixture"
    return "tests.fixtures.m1_ote_replay.m1_ote_bullish_replay_fixture"


def _snapshot_source_id(
    dataset: LocalHistoricalCandleDataset,
    fixture: _EntrySetupReplayFixture | None,
    snapshot_source: EntrySetupSnapshotSource,
) -> str | None:
    if snapshot_source == EntrySetupSnapshotSource.DETECTOR:
        return dataset.dataset_id
    if snapshot_source == EntrySetupSnapshotSource.FIXTURE and fixture is not None:
        return fixture.replay_scenario_id
    return None


def _snapshot_source_path(
    dataset: LocalHistoricalCandleDataset,
    fixture: _EntrySetupReplayFixture | None,
    snapshot_source: EntrySetupSnapshotSource,
) -> Path | None:
    if snapshot_source == EntrySetupSnapshotSource.DETECTOR:
        return dataset.source_path
    if snapshot_source == EntrySetupSnapshotSource.FIXTURE and fixture is not None:
        return fixture.replay_source_path
    return None


def _snapshot_provider_name(
    setup: EntrySetup,
    snapshot_source: EntrySetupSnapshotSource,
) -> str | None:
    if snapshot_source == EntrySetupSnapshotSource.DETECTOR:
        return "ict_trader.market_state.build_detector_backed_snapshot"
    if snapshot_source == EntrySetupSnapshotSource.FIXTURE:
        return f"{_fixture_provider_name(setup)}.build_snapshot"
    return None


def _plan_provider_name(
    setup: EntrySetup,
    plan_source: EntrySetupPlanSource,
) -> str | None:
    if plan_source == EntrySetupPlanSource.FIXTURE:
        return f"{_fixture_provider_name(setup)}.build_trading_plan"
    if plan_source == EntrySetupPlanSource.STRUCTURED:
        return "ict_trader.planning.DeterministicTradingPlanProvider"
    return None


def _plan_source_id(
    setup: EntrySetup,
    source_id: str,
    plan_source: EntrySetupPlanSource,
) -> str | None:
    if plan_source == EntrySetupPlanSource.FIXTURE:
        return source_id
    if plan_source == EntrySetupPlanSource.STRUCTURED:
        return f"{source_id}:structured-profile-input:{setup.value}"
    return None


def _plan_source_path(
    dataset: LocalHistoricalCandleDataset,
    fixture: _EntrySetupReplayFixture | None,
    plan_source: EntrySetupPlanSource,
) -> Path | None:
    if plan_source == EntrySetupPlanSource.FIXTURE and fixture is not None:
        return fixture.replay_source_path
    if plan_source == EntrySetupPlanSource.STRUCTURED:
        return dataset.source_path
    return None


def _structured_plan_provider(
    context: _EntrySetupSmokeContext,
    snapshot: MarketStateSnapshot,
) -> DeterministicTradingPlanProvider:
    direction = _structured_direction(snapshot)
    return DeterministicTradingPlanProvider.from_profile_input(
        profile_input=_structured_profile_input(snapshot, direction=direction),
        risk_budget=_structured_risk_budget(),
        allowed_setups=[context.setup.setup_model],
        required_setups=[context.setup.setup_model],
        current_session="NY",
        allowed_sessions=["NY"],
        source_kind=TradingPlanSourceKind.PROFILE_NARRATIVE_INPUT,
        source_id=context.plan_source_id
        or _plan_source_id(
            context.setup,
            context.scenario_id,
            EntrySetupPlanSource.STRUCTURED,
        )
        or context.scenario_id,
        source_path=_path_str(context.plan_source_path),
        source_version="entry_setup_smoke.structured.v1",
    )


def _structured_profile_input(
    snapshot: MarketStateSnapshot,
    *,
    direction: Direction,
) -> ProfileNarrativeInput:
    return ProfileNarrativeInput(
        generated_at=snapshot.as_of,
        directional_bias=direction,
        draw_on_liquidity=_structured_draw_on_liquidity(snapshot, direction),
        confidence=0.8,
        weekly_profile=_structured_weekly_profile(direction),
        daily_profile=_structured_daily_profile(direction),
        session_state=SessionState(
            session="NY",
            permission=SessionPermission.ALLOWED,
            direction=direction,
        ),
        market_regime=MarketRegime.TRENDING,
        reasoning="deterministic structured entry setup smoke input",
    )


def _structured_direction(snapshot: MarketStateSnapshot) -> Direction:
    direction = snapshot.structure_map.current_direction
    if direction in {Direction.BULLISH, Direction.BEARISH}:
        return direction
    return Direction.BULLISH


def _structured_draw_on_liquidity(
    snapshot: MarketStateSnapshot,
    direction: Direction,
) -> EntityRef | None:
    if direction == Direction.BEARISH:
        return snapshot.liquidity_map.nearest_ssl
    return snapshot.liquidity_map.nearest_bsl


def _structured_weekly_profile(direction: Direction) -> WeeklyProfile:
    if direction == Direction.BEARISH:
        return WeeklyProfile.II_CLASSIC_TUESDAY_HIGH
    return WeeklyProfile.I_CLASSIC_TUESDAY_LOW


def _structured_daily_profile(direction: Direction) -> DailyProfile:
    if direction == Direction.BEARISH:
        return DailyProfile.T2_TREND_BEARISH_OHLC
    return DailyProfile.T1_TREND_BULLISH_OLHC


def _structured_risk_budget() -> RiskBudget:
    return RiskBudget(
        max_risk_pct_per_trade=Decimal("1"),
        max_daily_loss_pct=Decimal("3"),
        max_open_positions=1,
        allow_new_positions=True,
    )


def _structured_plan_skip_reason(
    context: _EntrySetupSmokeContext,
    run: _EntrySetupSmokeRun,
    result: M1BarDrivenCandleResult,
) -> str | None:
    if (
        context.plan_source == EntrySetupPlanSource.STRUCTURED
        and result.failure_stage == ReplayStage.PLAN
        and run.plan_rejection_reasons
    ):
        return f"[plan] {'; '.join(run.plan_rejection_reasons)}"
    return result.skip_reason


def _path_str(path: Path | None) -> str | None:
    if path is None:
        return None
    return str(path)


def _subject_statuses(
    context: _EntrySetupSmokeContext,
    result: M1BarDrivenCandleResult,
) -> dict[str, str | None]:
    statuses = {stage.stage.value: stage.subject_status for stage in result.audit_summary.stages}
    if context.replay_source_kind == EntrySetupReplaySource.LOCAL_HISTORICAL:
        statuses[ReplayStage.DATA.value] = EntrySetupReplaySource.LOCAL_HISTORICAL.value
    return statuses


def _stage(stage: ReplayStage | None) -> str | None:
    if stage is None:
        return None
    return stage.value


def _status(
    value: SetupDecision | RiskDecision | OrderIntent | ExecutionReport | PositionState | None,
) -> str | None:
    if value is None:
        return None
    return value.status.value


def _object_id(value: TradeCandidate | TradeReview | None) -> str | None:
    if value is None:
        return None
    return str(value.id)


def _parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a local offline M1 entry setup smoke replay.")
    parser.add_argument(
        "--setup",
        choices=[setup.value for setup in EntrySetup],
        required=True,
        help="Entry setup fixture to run.",
    )
    parser.add_argument(
        "--replay-source",
        choices=[source.value for source in EntrySetupReplaySource],
        default=EntrySetupReplaySource.FIXTURE.value,
        help="Closed-bar candle source to drive M1BarDrivenRunner.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Local historical manifest path when --replay-source=local_historical.",
    )
    parser.add_argument(
        "--dataset-id",
        default=None,
        help="Local historical dataset_id when --replay-source=local_historical.",
    )
    parser.add_argument(
        "--snapshot-source",
        choices=[source.value for source in EntrySetupSnapshotSource],
        default=None,
        help=(
            "Snapshot provider source; defaults to fixture for fixture replay and "
            "detector for local historical replay."
        ),
    )
    parser.add_argument(
        "--plan-source",
        choices=[source.value for source in EntrySetupPlanSource],
        default=None,
        help=(
            "TradingPlan provider source; defaults to fixture for fixture replay and "
            "none for local historical replay."
        ),
    )
    parser.add_argument(
        "--runner-mode",
        choices=[mode.value for mode in EntrySetupRunnerMode],
        default=EntrySetupRunnerMode.BATCH.value,
        help="Run candles through direct batch or pseudo-live closed-bar orchestration.",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Emit one-line JSON instead of pretty-printed JSON.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    summary = run_entry_setup_smoke(
        args.setup,
        replay_source=args.replay_source,
        manifest_path=args.manifest,
        dataset_id=args.dataset_id,
        snapshot_source=args.snapshot_source,
        plan_source=args.plan_source,
        runner_mode=args.runner_mode,
    )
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
    "EntrySetupPlanSource",
    "EntrySetupReplaySource",
    "EntrySetupRunnerMode",
    "EntrySetupSnapshotSource",
    "EntrySetupSmokeSummary",
    "main",
    "run_entry_setup_smoke",
]
