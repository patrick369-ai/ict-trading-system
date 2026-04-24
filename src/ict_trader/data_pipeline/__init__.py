"""Market data pipeline — models, DataSource, storage, aggregator."""

from .aggregator import AggregationError, aggregate_batch, bucket_start, update_realtime
from .models import Candle, OHLCVQuery, Timeframe
from .source.base import (
    DataSource,
    DataSourceConnectionError,
    DataSourceDataError,
    DataSourceError,
)
from .source.tv_mcp import RealtimePollConfig, TVMCPDataSource
from .storage.parquet import ParquetStore

__all__ = [
    "AggregationError",
    "Candle",
    "DataSource",
    "DataSourceConnectionError",
    "DataSourceDataError",
    "DataSourceError",
    "OHLCVQuery",
    "ParquetStore",
    "RealtimePollConfig",
    "TVMCPDataSource",
    "Timeframe",
    "aggregate_batch",
    "bucket_start",
    "update_realtime",
]
