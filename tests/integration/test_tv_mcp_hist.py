"""End-to-end historical fetch via TV MCP.

Requires:
    - TradingView Desktop open, logged in, chart visible
    - Chrome launched with --remote-debugging-port=9222
    - tradingview-mcp reachable at the configured server_path

Pulls 100 bars of MNQ 1m, writes to a tmp ParquetStore, reads back, sanity-
checks that we got a non-empty, time-ordered range.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig
from ict_trader.data_pipeline import (
    OHLCVQuery,
    ParquetStore,
    Timeframe,
    TVMCPDataSource,
)

_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "tradingview.yaml"


@pytest.mark.requires_tv
async def test_fetch_hist_mnq_1m(tmp_path: Path) -> None:
    mcp = MCPClient(MCPConfig.from_yaml_dict(load_tv_config(_CONFIG_PATH)))
    await mcp.start()
    try:
        source = TVMCPDataSource(mcp)
        candles = await source.get_historical_ohlcv(
            OHLCVQuery(symbol="MNQ1!", timeframe=Timeframe.M1, count=100)
        )
    finally:
        await mcp.close()

    assert len(candles) > 0, "TV returned no bars — is the chart loaded?"
    assert len(candles) <= 500, "TV MCP hard cap is 500 bars per call"

    # Time-ordered, no duplicates.
    ts = [c.ts_utc for c in candles]
    assert ts == sorted(ts)
    assert len(set(ts)) == len(ts)

    # OHLC sanity on every bar.
    for c in candles:
        assert c.high >= c.low
        assert c.high >= c.open and c.high >= c.close
        assert c.low <= c.open and c.low <= c.close
        assert c.volume >= 0
        assert c.source == "tv_mcp"
        assert c.timeframe == Timeframe.M1

    # Parquet round-trip.
    store = ParquetStore(tmp_path)
    written = store.write_bars(candles)
    assert written == len(candles)
    df = store.read_range(
        "MNQ1!",
        Timeframe.M1,
        candles[0].ts_utc - timedelta(minutes=1),
        candles[-1].ts_utc + timedelta(minutes=1),
    )
    assert df.height == len(candles)

    # Bars should be reasonably recent — within the last 30 days.
    latest = candles[-1].ts_utc
    assert latest > datetime.now(tz=UTC) - timedelta(days=30)
