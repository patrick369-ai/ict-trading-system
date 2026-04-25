"""Detailed diff report between code FVG detector and twingall+ts Pine indicator.

Lists every missed (Pine has, code missing) and extra (code has, Pine missing)
with timestamp, price, direction, and likely cause. Output markdown to
E:\\ICT Trading Workshop\\fvg_pine_diff_report_<ts>.md.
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
from ict_trader.pda_engine.fvg import (
    _crosses_session_break,
)

_ROOT = Path(__file__).resolve().parents[1]
_OUT = Path("/mnt/e/ICT Trading Workshop")
_NY = ZoneInfo("America/New_York")


def _ny(ts: datetime) -> str:
    return ts.astimezone(_NY).strftime("%Y-%m-%d %H:%M ET")


async def _pull_pine(
    mcp: MCPClient, study: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    boxes_raw = await mcp.call("data_get_pine_boxes", {"study_filter": study})
    labels_raw = await mcp.call("data_get_pine_labels", {"study_filter": study, "max_labels": 1000})
    boxes = [
        {**z, "_study": s.get("name")}
        for s in (boxes_raw.get("studies") or [])
        for z in (s.get("zones") or [])
    ]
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


def _diagnose_why_missed(
    pine_top: float,
    pine_bot: float,
    pine_ts: datetime,
    bars: list[Candle],
    cfg: FVGConfig,
    tick_size: Decimal,
) -> str:
    """Try to find the 3-bar window in my data corresponding to this Pine FVG
    and report which filter (if any) rejected it.
    """
    # Pine label.x = bar_index-3 = LEFT bar; ts attached is time[3] = LEFT bar timestamp.
    # Find LEFT bar in my data.
    left_idx = None
    for i, b in enumerate(bars):
        if abs((b.ts_utc - pine_ts).total_seconds()) < 1:
            left_idx = i
            break
    if left_idx is None:
        return "LEFT bar ts not in my data window (boundary)"
    if left_idx + 2 >= len(bars):
        return "RIGHT bar (LEFT+2) past data window end"

    left, mid, right = bars[left_idx], bars[left_idx + 1], bars[left_idx + 2]

    # Check geometry.
    p_top = Decimal(str(pine_top))
    p_bot = Decimal(str(pine_bot))
    if left.high < right.low:
        direction = "BULLISH"
        my_top, my_bot = right.low, left.high
    elif left.low > right.high:
        direction = "BEARISH"
        my_top, my_bot = left.low, right.high
    else:
        # Pine sees gap; my data doesn't?
        return (
            f"GEOMETRY MISMATCH: my left=[{left.low},{left.high}] "
            f"right=[{right.low},{right.high}] no gap"
        )

    if my_top != p_top or my_bot != p_bot:
        return f"GEOMETRY DRIFT: my [{my_bot},{my_top}] vs Pine [{p_bot},{p_top}]"

    # Geometry matches; which structural filter rejected?
    # (v4: doji filter removed — only session-break + min-size remain)
    reasons = []
    if _crosses_session_break(left, right, mid.timeframe):
        reasons.append(
            f"SESSION-BREAK rejected (gap {(right.ts_utc - left.ts_utc).total_seconds()}s "
            f"> {2 * mid.timeframe.seconds()}s)"
        )
    if (my_top - my_bot) < cfg.min_size_ticks * tick_size:
        reasons.append(
            f"MIN-SIZE rejected (size={my_top - my_bot} < {cfg.min_size_ticks * tick_size})"
        )

    return (
        "; ".join(reasons)
        if reasons
        else (f"PASSED ALL FILTERS — should have been detected ({direction})")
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
        boxes, labels = await _pull_pine(mcp, "+ts")
    finally:
        await mcp.close()

    fcfg = FVGConfig()
    tick = Decimal("0.25")
    my_fvgs = FVGDetector(tick_size=tick, config=fcfg).scan_closed_bars(bars)

    paired = _pair(boxes, labels)
    win_start = int(bars[0].ts_utc.timestamp() * 1000)
    win_end = int(bars[-1].ts_utc.timestamp() * 1000)
    in_window = [z for z in paired if "_ts_ms" in z and win_start <= z["_ts_ms"] <= win_end]

    # Match my FVGs to Pine zones in window by (top, bottom) exact.
    pine_remaining = list(in_window)
    matched_pairs: list[tuple[Any, Any]] = []
    extra_my: list[Any] = []
    for f in my_fvgs:
        target = (float(f.top), float(f.bottom))
        idx_match = None
        for i, z in enumerate(pine_remaining):
            if abs(float(z["high"]) - target[0]) < 1e-6 and abs(float(z["low"]) - target[1]) < 1e-6:
                idx_match = i
                break
        if idx_match is None:
            extra_my.append(f)
        else:
            matched_pairs.append((f, pine_remaining.pop(idx_match)))
    missed_pine = pine_remaining

    # Build report.
    lines: list[str] = []
    lines.append("# FVG diff report — code vs twingall+ts Pine indicator")
    lines.append(f"\n**Generated**: {datetime.now(tz=UTC).isoformat()}")
    lines.append(
        f"**Symbol**: MNQ1!  /  **Timeframe**: 5m  /  **Window** (UTC): "
        f"{bars[0].ts_utc.isoformat()} → {bars[-1].ts_utc.isoformat()}"
    )
    lines.append(f"**Window** (NY ET): {_ny(bars[0].ts_utc)} → {_ny(bars[-1].ts_utc)}")
    lines.append(
        f"\n**Counts**: my FVG={len(my_fvgs)} · "
        f"Pine in-window={len(in_window)} · "
        f"matched={len(matched_pairs)} · "
        f"missed={len(missed_pine)} · "
        f"extra={len(extra_my)}"
    )
    align = len(matched_pairs) / max(len(matched_pairs) + len(missed_pine) + len(extra_my), 1)
    lines.append(f"**Alignment**: {align:.1%}")

    # Missed table
    lines.append(f"\n## ❌ Missed — Pine has, my detector doesn't ({len(missed_pine)})")
    if missed_pine:
        lines.append("\n| # | NY ET | Direction | Top | Bottom | Size | Likely cause |")
        lines.append("|---|---|---|---|---|---|---|")
        for i, z in enumerate(missed_pine, 1):
            ts = datetime.fromtimestamp(z["_ts_ms"] / 1000, tz=UTC)
            top = float(z["high"])
            bot = float(z["low"])
            cause = _diagnose_why_missed(top, bot, ts, bars, fcfg, tick)
            # Pine doesn't directly tell direction, infer from cause output if any
            direction = "?"
            if "BULLISH" in cause:
                direction = "BULL"
            elif "BEARISH" in cause:
                direction = "BEAR"
            lines.append(
                f"| {i} | {_ny(ts)} | {direction} | {top} | {bot} | {top - bot:.2f} | {cause} |"
            )

    # Extra table
    lines.append(f"\n## ⚠ Extra — my detector has, Pine doesn't ({len(extra_my)})")
    if extra_my:
        lines.append(
            "\n| # | NY ET (mid bar) | Direction | Top | Bottom | Size | Strength | Has displacement |"
        )
        lines.append("|---|---|---|---|---|---|---|---|")
        for i, f in enumerate(extra_my, 1):
            lines.append(
                f"| {i} | {_ny(f.mid_ts)} | {f.direction.value} | {f.top} | "
                f"{f.bottom} | {f.size} | {f.strength.value} | {f.has_displacement} |"
            )

    # Matched summary
    lines.append("\n## ✅ Matched (sample first 10) — both Pine & code agree")
    if matched_pairs:
        lines.append("\n| # | NY ET | Direction | Top | Bottom | State |")
        lines.append("|---|---|---|---|---|---|")
        for i, (f, _z) in enumerate(matched_pairs[:10], 1):
            lines.append(
                f"| {i} | {_ny(f.mid_ts)} | {f.direction.value} | {f.top} | "
                f"{f.bottom} | {f.state.value} |"
            )
        if len(matched_pairs) > 10:
            lines.append(f"\n*({len(matched_pairs) - 10} more matched, omitted for brevity)*")

    # Notes
    lines.append("\n## Notes for review")
    lines.append(
        "- **SESSION-BREAK / MIN-SIZE rejected** = structural exclusions. "
        "(v4 since 2026-04-25: doji filter removed. Cross-session geometric gaps "
        "are NWOG/NDOG/settlement-gap PDAs detected by Phase 5, not by the FVG "
        "detector — they are not lost, they are routed to a different detector.)"
    )
    lines.append(
        "- **GEOMETRY DRIFT** (rare) = my OHLCV differs from Pine's chart bars by tick. "
        "Investigate data source consistency."
    )
    lines.append(
        "- **PASSED ALL FILTERS — should have been detected** = bug in detector "
        "or pairing/timestamp ambiguity. Investigate per-case."
    )
    lines.append(
        "- **Extra (my has, Pine doesn't)** = price-collision pairing lost ts on Pine side, "
        "or boundary ts edge cases. If 'extra' grows large, revisit pairing heuristic."
    )

    out_file = _OUT / f"fvg_pine_diff_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    out_file.write_text("\n".join(lines), encoding="utf-8")
    print(f"# wrote {out_file}")
    print(
        f"# alignment {align:.1%} matched={len(matched_pairs)} "
        f"missed={len(missed_pine)} extra={len(extra_my)}"
    )


if __name__ == "__main__":
    asyncio.run(main())
