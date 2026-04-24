"""Flush every pending TV paper order via cancelAllTVOrders (no side effects
beyond that).

Use between smoke test runs or when Patrick says 'clean up the board'.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from ict_trader.adapters.broker.factory import build_tv_paper_adapter, load_tv_config


async def main() -> None:
    cfg = load_tv_config(Path(__file__).resolve().parents[1] / "config" / "tradingview.yaml")
    mcp, adapter = build_tv_paper_adapter(cfg)
    await mcp.start()
    try:
        # Loop up to 3 times: each call may only cancel what was visible at
        # that moment; hover-revealed X's in TV sometimes require another pass.
        total = 0
        for i in range(3):
            n = await adapter.flatten_all()
            print(f"pass {i + 1}: cancelled {n}")
            total += n
            if n == 0:
                break
            await asyncio.sleep(0.6)
        print(f"TOTAL cancelled: {total}")
    finally:
        await mcp.close()


if __name__ == "__main__":
    asyncio.run(main())
