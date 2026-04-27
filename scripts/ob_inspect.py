"""Inspect a specific OB by cluster_last_ts: dump OHLCV of the constituent
bars (cluster + displacement + sweep window) so the formation can be
hand-verified against Decision #23."""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig
from ict_trader.data_pipeline import OHLCVQuery, Timeframe, TVMCPDataSource
from ict_trader.data_pipeline.models import Candle
from ict_trader.pda_engine import OrderBlockDetector

_ROOT = Path(__file__).resolve().parents[1]
NY = ZoneInfo("America/New_York")


async def _fetch(symbol: str, tf: Timeframe, count: int) -> list[Candle]:
    cfg = load_tv_config(_ROOT / "config" / "tradingview.yaml")
    mcp = MCPClient(MCPConfig.from_yaml_dict(cfg))
    await mcp.start()
    try:
        source = TVMCPDataSource(mcp)
        bars: list[Candle] = await source.get_historical_ohlcv(
            OHLCVQuery(symbol=symbol, timeframe=tf, count=count)
        )
        return bars
    finally:
        await mcp.close()


def _fmt_bar(b: Candle, mark: str = "") -> str:
    et = b.ts_utc.astimezone(NY).strftime("%m-%d %H:%M ET")
    color = "G" if b.close > b.open else ("R" if b.close < b.open else "·")
    return (
        f"{mark:<3} {et}  {color}  "
        f"O={b.open:<10} H={b.high:<10} L={b.low:<10} C={b.close:<10}  "
        f"body={b.close - b.open:>+8}  range={b.high - b.low:>6}"
    )


async def main_async(args: argparse.Namespace) -> int:
    bars = await _fetch(args.symbol, Timeframe(args.timeframe), args.count)
    obs = OrderBlockDetector().scan_closed_bars(bars)

    target_ts = datetime.fromisoformat(args.cluster_last_ts).replace(tzinfo=UTC)
    ob = next((o for o in obs if o.cluster_last_ts == target_ts), None)
    if ob is None:
        print(f"ERROR: no OB with cluster_last_ts={target_ts.isoformat()}", file=sys.stderr)
        print("available cluster_last_ts (UTC):", file=sys.stderr)
        for o in obs[:30]:
            print(
                f"  {o.cluster_last_ts.isoformat()}  {o.direction.value}  size={o.size}",
                file=sys.stderr,
            )
        return 2

    print("\n=== OB inspection ===")
    print(f"  direction     : {ob.direction.value}")
    print(f"  formation     : {ob.formation_type.value}")
    print(f"  state         : {ob.state.value}")
    print(
        f"  cluster span  : {ob.cluster_first_ts.astimezone(NY)} → {ob.cluster_last_ts.astimezone(NY)}"
    )
    print(f"  cluster_size  : {ob.cluster_size}")
    print(f"  high / low    : {ob.high} / {ob.low}   (size={ob.size})")
    print(f"  mt            : {ob.mt}")
    print(f"  cluster_last_open (anchor): {ob.cluster_last_open}")
    print(
        f"  displacement_bar_ts/close : {ob.displacement_bar_ts.astimezone(NY)}  close={ob.displacement_bar_close}"
    )
    # v2 (#025): sweep_strength removed; swept_liquidity_before bool now the source of truth.
    print(
        f"  sweep:  swept_liq_before={ob.swept_liquidity_before}  "
        f"ts={ob.sweep_ts.astimezone(NY) if ob.sweep_ts else '—'}  "
        f"swing={ob.sweep_swing_price}"
    )

    # Locate indices
    by_ts = {b.ts_utc: i for i, b in enumerate(bars)}
    first_idx = by_ts[ob.cluster_first_ts]
    last_idx = by_ts[ob.cluster_last_ts]
    disp_idx = by_ts[ob.displacement_bar_ts]
    sweep_idx = by_ts.get(ob.sweep_ts) if ob.sweep_ts else None

    # Sweep window
    if sweep_idx is not None:
        print("\n--- SWEEP window (sweep bar ± 4 bars) ---")
        for k in range(max(0, sweep_idx - 4), min(len(bars), sweep_idx + 5)):
            mark = "←sweep" if k == sweep_idx else ""
            print(_fmt_bar(bars[k], mark))

    print(f"\n--- CLUSTER ({ob.cluster_size} bars) + DISPLACEMENT bar ---")
    for k in range(max(0, first_idx - 1), min(len(bars), disp_idx + 2)):
        if k == first_idx:
            mark = "C↓"
        elif k == last_idx:
            mark = "Cend"
        elif k == disp_idx:
            mark = "DISP"
        else:
            mark = ""
        print(_fmt_bar(bars[k], mark))

    print("\n--- POST-displacement (state machine path, next 10 bars) ---")
    for k in range(disp_idx + 1, min(len(bars), disp_idx + 11)):
        print(_fmt_bar(bars[k]))

    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--symbol", default="MNQ1!")
    p.add_argument("--timeframe", default="5m")
    p.add_argument("--count", type=int, default=300)
    p.add_argument(
        "--cluster-last-ts",
        default="2026-04-24T14:15:00",
        help="UTC ISO timestamp of OB cluster_last (matches review row)",
    )
    args = p.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
