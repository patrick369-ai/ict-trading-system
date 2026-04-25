"""Filter Pine zones by price range to approximate window overlap with our detector."""

from __future__ import annotations

import asyncio
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig
from ict_trader.data_pipeline import OHLCVQuery, Timeframe, TVMCPDataSource
from ict_trader.pda_engine import FVGDetector

_ROOT = Path(__file__).resolve().parents[1]


async def main() -> None:
    cfg = load_tv_config(_ROOT / "config" / "tradingview.yaml")
    mcp = MCPClient(MCPConfig.from_yaml_dict(cfg))
    await mcp.start()
    try:
        source = TVMCPDataSource(mcp)
        bars = await source.get_historical_ohlcv(
            OHLCVQuery(symbol="MNQ1!", timeframe=Timeframe.M5, count=500)
        )
        my_low = min(float(b.low) for b in bars)
        my_high = max(float(b.high) for b in bars)
        my_first = bars[0].ts_utc.isoformat()
        my_last = bars[-1].ts_utc.isoformat()
        print(f"My window: {len(bars)} bars / {my_first} → {my_last}")
        print(f"My price range: [{my_low}, {my_high}]")

        my_fvgs = FVGDetector(tick_size=Decimal("0.25")).scan_closed_bars(bars)
        print(f"My FVG count: {len(my_fvgs)}")

        boxes = await mcp.call("data_get_pine_boxes", {"study_filter": "FVGs"})
        zones_all: list[Any] = []
        if isinstance(boxes, dict):
            for s in boxes.get("studies") or []:
                if isinstance(s, dict):
                    zones_all.extend(s.get("zones") or [])
        print(f"Pine total zones: {len(zones_all)}")

        # Filter zones whose price range overlaps mine
        in_range = [
            z
            for z in zones_all
            if isinstance(z, dict)
            and float(z.get("high", 0)) >= my_low
            and float(z.get("low", 0)) <= my_high
        ]
        print(f"Pine zones in my price window: {len(in_range)}")

        # Geometry-only match against my FVGs (top/bottom diff <= 2 ticks)
        tol = 0.5  # 2 * 0.25
        matched = 0
        my_used = set()
        for z in in_range:
            zt = float(z["high"])
            zb = float(z["low"])
            best = None
            best_err = 999.0
            for i, f in enumerate(my_fvgs):
                if i in my_used:
                    continue
                err = abs(float(f.top) - zt) + abs(float(f.bottom) - zb)
                if err < best_err:
                    best_err = err
                    best = i
            if best is not None and best_err <= tol:
                matched += 1
                my_used.add(best)
        print(f"Matched (Pine zone <-> my FVG, tol=2 tick): {matched}")
        print(f"Pine in-range NOT matched: {len(in_range) - matched}")
        print(f"My FVG NOT matched: {len(my_fvgs) - len(my_used)}")

        if len(my_fvgs) > 0 and len(in_range) > 0:
            recall = matched / len(in_range)
            precision = matched / len(my_fvgs)
            print(f"\nRecall (matched / Pine_in_range): {recall:.1%}")
            print(f"Precision (matched / my_total): {precision:.1%}")
    finally:
        await mcp.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()) or 0)
