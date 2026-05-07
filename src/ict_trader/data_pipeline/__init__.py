"""Market data pipeline — models, DataSource, storage, aggregator."""

from .aggregator import AggregationError, aggregate_batch, bucket_start, update_realtime
from .bar_pipeline_runner import BarPipelineRunner, StepHandler
from .jsonl_candle_fetcher import JsonlCandleFixtureSummary, JsonlCandleRangeFetcher
from .models import Candle, CandleSeries, OHLCVQuery, Timeframe
from .recorded_live_source import (
    AcceleratedPacing,
    AsFastAsPossiblePacing,
    CandleRangeFetcher,
    ClosedBarSource,
    PacingClock,
    RealPacingClock,
    RealTimePacing,
    RecordedLiveCandleSource,
    RecordedLiveDataError,
    RecordedLivePacing,
    RecordedLiveReplayConfig,
    ReplayControl,
    build_recorded_live_source,
)
from .source.base import (
    DataSource,
    DataSourceConnectionError,
    DataSourceDataError,
    DataSourceError,
)
from .source.closed_bar import (
    ClosedBarFailurePolicy,
    ClosedBarSourceError,
    ClosedBarSourceStep,
    ClosedBarSourceStream,
    async_iter_closed_bar_source_steps_from_candles,
    closed_bar_as_of,
    iter_closed_bar_source_steps_from_candles,
)
from .source.local_historical import (
    LocalHistoricalBarStream,
    LocalHistoricalCandleDataset,
    LocalHistoricalCandleSource,
    LocalHistoricalClosedBarPolicy,
    LocalHistoricalDataError,
    LocalHistoricalDatasetNotFoundError,
    LocalHistoricalReplayBar,
)
from .source.recorded_external import (
    RecordedExternalCandleDataset,
    RecordedExternalCandleSource,
    RecordedExternalDataError,
    RecordedExternalDatasetNotFoundError,
)
from .source.replay_fixture import (
    LocalReplayCandleFixtureSource,
    ReplayCandleFixture,
    ReplayFixtureScenarioNotFoundError,
    ReplayFixtureSourceError,
)
from .source.tv_mcp import RealtimePollConfig, TVMCPDataSource
from .storage.parquet import ParquetStore

__all__ = [
    "AcceleratedPacing",
    "AggregationError",
    "AsFastAsPossiblePacing",
    "BarPipelineRunner",
    "Candle",
    "CandleRangeFetcher",
    "CandleSeries",
    "ClosedBarFailurePolicy",
    "ClosedBarSource",
    "ClosedBarSourceError",
    "ClosedBarSourceStep",
    "ClosedBarSourceStream",
    "DataSource",
    "DataSourceConnectionError",
    "DataSourceDataError",
    "DataSourceError",
    "JsonlCandleFixtureSummary",
    "JsonlCandleRangeFetcher",
    "LocalHistoricalBarStream",
    "LocalHistoricalCandleDataset",
    "LocalHistoricalCandleSource",
    "LocalHistoricalClosedBarPolicy",
    "LocalHistoricalDataError",
    "LocalHistoricalDatasetNotFoundError",
    "LocalHistoricalReplayBar",
    "LocalReplayCandleFixtureSource",
    "OHLCVQuery",
    "PacingClock",
    "ParquetStore",
    "RealPacingClock",
    "RealTimePacing",
    "RealtimePollConfig",
    "RecordedExternalCandleDataset",
    "RecordedExternalCandleSource",
    "RecordedExternalDataError",
    "RecordedExternalDatasetNotFoundError",
    "RecordedLiveCandleSource",
    "RecordedLiveDataError",
    "RecordedLivePacing",
    "RecordedLiveReplayConfig",
    "ReplayCandleFixture",
    "ReplayControl",
    "ReplayFixtureScenarioNotFoundError",
    "ReplayFixtureSourceError",
    "StepHandler",
    "TVMCPDataSource",
    "Timeframe",
    "aggregate_batch",
    "async_iter_closed_bar_source_steps_from_candles",
    "bucket_start",
    "build_recorded_live_source",
    "closed_bar_as_of",
    "iter_closed_bar_source_steps_from_candles",
    "update_realtime",
]
