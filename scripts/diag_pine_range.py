"""Compare Pine box ts range vs my OHLCV ts range to verify they cover the same bars."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig

_ROOT = Path(__file__).resolve().parents[1]


async def main() -> None:
    cfg = load_tv_config(_ROOT / "config" / "tradingview.yaml")
    mcp = MCPClient(MCPConfig.from_yaml_dict(cfg))
    await mcp.start()
    try:
        # 1) chart state — what symbol/tf, total bars on chart
        state = await mcp.call("chart_get_state")
        print("=== chart_get_state ===")
        print(f"symbol: {state.get('symbol')}")
        print(f"resolution: {state.get('resolution')}")
        print(f"chartType: {state.get('chartType')}")

        # 2) my ohlcv pull — same call as benchmark uses
        ohlcv = await mcp.call("data_get_ohlcv", {"count": 500, "summary": True})
        print("\n=== data_get_ohlcv (count=500, summary=true) ===")
        if isinstance(ohlcv, dict):
            for k, v in ohlcv.items():
                if k == "bars":
                    continue
                print(f"  {k}: {v}")
            bars = ohlcv.get("bars") or []
            if bars:
                print(f"  bars[0]: {bars[0]}")
                print(f"  bars[-1]: {bars[-1]}")

        # 3) Pine boxes — focus on twingall study only, look at ts range
        boxes = await mcp.call("data_get_pine_boxes", {"study_filter": "FVGs"})
        print("\n=== data_get_pine_boxes (study_filter='FVGs') ===")
        if isinstance(boxes, dict):
            studies = boxes.get("studies") or []
            for s in studies:
                if not isinstance(s, dict):
                    continue
                zones = s.get("zones") or []
                print(f"  study: {s.get('name')}")
                print(f"  total_boxes: {s.get('total_boxes')}")
                print(f"  zones returned: {len(zones)}")
                # zones don't include ts in summary; check raw
                if zones:
                    print(f"  zone[0]: {zones[0]}")
                    print(f"  zone[-1]: {zones[-1]}")

        # 4) Try data_get_pine_boxes with verbose — see if we can get x-coords
        verbose = await mcp.call(
            "data_get_pine_boxes",
            {"study_filter": "FVGs", "verbose": True},
        )
        if isinstance(verbose, dict):
            studies = verbose.get("studies") or []
            for s in studies:
                if not isinstance(s, dict):
                    continue
                zones = s.get("zones") or []
                if zones:
                    print("\n=== verbose box[0] ===")
                    print(json.dumps(zones[0], ensure_ascii=False, indent=2))

    finally:
        await mcp.close()


if __name__ == "__main__":
    asyncio.run(main())
