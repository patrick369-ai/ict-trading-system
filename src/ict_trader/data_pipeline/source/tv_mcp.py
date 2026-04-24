"""TVMCPDataSource — pulls OHLCV from TradingView via the shared MCPClient.

Historical path (Stage C-hist, this module):
    1. chart_set_symbol(symbol) — make TV show the right instrument
    2. chart_set_timeframe(tv_resolution) — make TV show the right tf
    3. data_get_ohlcv(count=N, summary=False) — returns up to 500 bars

Realtime path (Stage C-rt, not implemented here) will layer on top of this by
polling data_get_ohlcv on an interval and emitting deltas.

The TV ``data_get_ohlcv`` tool tops out at 500 bars per call and does not
accept a date range — it always returns the most recent bars on the current
chart. Multi-window backfill (needed to reach "5 trading days of 1m") requires
``chart_scroll_to_date`` pagination; that is deferred to Stage D (Parquet
backfill CLI) where a proper rate-limited loop belongs.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from ..models import Candle, OHLCVQuery, Timeframe
from .base import DataSource, DataSourceConnectionError, DataSourceDataError

logger = logging.getLogger(__name__)

# TV MCP's data_get_ohlcv is capped at 500 bars per call.
_TV_MAX_BARS = 500

_TF_TO_TV_RESOLUTION: dict[Timeframe, str] = {
    Timeframe.M1: "1",
    Timeframe.M5: "5",
    Timeframe.M15: "15",
    Timeframe.H1: "60",
    Timeframe.H4: "240",
    Timeframe.D1: "D",
}


class TVMCPDataSource(DataSource):
    """DataSource backed by the Patrick-shared tradingview-mcp instance.

    Shares a single MCPClient with the broker adapter (ADR-004 Implementation
    Notes). Callers must manage the client lifecycle (``await mcp.start()`` /
    ``await mcp.close()``) — this class does not own it.
    """

    def __init__(self, mcp: Any) -> None:
        # ``mcp`` is typed as Any to avoid importing adapters.mcp here and
        # circular-importing; the adapter duck-types ``call(tool, args)``.
        self._mcp = mcp

    async def get_historical_ohlcv(self, query: OHLCVQuery) -> list[Candle]:
        if query.end_utc is not None:
            logger.warning(
                "tv_mcp: end_utc is ignored in Stage C-hist MVP; always returns latest bars"
            )
        resolution = _TF_TO_TV_RESOLUTION.get(query.timeframe)
        if resolution is None:
            raise DataSourceDataError(
                f"timeframe {query.timeframe.value!r} not mapped to a TV resolution"
            )
        count = min(query.count, _TV_MAX_BARS)
        try:
            await self._mcp.call("chart_set_symbol", {"symbol": query.symbol})
            await self._mcp.call("chart_set_timeframe", {"timeframe": resolution})
            raw = await self._mcp.call("data_get_ohlcv", {"count": count, "summary": False})
        except Exception as exc:
            raise DataSourceConnectionError(f"TV MCP call failed: {exc}") from exc
        return _parse_bars(raw, query.symbol, query.timeframe)

    async def subscribe_realtime(self, symbol: str, timeframe: Timeframe) -> AsyncIterator[Candle]:
        """Stage C-rt placeholder."""
        raise NotImplementedError(
            "TVMCPDataSource.subscribe_realtime is Stage C-rt scope; "
            "not implemented in Stage C-hist"
        )
        yield  # pragma: no cover — makes this an async generator for typing


def _parse_bars(raw: Any, symbol: str, tf: Timeframe) -> list[Candle]:
    """Turn the MCP envelope into a list of Candle.

    Two envelope shapes show up in practice:
      - the tradingview-mcp tool returns ``{"success": True, "result": {...}}``
        through ui_evaluate; but data_get_ohlcv returns its own
        ``{"bars": [...], "total_bars": N, "source": "..."}`` body.
    We accept either and reach for the ``bars`` array.
    """
    body = raw
    if isinstance(body, dict) and "result" in body and "bars" not in body:
        body = body["result"]
    if not isinstance(body, dict) or "bars" not in body:
        raise DataSourceDataError(f"unexpected ohlcv envelope: {raw!r}")
    bars = body.get("bars") or []
    out: list[Candle] = []
    for b in bars:
        if not isinstance(b, dict):
            continue
        ts = b.get("time")
        if ts is None:
            continue
        try:
            ts_utc = datetime.fromtimestamp(int(ts), tz=UTC)
        except (TypeError, ValueError, OSError) as exc:
            raise DataSourceDataError(f"bad bar timestamp {ts!r}: {exc}") from exc
        try:
            candle = Candle(
                symbol=symbol,
                timeframe=tf,
                ts_utc=ts_utc,
                open=Decimal(str(b["open"])),
                high=Decimal(str(b["high"])),
                low=Decimal(str(b["low"])),
                close=Decimal(str(b["close"])),
                volume=Decimal(str(b.get("volume") or 0)),
                source="tv_mcp",
                is_closed=True,  # historical bars are always closed
            )
        except (KeyError, ValueError) as exc:
            raise DataSourceDataError(f"bad bar shape {b!r}: {exc}") from exc
        out.append(candle)
    return out
