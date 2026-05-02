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
    LocalHistoricalCandleDataset,
    LocalHistoricalCandleSource,
    LocalHistoricalDataError,
    LocalHistoricalDatasetNotFoundError,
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
    "DataSource",
    "DataSourceConnectionError",
    "DataSourceDataError",
    "DataSourceError",
    "LocalHistoricalCandleDataset",
    "LocalHistoricalCandleSource",
    "LocalHistoricalDataError",
    "LocalHistoricalDatasetNotFoundError",
    "LocalReplayCandleFixtureSource",
    "OHLCVQuery",
    "ParquetStore",
    "RealtimePollConfig",
    "ReplayCandleFixture",
    "ReplayFixtureScenarioNotFoundError",
    "ReplayFixtureSourceError",
    "TVMCPDataSource",
    "Timeframe",
    "aggregate_batch",
    "bucket_start",
    "update_realtime",
]
