"""Plotly visualization for FVG + IFVG detector output.

Renders:
    - Candlestick OHLC series
    - FVG rectangles (green=bullish BISI, red=bearish SIBI), shaded by state
    - IFVG rectangles (purple), outlined
    - CE (50%) line for each FVG
    - Second subplot: FVG size distribution histogram (Observer O-1.4)

Usage::

    python tools/visualize_pda.py --symbol MNQ1! --live-only --count 300
    python tools/visualize_pda.py --parquet data/historical --symbol MNQ1!

Output: writes `data/viz/fvg_<symbol>_<tf>_<ts>.html` and opens in browser
(when possible). Headless runs just write the file.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import plotly.graph_objects as go
from plotly.subplots import make_subplots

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

# NY ET — DST aware (UTC-4 in summer, UTC-5 in winter). ICT trader convention.
_NY_TZ = ZoneInfo("America/New_York")


def _to_ny(dt: datetime) -> datetime:
    """Convert a UTC-aware datetime to NY ET (DST aware)."""
    return dt.astimezone(_NY_TZ)


_FVG_COLORS = {
    (FVGDirection.BULLISH, FVGState.ACTIVE): "rgba(34,197,94,0.20)",
    (FVGDirection.BULLISH, FVGState.TESTED): "rgba(34,197,94,0.35)",
    (FVGDirection.BULLISH, FVGState.MITIGATED): "rgba(156,163,175,0.25)",
    (FVGDirection.BULLISH, FVGState.INVERTED): "rgba(34,197,94,0.10)",
    (FVGDirection.BEARISH, FVGState.ACTIVE): "rgba(239,68,68,0.20)",
    (FVGDirection.BEARISH, FVGState.TESTED): "rgba(239,68,68,0.35)",
    (FVGDirection.BEARISH, FVGState.MITIGATED): "rgba(156,163,175,0.25)",
    (FVGDirection.BEARISH, FVGState.INVERTED): "rgba(239,68,68,0.10)",
}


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
    from datetime import UTC, timedelta

    store = ParquetStore(root)
    now = datetime.now(tz=UTC)
    df = store.read_range(symbol, tf, now - timedelta(days=10), now)
    if df.is_empty():
        return []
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
        for row in df.to_dicts()
    ]


def _fvg_rect(fig: go.Figure, fvg: FVG, end_ts: datetime, row: int = 1) -> None:
    color = _FVG_COLORS[(fvg.direction, fvg.state)]
    fig.add_shape(
        type="rect",
        x0=_to_ny(fvg.mid_ts),
        x1=_to_ny(end_ts),
        y0=float(fvg.bottom),
        y1=float(fvg.top),
        fillcolor=color,
        line={"width": 0},
        layer="below",
        row=row,
        col=1,
    )
    # CE line.
    fig.add_shape(
        type="line",
        x0=_to_ny(fvg.mid_ts),
        x1=_to_ny(end_ts),
        y0=float(fvg.ce),
        y1=float(fvg.ce),
        line={"dash": "dot", "width": 1, "color": "#888"},
        row=row,
        col=1,
    )


def _ifvg_rect(fig: go.Figure, ifvg: IFVG, end_ts: datetime, row: int = 1) -> None:
    color = (
        "rgba(168,85,247,0.20)"
        if ifvg.direction == FVGDirection.BULLISH
        else "rgba(217,70,239,0.20)"
    )
    fig.add_shape(
        type="rect",
        x0=_to_ny(ifvg.formed_ts),
        x1=_to_ny(end_ts),
        y0=float(ifvg.bottom),
        y1=float(ifvg.top),
        fillcolor=color,
        line={"width": 1, "color": "#a855f7", "dash": "dash"},
        layer="below",
        row=row,
        col=1,
    )


def _build_chart(
    symbol: str,
    tf: Timeframe,
    bars: list[Candle],
    fvgs: list[FVG],
    ifvgs: list[IFVG],
) -> go.Figure:
    xs = [_to_ny(b.ts_utc) for b in bars]
    fig = make_subplots(
        rows=2,
        cols=1,
        row_heights=[0.75, 0.25],
        vertical_spacing=0.08,
        subplot_titles=(
            f"{symbol} {tf.value} — FVG / IFVG overlay (NY ET, DST aware)",
            "FVG size distribution (tick units)",
        ),
    )
    fig.add_trace(
        go.Candlestick(
            x=xs,
            open=[float(b.open) for b in bars],
            high=[float(b.high) for b in bars],
            low=[float(b.low) for b in bars],
            close=[float(b.close) for b in bars],
            name="OHLC",
        ),
        row=1,
        col=1,
    )
    end_ts = xs[-1]
    for fvg in fvgs:
        _fvg_rect(fig, fvg, end_ts)
    for ifvg in ifvgs:
        _ifvg_rect(fig, ifvg, end_ts)

    # Size distribution histogram (Observer O-1.4 soft gate).
    sizes = [float(fvg.size) for fvg in fvgs]
    if sizes:
        fig.add_trace(
            go.Histogram(x=sizes, nbinsx=30, name="FVG size"),
            row=2,
            col=1,
        )
    fig.update_xaxes(rangeslider_visible=False, row=1, col=1)
    fig.update_layout(
        height=900,
        showlegend=False,
        title=(
            f"{symbol} {tf.value} — {len(fvgs)} FVG "
            f"({sum(1 for f in fvgs if f.state == FVGState.INVERTED)} inverted) "
            f"+ {len(ifvgs)} IFVG · NY ET"
        ),
    )
    return fig


async def main_async(args: argparse.Namespace) -> int:
    symbol = args.symbol
    tf = Timeframe(args.timeframe)
    tick_size = Decimal(args.tick_size)

    bars: list[Candle] = []
    if args.parquet is not None:
        bars = _read_parquet(Path(args.parquet), symbol, tf)
        if bars:
            print(f"# loaded {len(bars)} bars from parquet")
    if not bars and args.live:
        print(f"# fetching live {symbol} {tf.value} x {args.count}")
        bars = await _fetch_live(symbol, tf, args.count)
    if not bars:
        print("ERROR: no bars", file=sys.stderr)
        return 2

    fvgs = FVGDetector(tick_size=tick_size).scan_closed_bars(bars)
    ifvg_det = IFVGDetector()
    ifvgs: list[IFVG] = []
    for fvg in fvgs:
        if fvg.state == FVGState.INVERTED:
            iv = ifvg_det.from_inverted_fvg(fvg, bars)
            if iv is not None:
                ifvgs.append(iv)

    fig = _build_chart(symbol, tf, bars, fvgs, ifvgs)

    out_dir = _ROOT / "data" / "viz"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_symbol = symbol.replace("!", "").replace("/", "_")
    out = out_dir / f"fvg_{safe_symbol}_{tf.value}_{ts}.html"
    fig.write_html(str(out))
    print(f"# wrote {out}")
    print(f"# bars={len(bars)} fvg={len(fvgs)} ifvg={len(ifvgs)}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--symbol", default="MNQ1!")
    p.add_argument("--timeframe", default="1m")
    p.add_argument("--count", type=int, default=300)
    p.add_argument("--tick-size", default="0.25")
    p.add_argument("--parquet", default=str(_ROOT / "data" / "historical"))
    p.add_argument("--live", action="store_true")
    p.add_argument("--live-only", action="store_true")
    args = p.parse_args()
    if args.live_only:
        args.parquet = None
        args.live = True
    if args.parquet == "":
        args.parquet = None
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
