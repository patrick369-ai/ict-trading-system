"""Live realtime subscription smoke test.

Subscribes to MNQ1! 1m for up to 90 seconds and asserts we received at least
one new bar. A non-closed boundary bar update within the same minute also
counts as a received candle, so this passes even when no new minute closes
during the window.

Requires:
    - TradingView Desktop open with a chart visible
    - Chrome launched with --remote-debugging-port=9222
    - tradingview-mcp reachable at the configured server_path
"""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

import pytest

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig
from ict_trader.data_pipeline import Candle, RealtimePollConfig, Timeframe, TVMCPDataSource

_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "tradingview.yaml"


@pytest.mark.requires_tv
async def test_subscribe_realtime_emits_bars() -> None:
    cfg = load_tv_config(_CONFIG_PATH)
    mcp = MCPClient(MCPConfig.from_yaml_dict(cfg))
    await mcp.start()
    try:
        poll_cfg = RealtimePollConfig.from_yaml_dict(cfg)
        # Tighten the interval for the test so we don't wait 15s between polls.
        poll_cfg = RealtimePollConfig(
            interval_1m_seconds=3.0,
            interval_htf_seconds=poll_cfg.interval_htf_seconds,
            lookback_bars=poll_cfg.lookback_bars,
        )
        source = TVMCPDataSource(mcp, poll_config=poll_cfg)

        received: list[Candle] = []
        stream = source.subscribe_realtime("MNQ1!", Timeframe.M1)

        async def consume() -> None:
            async for candle in stream:
                received.append(candle)
                if len(received) >= 1:
                    break

        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(consume(), timeout=90.0)

        assert (
            len(received) >= 1
        ), "no bar received in 90s — TV may be quiet or the poll loop stalled"
        c = received[0]
        assert c.symbol == "MNQ1!"
        assert c.timeframe == Timeframe.M1
        assert c.source == "tv_mcp"
        assert c.high >= c.low
    finally:
        await mcp.close()
