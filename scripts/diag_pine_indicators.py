"""Diagnostic: list which Pine indicators are loaded on the current TV chart."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig

_ROOT = Path(__file__).resolve().parents[1]


async def main() -> None:
    cfg = load_tv_config(_ROOT / "config" / "tradingview.yaml")
    mcp = MCPClient(MCPConfig.from_yaml_dict(cfg))
    await mcp.start()
    try:
        state = await mcp.call("chart_get_state")
        print("=== chart_get_state ===")
        print(json.dumps(state, ensure_ascii=False, indent=2)[:2000])

        boxes_no_filter = await mcp.call("data_get_pine_boxes", {})
        print("\n=== data_get_pine_boxes (no filter) ===")
        print(json.dumps(boxes_no_filter, ensure_ascii=False, indent=2)[:2000])

        labels_no_filter = await mcp.call("data_get_pine_labels", {})
        print("\n=== data_get_pine_labels (no filter) ===")
        print(json.dumps(labels_no_filter, ensure_ascii=False, indent=2)[:1500])
    finally:
        await mcp.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()) or 0)
