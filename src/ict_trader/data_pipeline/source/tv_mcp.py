"""TVMCPDataSource — pulls OHLCV from TradingView via the shared MCPClient.

Historical path (Stage C-hist):
    1. chart_set_symbol(symbol) — make TV show the right instrument
    2. chart_set_timeframe(tv_resolution) — make TV show the right tf
    3. data_get_ohlcv(count=N, summary=False) — returns up to 500 bars

Realtime path (Stage C-rt):
    subscribe_realtime is an async generator. Each poll pulls the last
    ``lookback_bars`` bars via data_get_ohlcv and emits bars whose ts_utc is
    new (never seen) or equals the previously-seen last bar (its values may
    have updated — the bar was still forming). The boundary bar has
    ``is_closed=False`` when ``ts_utc + timeframe.seconds() > now_utc``;
    subsequent polls flip it to True once the bar's window has closed.

The TV ``data_get_ohlcv`` tool tops out at 500 bars per call and does not
accept a date range — it always returns the most recent bars on the current
chart. Multi-window backfill requires ``chart_scroll_to_date`` pagination;
that is Stage D (Parquet backfill CLI).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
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


@dataclass(frozen=True)
class RealtimePollConfig:
    """Polling cadence + dedupe window for ``subscribe_realtime``.

    Defaults mirror ``config/tradingview.yaml`` > ``data_polling``; the adapter
    factory is responsible for populating this from YAML at wire time.
    """

    interval_1m_seconds: float = 15.0
    interval_htf_seconds: float = 60.0
    lookback_bars: int = 5

    @classmethod
    def from_yaml_dict(cls, cfg: dict[str, Any]) -> RealtimePollConfig:
        polling = cfg.get("data_polling", {})
        return cls(
            interval_1m_seconds=float(polling.get("realtime_1m_interval_seconds", 15.0)),
            interval_htf_seconds=float(polling.get("realtime_htf_interval_seconds", 60.0)),
            lookback_bars=int(polling.get("lookback_bars", 5)),
        )

    def interval_for(self, tf: Timeframe) -> float:
        return self.interval_1m_seconds if tf == Timeframe.M1 else self.interval_htf_seconds


class TVMCPDataSource(DataSource):
    """DataSource backed by the Patrick-shared tradingview-mcp instance.

    Shares a single MCPClient with the broker adapter (ADR-004 Implementation
    Notes). Callers manage the client lifecycle (``await mcp.start()`` /
    ``await mcp.close()``).
    """

    def __init__(self, mcp: Any, poll_config: RealtimePollConfig | None = None) -> None:
        # ``mcp`` is typed as Any to avoid importing adapters.mcp here and
        # circular-importing; the adapter duck-types ``call(tool, args)``.
        self._mcp = mcp
        self._poll = poll_config or RealtimePollConfig()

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
        """Emit new and updated bars on the configured polling interval.

        Emission rules:
          - On first poll, seed ``last_seen_ts`` from the most recent bar but
            emit nothing — callers that need initial state should call
            ``get_historical_ohlcv`` first.
          - On later polls, emit every bar whose ts_utc > last_seen_ts (new
            bars), plus the boundary bar whose ts_utc == last_seen_ts if its
            OHLCV values changed (still-forming bar update).
          - The bar whose ``ts_utc + tf.seconds() > now`` is marked
            ``is_closed=False``; all other bars are closed.

        Cancellation: the generator exits cleanly on ``GeneratorExit`` /
        ``CancelledError``. Callers typically wrap with
        ``asyncio.wait_for(..., timeout=...)`` or use ``aiter().__anext__()``
        in a task they can cancel.
        """
        resolution = _TF_TO_TV_RESOLUTION.get(timeframe)
        if resolution is None:
            raise DataSourceDataError(f"timeframe {timeframe.value!r} not mapped")
        interval = self._poll.interval_for(timeframe)
        lookback = max(2, self._poll.lookback_bars)

        # One-time chart setup; subsequent polls reuse it.
        try:
            await self._mcp.call("chart_set_symbol", {"symbol": symbol})
            await self._mcp.call("chart_set_timeframe", {"timeframe": resolution})
        except Exception as exc:
            raise DataSourceConnectionError(f"TV MCP setup failed: {exc}") from exc

        last_seen_ts: datetime | None = None
        last_seen_values: tuple[Decimal, Decimal, Decimal, Decimal, Decimal] | None = None

        while True:
            try:
                raw = await self._mcp.call("data_get_ohlcv", {"count": lookback, "summary": False})
            except Exception as exc:
                # Transient; log and back off one interval rather than tearing
                # the stream down. Upstream can cancel the generator if it
                # wants hard-fail semantics.
                logger.warning("tv_mcp realtime poll failed: %s", exc)
                await asyncio.sleep(interval)
                continue

            bars = _parse_bars(raw, symbol, timeframe)
            if not bars:
                await asyncio.sleep(interval)
                continue

            for candle in _mark_closedness(bars, timeframe):
                if last_seen_ts is None:
                    continue  # seeding: do not emit on first poll
                if candle.ts_utc > last_seen_ts:
                    yield candle
                elif candle.ts_utc == last_seen_ts:
                    current_values = (
                        candle.open,
                        candle.high,
                        candle.low,
                        candle.close,
                        candle.volume,
                    )
                    if current_values != last_seen_values:
                        yield candle

            newest = bars[-1]
            last_seen_ts = newest.ts_utc
            last_seen_values = (
                newest.open,
                newest.high,
                newest.low,
                newest.close,
                newest.volume,
            )

            await asyncio.sleep(interval)


def _mark_closedness(bars: list[Candle], tf: Timeframe) -> list[Candle]:
    """Flip the last bar's is_closed=False when its window hasn't elapsed.

    The bars list is expected to be time-ordered. Earlier bars are always
    closed (TV never sends a historical bar while it's still being updated).
    The last bar may or may not be closed depending on wall-clock.
    """
    if not bars:
        return bars
    now = datetime.now(tz=UTC)
    out: list[Candle] = list(bars[:-1])
    last = bars[-1]
    closes_at = last.ts_utc.timestamp() + tf.seconds()
    if closes_at > now.timestamp():
        last = last.model_copy(update={"is_closed": False})
    out.append(last)
    return out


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
