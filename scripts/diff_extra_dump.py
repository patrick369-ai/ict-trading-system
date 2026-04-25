"""Dump 3-candle OHLC of every 'extra' FVG (my code has, Pine doesn't) for inspection."""

from __future__ import annotations

import asyncio
from datetime import datetime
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


def _bar_index(bars: list[Candle], ts_utc: datetime) -> int | None:
    for i, b in enumerate(bars):
        if abs((b.ts_utc - ts_utc).total_seconds()) < 1:
            return i
    return None


def _fmt_bar(label: str, b: Candle) -> str:
    ny = b.ts_utc.astimezone(_NY).strftime("%H:%M ET")
    return (
        f"  {label} {ny}: O={b.open} H={b.high} L={b.low} C={b.close} "
        f"body={abs(b.close - b.open)} range={b.high - b.low}"
    )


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
            pine_remaining.pop(idx_m)

    print(f"# {len(extra_my)} extra FVGs (my code has, Pine doesn't)")
    print()
    for i, f in enumerate(extra_my, 1):
        left_idx = _bar_index(bars, f.left_ts)
        if left_idx is None:
            print(f"E{i}: LEFT bar not in data window — boundary")
            continue
        left = bars[left_idx]
        mid = bars[left_idx + 1] if left_idx + 1 < len(bars) else None
        right = bars[left_idx + 2] if left_idx + 2 < len(bars) else None

        print(f"=== E{i} ===")
        print(
            f"  my fvg: dir={f.direction.value.upper()[:4]} "
            f"top={f.top} bot={f.bottom} size={f.size} "
            f"strength={f.strength.value} has_disp={f.has_displacement}"
        )
        print(f"  left_ts (NY): {f.left_ts.astimezone(_NY).strftime('%Y-%m-%d %H:%M ET')}")
        print(_fmt_bar("LEFT ", left))
        if mid:
            print(_fmt_bar("MID  ", mid))
        if right:
            print(_fmt_bar("RIGHT", right))

        # Verify geometry from raw bars
        if mid and right:
            if left.high < right.low:
                check = "BULL ✓ (LEFT.high < RIGHT.low → geometry holds)"
            elif left.low > right.high:
                check = "BEAR ✓ (LEFT.low > RIGHT.high → geometry holds)"
            else:
                check = f"❌ NO GAP — LEFT [{left.low},{left.high}] vs RIGHT [{right.low},{right.high}] overlap"
            print(f"  geometry check: {check}")

            # Check Pine should have created box: Pine bullish = high[3] < low[1]
            # In Pine indexing at "current" bar = right + 1 (the bar AFTER right)
            # so high[3] = right-2 = LEFT.high, low[1] = right.low
            # Same condition. Pine should also see this.
            print(
                f"  → Pine SAME condition: high[3]={left.high} < low[1]={right.low}? "
                f"{'YES' if left.high < right.low else 'NO'}"
            )

            # Check whether bar after right exists (Pine evaluates at bar AFTER right)
            after_right = bars[left_idx + 3] if left_idx + 3 < len(bars) else None
            if after_right:
                print(
                    f"  bar AFTER right (where Pine evaluates): "
                    f"{after_right.ts_utc.astimezone(_NY).strftime('%H:%M ET')} "
                    f"O={after_right.open} C={after_right.close}"
                )
        print()


if __name__ == "__main__":
    asyncio.run(main())
