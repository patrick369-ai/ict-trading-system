"""Visualize OrderBlock detector output for Patrick's visual sanity check.

Per Decision #24 — Phase 3.OB skips Pine benchmark hard gate; this tool +
the L4 demo are the soft gates. Patrick reviews the HTML against his
trader intuition on a known TV chart.

Output: data/viz_ob/<symbol>_<tf>_<ts>.html
        + /mnt/e/ICT Trading Workshop/ob_review_<symbol>_<tf>_<ts>.md
          (NY ET coordinate dump, easy to cross-reference with TV chart)
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime, timedelta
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
    FVGDirection,
    OBState,
    OrderBlock,
    OrderBlockDetector,
)

_ROOT = Path(__file__).resolve().parents[1]
_NY = ZoneInfo("America/New_York")
_OUT_HTML = _ROOT / "data" / "viz_ob"
_OUT_REVIEW = Path("/mnt/e/ICT Trading Workshop")


def _to_ny(dt: datetime) -> datetime:
    return dt.astimezone(_NY)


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


def _ob_color(ob: OrderBlock) -> tuple[str, str]:
    """Return (fill_rgba, border_color) per state + direction.

    v2: MITIGATED state was removed (Decision #25 整改 3); dict no longer
    references it. State machine now: ACTIVE / TESTED / VALIDATED / BROKEN.
    """
    base = "34,197,94" if ob.direction == FVGDirection.BULLISH else "239,68,68"
    state_alpha = {
        OBState.ACTIVE: 0.18,
        OBState.TESTED: 0.30,
        OBState.VALIDATED: 0.45,
        OBState.BROKEN: 0.05,
    }
    border_color = {
        OBState.ACTIVE: f"rgb({base})",
        OBState.TESTED: f"rgb({base})",
        OBState.VALIDATED: "rgb(59,130,246)",  # blue — entry candidate
        OBState.BROKEN: f"rgba({base},0.2)",
    }
    return f"rgba({base},{state_alpha[ob.state]})", border_color[ob.state]


def _ob_rect(fig: go.Figure, ob: OrderBlock, end_ts: datetime) -> None:
    """Draw OB as a horizontal band from cluster_first_ts to end_ts.

    v2 (#019-r1): formation_type all UNCLASSIFIED in Phase 3 (Phase 4 backfill).
    Border style now reflects ``swept_liquidity_before`` quality flag instead:
    solid = swept (stronger Smart Money signature) / dot = no sweep.
    """
    fill, border = _ob_color(ob)
    dash = "solid" if ob.swept_liquidity_before else "dot"
    fig.add_shape(
        type="rect",
        x0=_to_ny(ob.cluster_first_ts),
        x1=end_ts,
        y0=float(ob.low),
        y1=float(ob.high),
        fillcolor=fill,
        line={"color": border, "width": 1.5, "dash": dash},
        layer="below",
    )
    # MT (50%) line
    fig.add_shape(
        type="line",
        x0=_to_ny(ob.cluster_first_ts),
        x1=end_ts,
        y0=float(ob.mt),
        y1=float(ob.mt),
        line={"color": border, "width": 0.8, "dash": "dot"},
        layer="below",
    )


def _build_chart(
    symbol: str,
    tf: Timeframe,
    bars: list[Candle],
    obs: list[OrderBlock],
) -> go.Figure:
    xs = [_to_ny(b.ts_utc) for b in bars]
    state_counts = {s.value: sum(1 for o in obs if o.state == s) for s in OBState}
    swept_count = sum(1 for o in obs if o.swept_liquidity_before)

    # v2 (#019-r1): formation_type all UNCLASSIFIED in Phase 3 (Phase 4 MSS backfill).
    # Title now surfaces sweep prevalence as the meaningful split.
    title = (
        f"{symbol} {tf.value} — {len(obs)} OB "
        f"({state_counts['validated']} validated, "
        f"{state_counts['active'] + state_counts['tested']} eligible) · "
        f"{swept_count} swept-liq / {len(obs) - swept_count} no-sweep · NY ET"
    )

    fig = make_subplots(
        rows=2,
        cols=1,
        row_heights=[0.75, 0.25],
        vertical_spacing=0.08,
        subplot_titles=(
            f"{symbol} {tf.value} — OrderBlock overlay (NY ET, DST aware)",
            "OB cluster_size distribution",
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
    for ob in obs:
        _ob_rect(fig, ob, end_ts)

    cluster_sizes = [ob.cluster_size for ob in obs]
    if cluster_sizes:
        fig.add_trace(
            go.Histogram(x=cluster_sizes, nbinsx=10, name="cluster_size"),
            row=2,
            col=1,
        )

    fig.update_xaxes(rangeslider_visible=False, row=1, col=1)
    fig.update_layout(
        height=950,
        showlegend=False,
        title=title,
    )
    return fig


def _write_review_md(
    symbol: str,
    tf: Timeframe,
    bars: list[Candle],
    obs: list[OrderBlock],
    out_md: Path,
) -> None:
    """Coordinate dump for Patrick to cross-reference with TV chart.

    Sections per the 5 review dimensions; Patrick can scan each section
    quickly and stop at the first that looks wrong.
    """
    lines: list[str] = []
    lines.append(f"# OB Review — {symbol} {tf.value}")
    lines.append(f"\n**Generated**: {datetime.now(tz=UTC).isoformat()}")
    lines.append(
        f"**Window** (NY ET): {_to_ny(bars[0].ts_utc).strftime('%Y-%m-%d %H:%M')} → "
        f"{_to_ny(bars[-1].ts_utc).strftime('%Y-%m-%d %H:%M')}"
    )
    state_counts = {s.value: sum(1 for o in obs if o.state == s) for s in OBState}
    direction_counts = {d.value: sum(1 for o in obs if o.direction == d) for d in FVGDirection}
    swept_count = sum(1 for o in obs if o.swept_liquidity_before)
    eligible = state_counts["active"] + state_counts["tested"]
    validated_rate = state_counts["validated"] / max(len(obs), 1) if obs else 0.0
    # v2 (#019-r1): formation_type all UNCLASSIFIED in Phase 3 — replace
    # reversal/continuation split with swept-liquidity quality split.
    lines.append(
        f"\n**Counts**: total={len(obs)} · "
        f"bullish={direction_counts['bullish']} bearish={direction_counts['bearish']} · "
        f"swept-liq={swept_count} no-sweep={len(obs) - swept_count} · "
        f"validated_rate={validated_rate:.1%} · eligible={eligible}"
    )

    lines.append("\n---\n")
    lines.append("## 5 review dimensions — quickly scan each\n")
    lines.append("Tick each line as you check it on the TV chart. Stop at the first ❌.\n")

    # Dimension 1: 比例分布
    lines.append("### 1. 比例分布(直接读 counts)")
    bull_pct = direction_counts["bullish"] / max(len(obs), 1)
    swept_pct = swept_count / max(len(obs), 1)
    bull_pct_ok = "✓" if 0.3 < bull_pct < 0.7 else "⚠"
    # v2: 验"swept_liq 比例"代替原 reversal 比例;ICT 教学多数 OB 应在 sweep 后形成
    swept_pct_ok = "✓" if swept_pct > 0.4 else "⚠ swept 比例偏低?"
    lines.append(
        f"- {bull_pct_ok} bullish={bull_pct:.0%} (健康范围 30-70%)\n"
        f"- {swept_pct_ok} swept_liquidity_before={swept_pct:.0%} (ICT 教学 sweep 后 OB 应占多数 >40%)\n"
        f"- ✓ validated_rate={validated_rate:.1%} (Phase 2 FVG inversion 78.8%, OB 应较低,40-50% 合理)\n"
        f"- 注:formation_type 全为 UNCLASSIFIED (Phase 3 不分类,Phase 4 MSS 回填,#019-r1)"
    )

    # Dimension 2: VALIDATED OBs (Phase 6 entry 候选)
    lines.append("\n### 2. VALIDATED OB(Phase 6 Entry 直接候选)")
    lines.append("\n| # | NY ET (cluster_last) | dir | swept_liq | mt | size | sweep_swing_px |")
    lines.append("|---|---|---|---|---|---|---|")
    validated = [o for o in obs if o.state == OBState.VALIDATED][:15]
    for i, ob in enumerate(validated, 1):
        ts = _to_ny(ob.cluster_last_ts).strftime("%Y-%m-%d %H:%M")
        swept_str = "Y" if ob.swept_liquidity_before else "—"
        sweep_px = ob.sweep_swing_price if ob.sweep_swing_price is not None else "—"
        lines.append(
            f"| {i} | {ts} | {ob.direction.value} | {swept_str} | "
            f"{ob.mt} | {ob.size:.2f} | {sweep_px} |"
        )

    # Dimension 3: ACTIVE/TESTED (live entry 候选)
    lines.append("\n### 3. 当前 ACTIVE / TESTED OB(实时可入场候选)")
    lines.append("\n| # | NY ET (cluster_last) | dir | type | state | mt | size |")
    lines.append("|---|---|---|---|---|---|---|")
    live = [o for o in obs if o.state in {OBState.ACTIVE, OBState.TESTED}]
    for i, ob in enumerate(live, 1):
        ts = _to_ny(ob.cluster_last_ts).strftime("%Y-%m-%d %H:%M")
        lines.append(
            f"| {i} | {ts} | {ob.direction.value} | {ob.formation_type.value} | "
            f"{ob.state.value} | {ob.mt} | {ob.size:.2f} |"
        )

    # Dimension 4: 可能错的位置(极端 size / cluster_size > 3)
    lines.append("\n### 4. 异常 / 极端 case(优先肉眼对照 TV 图)")
    big_obs = sorted(obs, key=lambda o: o.size, reverse=True)[:5]
    small_obs = sorted(obs, key=lambda o: o.size)[:5]
    big_clusters = [o for o in obs if o.cluster_size >= 3]
    lines.append("\n**Top 5 largest OB by size (可能跨断口或异常)**:")
    lines.append("\n| NY ET | dir | size | cluster_size |")
    lines.append("|---|---|---|---|")
    for ob in big_obs:
        ts = _to_ny(ob.cluster_last_ts).strftime("%Y-%m-%d %H:%M")
        lines.append(f"| {ts} | {ob.direction.value} | {ob.size:.2f} | {ob.cluster_size} |")
    lines.append("\n**Top 5 smallest OB by size (sub-tick 噪声?)**:")
    lines.append("\n| NY ET | dir | size | cluster_size |")
    lines.append("|---|---|---|---|")
    for ob in small_obs:
        ts = _to_ny(ob.cluster_last_ts).strftime("%Y-%m-%d %H:%M")
        lines.append(f"| {ts} | {ob.direction.value} | {ob.size:.2f} | {ob.cluster_size} |")
    lines.append(
        f"\n**Cluster_size ≥ 3 (multi-K cluster, 验证 walk-back 正确)**: "
        f"{len(big_clusters)}/{len(obs)}"
    )

    # Dimension 5: state machine sanity
    lines.append("\n### 5. 状态机分布 sanity")
    lines.append("\n| state | count | pct |")
    lines.append("|---|---|---|")
    for state, count in state_counts.items():
        pct = count / max(len(obs), 1)
        lines.append(f"| {state} | {count} | {pct:.1%} |")
    broken_rate = state_counts["broken"] / max(len(obs), 1)
    if broken_rate > 0.4:
        lines.append(f"\n⚠ broken_rate={broken_rate:.1%} 偏高 — 可能 sweep 简化版偶尔误判方向")
    else:
        lines.append(f"\n✓ broken_rate={broken_rate:.1%} 健康")

    lines.append("\n---\n")
    lines.append("## 怎么用这份 review")
    lines.append("\n打开 TV 桌面端,加载相同 symbol/timeframe,然后:")
    lines.append(
        "1. 看 §1 比例 — 几个 ⚠ 标的就是异常,要看图\n2. §2 VALIDATED OBs:挑 3-5 个,在 TV 跳到对应时间,看 OB 价格区间是不是真的 Smart Money 反应位\n3. §3 ACTIVE/TESTED:这是当前实时可下单候选,看每条是不是合理\n4. §4 极端 size:Top 5 largest 是最容易跨 session-break 或几何异常的;Top 5 smallest 看是不是 sub-tick 噪声\n5. §5 broken_rate > 40% 就报告我,detector 可能要调"
    )
    lines.append(
        "\n**最快方式**:打开同时间段的 HTML(`data/viz_ob/...html`),"
        "color-coded boxes 直接画在 K 线上,validated 是蓝色边框,sweep reversal 是实线。"
    )

    out_md.write_text("\n".join(lines), encoding="utf-8")


async def main_async(args: argparse.Namespace) -> int:
    symbol = args.symbol
    tf = Timeframe(args.timeframe)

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

    obs = OrderBlockDetector().scan_closed_bars(bars)
    print(f"# detected {len(obs)} OB on {symbol} {tf.value} x {len(bars)} bars")

    fig = _build_chart(symbol, tf, bars, obs)

    _OUT_HTML.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe = symbol.replace("!", "").replace("/", "_")
    out_html = _OUT_HTML / f"{safe}_{tf.value}_{ts}.html"
    fig.write_html(str(out_html), include_plotlyjs="cdn")
    print(f"# wrote {out_html}")

    _OUT_REVIEW.mkdir(parents=True, exist_ok=True)
    out_md = _OUT_REVIEW / f"ob_review_{safe}_{tf.value}_{ts}.md"
    _write_review_md(symbol, tf, bars, obs, out_md)
    print(f"# wrote {out_md}")

    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--symbol", default="MNQ1!")
    p.add_argument("--timeframe", default="5m")
    p.add_argument("--count", type=int, default=300)
    p.add_argument(
        "--parquet",
        default=str(_ROOT / "data" / "historical"),
        help="ParquetStore root; empty string to skip",
    )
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
