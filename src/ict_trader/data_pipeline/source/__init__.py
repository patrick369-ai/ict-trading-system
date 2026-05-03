"""Market data source implementations."""

from .base import DataSource, DataSourceConnectionError, DataSourceDataError, DataSourceError
from .local_historical import (
    LocalHistoricalBarStream,
    LocalHistoricalCandleDataset,
    LocalHistoricalCandleSource,
    LocalHistoricalClosedBarPolicy,
    LocalHistoricalDataError,
    LocalHistoricalDatasetNotFoundError,
    LocalHistoricalReplayBar,
)
from .replay_fixture import (
    LocalReplayCandleFixtureSource,
    ReplayCandleFixture,
    ReplayFixtureScenarioNotFoundError,
    ReplayFixtureSourceError,
)
from .recorded_external import (
    RecordedExternalCandleDataset,
    RecordedExternalCandleSource,
    RecordedExternalDataError,
    RecordedExternalDatasetNotFoundError,
)
from .tv_mcp import RealtimePollConfig, TVMCPDataSource

__all__ = [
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
    "RealtimePollConfig",
    "RecordedExternalCandleDataset",
    "RecordedExternalCandleSource",
    "RecordedExternalDataError",
    "RecordedExternalDatasetNotFoundError",
    "ReplayCandleFixture",
    "ReplayFixtureScenarioNotFoundError",
    "ReplayFixtureSourceError",
    "TVMCPDataSource",
]
