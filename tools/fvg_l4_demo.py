"""Phase 2 FVG detector L4 closed-loop demo.

Per docs/design/fvg_detector.md v3 §12.3: dry-run proof that FVG detector
output can drive a downstream order decision. Not a real order path — just
prints the pseudo-entry / SL / TP table an Entry Model (Phase 6+) would
consume.

Two data paths:
    --live              pull MNQ 1m x 500 from TV MCP via TVMCPDataSource
    --parquet <root>    read from local ParquetStore
    (default)           try --parquet data/historical, fall back to --live

Output: one row per FVG with::

    ts_utc | symbol | dir | state | top | bottom | ce | size | entry | SL | TP(1:2)

Exits non-zero if no FVGs detected (suspicious — detector should find at least
a handful on 500 NQ 1m bars).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from decimal import Decimal
from pathlib import Path

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig
from ict_trader.data_pipeline import (
    OHLCVQuery,
    ParquetStore,
    Timeframe,
    TVMCPDataSource,
)
from ict_trader.data_pipeline.models import Candle
from ict_trader.pda_engine import (
    FVG,
    IFVG,
    FVGDetector,
    FVGDirection,
    FVGState,
    IFVGDetector,
)

_ROOT = Path(__file__).resolve().parents[1]


async def _fetch_live(symbol: str, tf: Timeframe, count: int) -> list[Candle]:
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


def _read_parquet(root: Path, symbol: str, tf: Timeframe) -> list[Candle]:
    store = ParquetStore(root)
    tf_root = root / symbol / tf.value
    if not tf_root.exists():
        return []
    from datetime import UTC, datetime, timedelta

    now = datetime.now(tz=UTC)
    df = store.read_range(symbol, tf, now - timedelta(days=10), now)
    if df.is_empty():
        return []
    rows = df.to_dicts()
    return [
        Candle(
            symbol=symbol,
            timeframe=tf,
            ts_utc=row["ts_utc"],
            open=Decimal(str(row["open"])),
            high=Decimal(str(row["high"])),
            low=Decimal(str(row["low"])),
            close=Decimal(str(row["close"])),
            volume=Decimal(str(row["volume"])),
            source=row.get("source", "tv_mcp"),
            is_closed=bool(row.get("is_closed", True)),
        )
        for row in rows
    ]


def _pseudo_entry(fvg: FVG) -> tuple[Decimal, Decimal, Decimal]:
    """Placeholder rules per design doc v3 §12.3.

    entry = CE, SL = opposite FVG edge, TP = 1:2 RR.
    """
    entry = fvg.ce
    if fvg.direction == FVGDirection.BULLISH:
        sl = fvg.bottom
        risk = entry - sl
        tp = entry + (risk * Decimal(2))
    else:
        sl = fvg.top
        risk = sl - entry
        tp = entry - (risk * Decimal(2))
    return entry, sl, tp


def _pseudo_entry_ifvg(ifvg: IFVG) -> tuple[Decimal, Decimal, Decimal]:
    entry = ifvg.ce
    if ifvg.direction == FVGDirection.BULLISH:
        sl = ifvg.bottom
        risk = entry - sl
        tp = entry + (risk * Decimal(2))
    else:
        sl = ifvg.top
        risk = sl - entry
        tp = entry - (risk * Decimal(2))
    return entry, sl, tp


def _print_table(fvgs: list[FVG], ifvgs: list[IFVG]) -> None:
    header = (
        f"{'ts_utc':<25} {'sym':<6} {'kind':<5} {'dir':<8} {'state':<10} "
        f"{'top':>10} {'btm':>10} {'ce':>10} {'size':>7} "
        f"{'entry':>10} {'SL':>10} {'TP(1:2)':>10}"
    )
    print(header)
    print("-" * len(header))
    for fvg in fvgs:
        entry, sl, tp = _pseudo_entry(fvg)
        print(
            f"{fvg.mid_ts.isoformat():<25} {fvg.symbol:<6} "
            f"{'FVG':<5} {fvg.direction.value:<8} {fvg.state.value:<10} "
            f"{fvg.top:>10} {fvg.bottom:>10} {fvg.ce:>10} "
            f"{fvg.size:>7} {entry:>10} {sl:>10} {tp:>10}"
        )
    for ifvg in ifvgs:
        entry, sl, tp = _pseudo_entry_ifvg(ifvg)
        print(
            f"{ifvg.formed_ts.isoformat():<25} {ifvg.symbol:<6} "
            f"{'IFVG':<5} {ifvg.direction.value:<8} {ifvg.state.value:<10} "
            f"{ifvg.top:>10} {ifvg.bottom:>10} {ifvg.ce:>10} "
            f"{ifvg.size:>7} {entry:>10} {sl:>10} {tp:>10}"
        )


def _summary(bars: list[Candle], fvgs: list[FVG], ifvgs: list[IFVG]) -> dict[str, int | str]:
    state_counts: dict[str, int] = {}
    for fvg in fvgs:
        state_counts[fvg.state.value] = state_counts.get(fvg.state.value, 0) + 1
    return {
        "bars": len(bars),
        "window_start": bars[0].ts_utc.isoformat() if bars else "(empty)",
        "window_end": bars[-1].ts_utc.isoformat() if bars else "(empty)",
        "fvg_total": len(fvgs),
        "fvg_active": state_counts.get("active", 0),
        "fvg_tested": state_counts.get("tested", 0),
        "fvg_mitigated": state_counts.get("mitigated", 0),
        "fvg_inverted": state_counts.get("inverted", 0),
        "ifvg_total": len(ifvgs),
    }


async def main_async(args: argparse.Namespace) -> int:
    symbol = args.symbol
    tf = Timeframe(args.timeframe)
    tick_size = Decimal(args.tick_size)

    bars: list[Candle] = []
    if args.parquet is not None:
        bars = _read_parquet(Path(args.parquet), symbol, tf)
        if bars:
            print(f"# loaded {len(bars)} bars from parquet at {args.parquet}")
    if not bars and args.live:
        print(f"# fetching live {symbol} {tf.value} x {args.count} via TV MCP")
        bars = await _fetch_live(symbol, tf, args.count)
        print(f"# got {len(bars)} bars from TV")

    if not bars:
        print("ERROR: no bars available (neither parquet nor live).", file=sys.stderr)
        return 2

    det = FVGDetector(tick_size=tick_size)
    fvgs = det.scan_closed_bars(bars)

    ifvg_det = IFVGDetector()
    ifvgs: list[IFVG] = []
    for fvg in fvgs:
        if fvg.state == FVGState.INVERTED:
            ifvg = ifvg_det.from_inverted_fvg(fvg, bars)
            if ifvg is not None:
                ifvgs.append(ifvg)

    print()
    _print_table(fvgs, ifvgs)
    print()
    print("# summary:", _summary(bars, fvgs, ifvgs))

    if not fvgs:
        print(
            "WARN: zero FVGs detected — detector or data may have an issue",
            file=sys.stderr,
        )
        return 1
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--symbol", default="MNQ1!")
    p.add_argument("--timeframe", default="1m")
    p.add_argument("--count", type=int, default=500)
    p.add_argument("--tick-size", default="0.25")
    p.add_argument(
        "--parquet",
        default=str(_ROOT / "data" / "historical"),
        help="ParquetStore root; empty string to skip",
    )
    p.add_argument("--live", action="store_true", help="fall back to TV MCP if parquet empty")
    p.add_argument("--live-only", action="store_true", help="ignore parquet, go live")
    args = p.parse_args()

    if args.live_only:
        args.parquet = None
        args.live = True
    if args.parquet == "":
        args.parquet = None

    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
