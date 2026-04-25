"""Print plain coordinates of missed/extra FVGs for manual chart review.

Output: tab-separated table to stdout + E:\\ICT Trading Workshop\\fvg_diff_coords_<ts>.md
Columns: tag | NY ET timestamp | direction | top | bottom | size
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig
from ict_trader.data_pipeline import OHLCVQuery, Timeframe, TVMCPDataSource
from ict_trader.data_pipeline.models import Candle
from ict_trader.pda_engine import FVGConfig, FVGDetector

_ROOT = Path(__file__).resolve().parents[1]
_OUT = Path("/mnt/e/ICT Trading Workshop")
_NY = ZoneInfo("America/New_York")


async def _pull(mcp: MCPClient) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    boxes_raw = await mcp.call("data_get_pine_boxes", {"study_filter": "+ts"})
    labels_raw = await mcp.call("data_get_pine_labels", {"study_filter": "+ts", "max_labels": 1000})
    boxes = [dict(z) for s in (boxes_raw.get("studies") or []) for z in (s.get("zones") or [])]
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


def _direction_from_bars(
    pine_top: float, pine_bot: float, pine_ts: datetime, bars: list[Candle]
) -> str:
    """Locate LEFT bar in our data and infer direction."""
    for i, b in enumerate(bars):
        if abs((b.ts_utc - pine_ts).total_seconds()) < 1:
            if i + 2 >= len(bars):
                return "?"
            left, right = b, bars[i + 2]
            if left.high < right.low:
                return "BULL"
            if left.low > right.high:
                return "BEAR"
            return "?"
    return "?"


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
    matched_n = 0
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
            matched_n += 1
            pine_remaining.pop(idx_m)
    missed = pine_remaining

    win_start_ny = bars[0].ts_utc.astimezone(_NY).strftime("%Y-%m-%d %H:%M ET")
    win_end_ny = bars[-1].ts_utc.astimezone(_NY).strftime("%Y-%m-%d %H:%M ET")

    lines: list[str] = []
    lines.append("# FVG diff coordinates — for manual chart review")
    lines.append(f"\n**MNQ1! 5m** | window NY ET: {win_start_ny} → {win_end_ny}")
    lines.append(f"**matched={matched_n} · missed={len(missed)} · extra={len(extra_my)}**\n")
    lines.append("## ❌ Missed (Pine has, my code doesn't)")
    lines.append(
        "\nGo to TV chart on MNQ1! 5m, navigate to NY ET timestamp, look at the box level.\n"
    )
    lines.append("| tag | NY ET (LEFT bar) | direction | top | bottom | size (pts) |")
    lines.append("|---|---|---|---|---|---|")
    for i, z in enumerate(missed, 1):
        ts = datetime.fromtimestamp(z["_ts_ms"] / 1000, tz=UTC)
        ny = ts.astimezone(_NY).strftime("%Y-%m-%d %H:%M")
        d = _direction_from_bars(float(z["high"]), float(z["low"]), ts, bars)
        size = float(z["high"]) - float(z["low"])
        lines.append(f"| **M{i}** | {ny} ET | {d} | {z['high']} | {z['low']} | {size:.2f} |")

    lines.append("\n## ⚠ Extra (my code has, Pine doesn't)")
    lines.append("\n| tag | NY ET (LEFT bar) | direction | top | bottom | size (pts) |")
    lines.append("|---|---|---|---|---|---|")
    for i, f in enumerate(extra_my, 1):
        ny = f.left_ts.astimezone(_NY).strftime("%Y-%m-%d %H:%M")
        lines.append(
            f"| **E{i}** | {ny} ET | {f.direction.value.upper()[:4]} | {f.top} | "
            f"{f.bottom} | {float(f.size):.2f} |"
        )

    lines.append(
        "\n---\n"
        "**Convention**: NY ET timestamp = **LEFT bar** of the 3-candle FVG pattern. "
        "On TV chart, jump to this bar; the next 2 bars (MID + RIGHT) complete the FVG. "
        "BISI = bullish (LEFT high < RIGHT low) · SIBI = bearish (LEFT low > RIGHT high). "
        "DST aware NY ET (UTC-4 summer / UTC-5 winter)."
    )

    out = _OUT / f"fvg_diff_coords_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\n# wrote {out}")


if __name__ == "__main__":
    asyncio.run(main())
