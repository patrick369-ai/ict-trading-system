"""Market data pipeline — models, DataSource, storage, aggregator."""

from .aggregator import AggregationError, aggregate_batch, bucket_start, update_realtime
from .models import Candle, CandleSeries, OHLCVQuery, Timeframe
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
    "AggregationError",
    "Candle",
    "CandleSeries",
    "ClosedBarFailurePolicy",
    "ClosedBarSourceError",
    "ClosedBarSourceStep",
    "ClosedBarSourceStream",
    "DataSource",
    "DataSourceConnectionError",
    "DataSourceDataError",
    "DataSourceError",
    "LocalHistoricalBarStream",
    "LocalHistoricalCandleDataset",
    "LocalHistoricalCandleSource",
    "LocalHistoricalClosedBarPolicy",
    "LocalHistoricalDataError",
    "LocalHistoricalDatasetNotFoundError",
    "LocalHistoricalReplayBar",
    "LocalReplayCandleFixtureSource",
    "OHLCVQuery",
    "ParquetStore",
    "RealtimePollConfig",
    "RecordedExternalCandleDataset",
    "RecordedExternalCandleSource",
    "RecordedExternalDataError",
    "RecordedExternalDatasetNotFoundError",
    "ReplayCandleFixture",
    "ReplayFixtureScenarioNotFoundError",
    "ReplayFixtureSourceError",
    "TVMCPDataSource",
    "Timeframe",
    "aggregate_batch",
    "async_iter_closed_bar_source_steps_from_candles",
    "bucket_start",
    "closed_bar_as_of",
    "iter_closed_bar_source_steps_from_candles",
    "update_realtime",
]
