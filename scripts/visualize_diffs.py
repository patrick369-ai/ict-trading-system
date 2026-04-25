"""Render an interactive HTML highlighting the 10 'missed' (Pine has, code doesn't)
+ N 'extra' (code has, Pine doesn't) for human review.

Each flagged FVG gets a thick numbered box on top of the candlestick chart so
Patrick can eyeball exactly which 5m setup is in question. Hover shows:
- direction
- LEFT / MID / RIGHT bar OHLC
- mid body/range ratio
- size (ticks)
- reason (filter that rejected, or 'Pine FIFO removed')

Output: E:\\ICT Trading Workshop\\fvg_diff_review_<ts>.html
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import plotly.graph_objects as go

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig
from ict_trader.data_pipeline import OHLCVQuery, Timeframe, TVMCPDataSource
from ict_trader.data_pipeline.models import Candle
from ict_trader.pda_engine import FVGConfig, FVGDetector
from ict_trader.pda_engine.fvg import _crosses_session_break

_ROOT = Path(__file__).resolve().parents[1]
_OUT = Path("/mnt/e/ICT Trading Workshop")
_NY = ZoneInfo("America/New_York")


def _ny(ts: datetime) -> datetime:
    return ts.astimezone(_NY)


async def _pull(mcp: MCPClient) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    boxes_raw = await mcp.call("data_get_pine_boxes", {"study_filter": "+ts"})
    labels_raw = await mcp.call("data_get_pine_labels", {"study_filter": "+ts", "max_labels": 1000})
    boxes = [{**z} for s in (boxes_raw.get("studies") or []) for z in (s.get("zones") or [])]
    labels = [lbl for s in (labels_raw.get("studies") or []) for lbl in (s.get("labels") or [])]
    return boxes, labels


def _pair(boxes: list[dict[str, Any]], labels: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_price: dict[float, list[int]] = {}
    for i, z in enumerate(boxes):
        for k in ("high", "low"):
            v = z.get(k)
            if v is not None:
                by_price.setdefault(round(float(v), 4), []).append(i)
    used: set[int] = set()
    out = list(boxes)
    for lbl in labels:
        price = lbl.get("price")
        text = lbl.get("text")
        if price is None or not text:
            continue
        for idx in by_price.get(round(float(price), 4), []):
            if idx in used:
                continue
            try:
                ts = int(text)
            except (TypeError, ValueError):
                continue
            out[idx] = {**out[idx], "_ts_ms": ts}
            used.add(idx)
            break
    return out


def _diagnose(
    pine_top: float,
    pine_bot: float,
    pine_ts: datetime,
    bars: list[Candle],
    cfg: FVGConfig,
    tick_size: Decimal,
) -> dict[str, Any]:
    left_idx = None
    for i, b in enumerate(bars):
        if abs((b.ts_utc - pine_ts).total_seconds()) < 1:
            left_idx = i
            break
    if left_idx is None or left_idx + 2 >= len(bars):
        return {"reason": "boundary (LEFT or RIGHT outside data window)"}

    left, mid, right = bars[left_idx], bars[left_idx + 1], bars[left_idx + 2]

    p_top = Decimal(str(pine_top))
    p_bot = Decimal(str(pine_bot))

    if left.high < right.low:
        direction = "BULLISH"
        my_top, my_bot = right.low, left.high
    elif left.low > right.high:
        direction = "BEARISH"
        my_top, my_bot = left.low, right.high
    else:
        direction = "?"
        my_top = my_bot = Decimal(0)

    info = {
        "direction": direction,
        "left_ohlc": (float(left.open), float(left.high), float(left.low), float(left.close)),
        "mid_ohlc": (float(mid.open), float(mid.high), float(mid.low), float(mid.close)),
        "right_ohlc": (float(right.open), float(right.high), float(right.low), float(right.close)),
        "left_ts_ny": _ny(left.ts_utc).strftime("%Y-%m-%d %H:%M ET"),
        "mid_ts_ny": _ny(mid.ts_utc).strftime("%Y-%m-%d %H:%M ET"),
        "right_ts_ny": _ny(right.ts_utc).strftime("%Y-%m-%d %H:%M ET"),
    }

    if direction == "?":
        info["reason"] = "no geometric gap in my data"
        return info
    if my_top != p_top or my_bot != p_bot:
        info["reason"] = f"geometry drift: my [{my_bot},{my_top}] vs Pine [{p_bot},{p_top}]"
        return info

    reasons = []
    if _crosses_session_break(left, right, mid.timeframe):
        gap_s = (right.ts_utc - left.ts_utc).total_seconds()
        reasons.append(
            f"SESSION-BREAK rejected (gap {gap_s:.0f}s > {2 * mid.timeframe.seconds()}s)"
        )
    if (my_top - my_bot) < cfg.min_size_ticks * tick_size:
        reasons.append(
            f"MIN-SIZE rejected (size={my_top - my_bot} < {cfg.min_size_ticks * tick_size})"
        )
    # v4: doji filter removed — only structural exclusions remain.
    info["reason"] = "; ".join(reasons) if reasons else "should have detected (BUG?)"
    return info


async def main() -> None:
    cfg = load_tv_config(_ROOT / "config" / "tradingview.yaml")
    mcp = MCPClient(MCPConfig.from_yaml_dict(cfg))
    await mcp.start()
    try:
        source = TVMCPDataSource(mcp)
        bars = await source.get_historical_ohlcv(
            OHLCVQuery(symbol="MNQ1!", timeframe=Timeframe.M5, count=500)
        )
        boxes, labels = await _pull(mcp)
    finally:
        await mcp.close()

    fcfg = FVGConfig()
    tick = Decimal("0.25")
    my_fvgs = FVGDetector(tick_size=tick, config=fcfg).scan_closed_bars(bars)

    paired = _pair(boxes, labels)
    win_start = int(bars[0].ts_utc.timestamp() * 1000)
    win_end = int(bars[-1].ts_utc.timestamp() * 1000)
    in_window = [z for z in paired if "_ts_ms" in z and win_start <= z["_ts_ms"] <= win_end]

    pine_remaining = list(in_window)
    matched: list[tuple[Any, Any]] = []
    extra_my: list[Any] = []
    for f in my_fvgs:
        target = (float(f.top), float(f.bottom))
        idx_m = None
        for i, z in enumerate(pine_remaining):
            if abs(float(z["high"]) - target[0]) < 1e-6 and abs(float(z["low"]) - target[1]) < 1e-6:
                idx_m = i
                break
        if idx_m is None:
            extra_my.append(f)
        else:
            matched.append((f, pine_remaining.pop(idx_m)))
    missed = pine_remaining

    print(f"# matched={len(matched)} missed={len(missed)} extra={len(extra_my)}")

    # Build chart.
    xs = [_ny(b.ts_utc) for b in bars]
    fig = go.Figure()
    fig.add_trace(
        go.Candlestick(
            x=xs,
            open=[float(b.open) for b in bars],
            high=[float(b.high) for b in bars],
            low=[float(b.low) for b in bars],
            close=[float(b.close) for b in bars],
            name="MNQ1! 5m",
            increasing_line_color="#22c55e",
            decreasing_line_color="#ef4444",
        )
    )
    end_x = xs[-1]

    # Faint background: my FVGs (so Patrick sees what code DID identify)
    for f in my_fvgs:
        color = "rgba(34,197,94,0.10)" if f.direction.value == "bullish" else "rgba(239,68,68,0.10)"
        fig.add_shape(
            type="rect",
            x0=_ny(f.mid_ts),
            x1=end_x,
            y0=float(f.bottom),
            y1=float(f.top),
            fillcolor=color,
            line={"width": 0},
            layer="below",
        )

    # MISSED — Pine has, my code doesn't. Bold red border + numbered label.
    missed_diagnostics = []
    for i, z in enumerate(missed, 1):
        ts = datetime.fromtimestamp(z["_ts_ms"] / 1000, tz=UTC)
        diag = _diagnose(float(z["high"]), float(z["low"]), ts, bars, fcfg, tick)
        missed_diagnostics.append((i, ts, z, diag))
        x0 = _ny(ts)
        fig.add_shape(
            type="rect",
            x0=x0,
            x1=end_x,
            y0=float(z["low"]),
            y1=float(z["high"]),
            fillcolor="rgba(255,0,0,0.0)",
            line={"width": 3, "color": "#ff0000"},
        )
        fig.add_annotation(
            x=x0,
            y=float(z["high"]),
            text=f"M{i}",
            showarrow=False,
            font={"color": "#ff0000", "size": 14, "family": "Arial Black"},
            bgcolor="rgba(255,255,255,0.9)",
            bordercolor="#ff0000",
            borderwidth=2,
        )

    # EXTRA — my code has, Pine doesn't. Bold purple border.
    for i, f in enumerate(extra_my, 1):
        x0 = _ny(f.mid_ts)
        fig.add_shape(
            type="rect",
            x0=x0,
            x1=end_x,
            y0=float(f.bottom),
            y1=float(f.top),
            fillcolor="rgba(168,85,247,0.0)",
            line={"width": 3, "color": "#a855f7", "dash": "dash"},
        )
        fig.add_annotation(
            x=x0,
            y=float(f.top),
            text=f"E{i}",
            showarrow=False,
            font={"color": "#a855f7", "size": 14, "family": "Arial Black"},
            bgcolor="rgba(255,255,255,0.9)",
            bordercolor="#a855f7",
            borderwidth=2,
        )

    fig.update_xaxes(rangeslider_visible=False)
    fig.update_layout(
        height=900,
        showlegend=False,
        title=(
            f"FVG diff review · MNQ1! 5m · "
            f"matched={len(matched)} missed={len(missed)} extra={len(extra_my)} · "
            f"NY ET"
        ),
    )

    # Append diagnostics table as annotations below chart in HTML.
    table_html_rows = [
        "<table border='1' cellpadding='6' style='border-collapse:collapse;font-family:monospace;font-size:13px;'>"
    ]
    table_html_rows.append(
        "<tr style='background:#fee'><th>#</th><th>NY ET (LEFT bar)</th><th>Direction</th>"
        "<th>Pine top</th><th>Pine bot</th><th>Size</th>"
        "<th>LEFT OHLC</th><th>MID OHLC</th><th>RIGHT OHLC</th>"
        "<th>Filter reason</th></tr>"
    )
    for i, ts, z, diag in missed_diagnostics:
        size = float(z["high"]) - float(z["low"])
        table_html_rows.append(
            f"<tr><td><b>M{i}</b></td><td>{_ny(ts).strftime('%Y-%m-%d %H:%M')}</td>"
            f"<td>{diag.get('direction', '?')}</td>"
            f"<td>{z['high']}</td><td>{z['low']}</td><td>{size:.2f}</td>"
            f"<td>{diag.get('left_ohlc', '-')}</td>"
            f"<td>{diag.get('mid_ohlc', '-')}</td>"
            f"<td>{diag.get('right_ohlc', '-')}</td>"
            f"<td>{diag.get('reason', '?')}</td></tr>"
        )
    for i, f in enumerate(extra_my, 1):
        # Extra: code has, Pine doesn't
        table_html_rows.append(
            f"<tr style='background:#f3e8ff'><td><b>E{i}</b></td>"
            f"<td>{_ny(f.mid_ts).strftime('%Y-%m-%d %H:%M')}</td>"
            f"<td>{f.direction.value}</td>"
            f"<td>{f.top}</td><td>{f.bottom}</td><td>{float(f.size):.2f}</td>"
            f"<td colspan=3>strength={f.strength.value}, has_disp={f.has_displacement}, "
            f"state={f.state.value}</td>"
            f"<td>code has, Pine doesn't (likely Pine FIFO maxSize=12 evicted)</td></tr>"
        )
    table_html_rows.append("</table>")
    diag_html = (
        "<h2 style='font-family:sans-serif'>Filter diagnostics — manually review each</h2>"
        + "\n".join(table_html_rows)
        + "<p style='font-family:sans-serif;color:#555'>M = missed (Pine has, my code doesn't). "
        "E = extra (my code has, Pine doesn't). "
        "Each shape on the chart is numbered to match this table.</p>"
    )

    out = _OUT / f"fvg_diff_review_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
    chart_html = fig.to_html(include_plotlyjs="inline", full_html=False)
    out.write_text(
        f"<!doctype html><html><head><meta charset='utf-8'><title>FVG diff review</title></head>"
        f"<body>{chart_html}{diag_html}</body></html>",
        encoding="utf-8",
    )
    print(f"# wrote {out}")


if __name__ == "__main__":
    asyncio.run(main())
