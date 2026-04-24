"""DataSource Protocol — the contract every market-data backend honors.

Phase 1 has one implementation (``TVMCPDataSource``), Phase 11-13 will add
Databento and/or Tradovate. Signatures stay stable across those swaps so
higher layers (detectors, aggregator) do not care which backend is live.

``subscribe_realtime`` is reserved for C-rt — Stage C-hist only exercises
``get_historical_ohlcv``.
"""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from ..models import Candle, OHLCVQuery, Timeframe


class DataSourceError(Exception):
    """Base class for data source failures."""


class DataSourceConnectionError(DataSourceError):
    """Transport / upstream service unavailable."""


class DataSourceDataError(DataSourceError):
    """Upstream returned no data, malformed data, or validation failed."""


@runtime_checkable
class DataSource(Protocol):
    """Market data source Protocol — historical + realtime OHLCV."""

    @abstractmethod
    async def get_historical_ohlcv(self, query: OHLCVQuery) -> list[Candle]: ...

    @abstractmethod
    def subscribe_realtime(self, symbol: str, timeframe: Timeframe) -> AsyncIterator[Candle]: ...
