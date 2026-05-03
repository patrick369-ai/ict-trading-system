"""Market data pipeline — models, DataSource, storage, aggregator."""

from .aggregator import AggregationError, aggregate_batch, bucket_start, update_realtime
from .models import Candle, CandleSeries, OHLCVQuery, Timeframe
from .source.base import (
    DataSource,
    DataSourceConnectionError,
    DataSourceDataError,
    DataSourceError,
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
from .source.replay_fixture import (
    LocalReplayCandleFixtureSource,
    ReplayCandleFixture,
    ReplayFixtureScenarioNotFoundError,
    ReplayFixtureSourceError,
)
from .source.recorded_external import (
    RecordedExternalCandleDataset,
    RecordedExternalCandleSource,
    RecordedExternalDataError,
    RecordedExternalDatasetNotFoundError,
)
from .source.tv_mcp import RealtimePollConfig, TVMCPDataSource
from .storage.parquet import ParquetStore

__all__ = [
    "AggregationError",
    "Candle",
    "CandleSeries",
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
    "bucket_start",
    "update_realtime",
]
