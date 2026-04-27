"""One-off: print top-N OrderBlocks by size with full coordinates.

Mirrors the data window of `ob_review_MNQ1_5m_20260426_200432.md` so the
output rows can be cross-checked against the review.

Usage:
    python scripts/ob_top_n_coords.py             # default: 5m x 300, end 2026-04-24 20:55 UTC
    python scripts/ob_top_n_coords.py --top 5
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig
from ict_trader.data_pipeline import (
    OHLCVQuery,
    Timeframe,
    TVMCPDataSource,
)
from ict_trader.data_pipeline.models import Candle
from ict_trader.pda_engine import OrderBlockDetector

_ROOT = Path(__file__).resolve().parents[1]


async def _fetch(symbol: str, tf: Timeframe, count: int, end_utc: datetime) -> list[Candle]:
    cfg = load_tv_config(_ROOT / "config" / "tradingview.yaml")
    mcp = MCPClient(MCPConfig.from_yaml_dict(cfg))
    await mcp.start()
    try:
        source = TVMCPDataSource(mcp)
        bars: list[Candle] = await source.get_historical_ohlcv(
            OHLCVQuery(symbol=symbol, timeframe=tf, count=count, end_utc=end_utc)
        )
        return bars
    finally:
        await mcp.close()


async def main_async(args: argparse.Namespace) -> int:
    end_utc = datetime.fromisoformat(args.end_utc).replace(tzinfo=UTC)
    bars = await _fetch(args.symbol, Timeframe(args.timeframe), args.count, end_utc)
    if not bars:
        print("ERROR: no bars", file=sys.stderr)
        return 2

    print(
        f"# bars={len(bars)}  window {bars[0].ts_utc.isoformat()} → {bars[-1].ts_utc.isoformat()}"
    )

    obs = OrderBlockDetector().scan_closed_bars(bars)
    print(f"# OBs total={len(obs)}")

    top = sorted(obs, key=lambda o: o.size, reverse=True)[: args.top]

    print(f"\n# Top {args.top} by size — full coords (UTC timestamps)\n")
    print(
        f"{'#':<3} {'cluster_first_ts':<22} {'cluster_last_ts':<22} {'disp_bar_ts':<22} "
        f"{'dir':<8} {'type':<13} {'state':<10} {'size':>7} {'cls':>3} "
        f"{'high':>11} {'low':>11} {'mt':>11} "
        f"{'sweep_ts':<22} {'sweep_px':>11}"
    )
    for i, ob in enumerate(top, 1):
        sweep_ts = ob.sweep_ts.isoformat() if ob.sweep_ts else "—"
        sweep_px = str(ob.sweep_swing_price) if ob.sweep_swing_price is not None else "—"
        print(
            f"{i:<3} "
            f"{ob.cluster_first_ts.isoformat():<22} "
            f"{ob.cluster_last_ts.isoformat():<22} "
            f"{ob.displacement_bar_ts.isoformat():<22} "
            f"{ob.direction.value:<8} {ob.formation_type.value:<13} {ob.state.value:<10} "
            f"{ob.size!s:>7} {ob.cluster_size:>3} "
            f"{ob.high!s:>11} {ob.low!s:>11} {ob.mt!s:>11} "
            f"{sweep_ts:<22} {sweep_px:>11}"
        )
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--symbol", default="MNQ1!")
    p.add_argument("--timeframe", default="5m")
    p.add_argument("--count", type=int, default=300)
    p.add_argument(
        "--end-utc",
        default="2026-04-24T20:55:00",
        help="ISO UTC; matches ob_review_MNQ1_5m_20260426_200432 window",
    )
    p.add_argument("--top", type=int, default=5)
    args = p.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
