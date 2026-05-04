"""Shared M1 deterministic replay candle fixture source."""

from __future__ import annotations

from pathlib import Path

from ict_trader.data_pipeline import (
    LocalHistoricalBarStream,
    LocalHistoricalCandleDataset,
    LocalHistoricalCandleSource,
    LocalReplayCandleFixtureSource,
    RecordedExternalCandleDataset,
    RecordedExternalCandleSource,
    ReplayCandleFixture,
)
from ict_trader.market_structure import EntityRef

M1_REPLAY_CANDLE_FIXTURE_PATH = Path(__file__).parent / "replay_data" / "m1_replay_candles.json"
M1_LOCAL_HISTORICAL_MANIFEST_PATH = (
    Path(__file__).parent / "replay_data" / "local_historical_manifest.json"
)
M1_RECORDED_EXTERNAL_MARKET_DATA_MANIFEST_PATH = (
    Path(__file__).parent / "replay_data" / "recorded_external_manifest.json"
)
M1_USER_ES_06_26_REALDATA_SMOKE_SLICE_DATASET_ID = "m1-user-es-06-26-1m-realdata-smoke-slice"
M1_USER_ES_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID = (
    "m1-user-es-06-26-1m-realdata-unicorn-ote-setup-evidence-slice"
)
M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID = "m1-user-nq-06-26-1m-realdata-slice"
M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID = (
    "m1-user-nq-06-26-1m-realdata-bearish-mss-slice"
)
M1_USER_NQ_06_26_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID = (
    "m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice"
)
M1_USER_NQ_06_26_UNICORN_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID = (
    "m1-user-nq-06-26-1m-realdata-unicorn-setup-evidence-slice"
)
M1_USER_YM_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID = (
    "m1-user-ym-06-26-1m-realdata-unicorn-ote-setup-evidence-slice"
)
M1_USER_YM_06_26_REALDATA_SMOKE_SLICE_DATASET_ID = "m1-user-ym-06-26-1m-realdata-smoke-slice"


def load_m1_replay_candle_fixture(scenario_id: str) -> ReplayCandleFixture:
    return LocalReplayCandleFixtureSource(M1_REPLAY_CANDLE_FIXTURE_PATH).load_fixture(scenario_id)


def load_m1_local_historical_dataset(dataset_id: str) -> LocalHistoricalCandleDataset:
    return LocalHistoricalCandleSource(M1_LOCAL_HISTORICAL_MANIFEST_PATH).load_dataset(dataset_id)


def load_m1_local_historical_bar_stream(dataset_id: str) -> LocalHistoricalBarStream:
    return LocalHistoricalCandleSource(M1_LOCAL_HISTORICAL_MANIFEST_PATH).load_bar_stream(
        dataset_id
    )


def load_m1_recorded_external_dataset(dataset_id: str) -> RecordedExternalCandleDataset:
    return RecordedExternalCandleSource(
        M1_RECORDED_EXTERNAL_MARKET_DATA_MANIFEST_PATH
    ).load_dataset(dataset_id)


def candle_series_ref(
    fixture: ReplayCandleFixture | LocalHistoricalCandleDataset | RecordedExternalCandleDataset,
) -> EntityRef:
    return EntityRef(kind="candle_series", id=fixture.series.id, context="market_data")


__all__ = [
    "M1_LOCAL_HISTORICAL_MANIFEST_PATH",
    "M1_RECORDED_EXTERNAL_MARKET_DATA_MANIFEST_PATH",
    "M1_REPLAY_CANDLE_FIXTURE_PATH",
    "M1_USER_ES_06_26_REALDATA_SMOKE_SLICE_DATASET_ID",
    "M1_USER_ES_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID",
    "M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID",
    "M1_USER_NQ_06_26_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID",
    "M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID",
    "M1_USER_NQ_06_26_UNICORN_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID",
    "M1_USER_YM_06_26_REALDATA_SMOKE_SLICE_DATASET_ID",
    "M1_USER_YM_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID",
    "candle_series_ref",
    "load_m1_local_historical_bar_stream",
    "load_m1_local_historical_dataset",
    "load_m1_recorded_external_dataset",
    "load_m1_replay_candle_fixture",
]
