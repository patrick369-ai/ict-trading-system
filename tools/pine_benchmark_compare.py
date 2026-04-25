"""Automated Pine benchmark alignment check (ADR-004 §Decision.4 hard gate).

Benchmark: "FVGs & CEs + Alerts: simple & efficient method" by twingall
           (https://www.tradingview.com/v/5MXFwNal/)

Prerequisite: Patrick has the twingall FVG indicator ADDED AND VISIBLE on
the target TV chart (MNQ1! 5m typically). This script reads the indicator's
drawings via TV MCP's `data_get_pine_boxes` + `data_get_pine_labels`,
computes our detector's output on the same bar window, pairs them by
timestamp, and emits a JSON alignment report.

Usage::

    python tools/pine_benchmark_compare.py --symbol MNQ1! --tf 5m --count 500

Output: `data/reports/pine_alignment_<symbol>_<tf>_<ts>.json` with::

    {
      "matched": N,
      "missed":  M,      # Pine has, we don't
      "extra":   E,      # we have, Pine doesn't
      "alignment_pct": X,
      "hard_gate_70pct_pass": bool,
      "pairs": [ ... diff per FVG ... ]
    }

Hard gate: alignment_pct >= 70. Below that, Phase 2 PILOT halts per design
doc v3 §6.2 + ADR-004 §Decision.4.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig
from ict_trader.data_pipeline import OHLCVQuery, Timeframe, TVMCPDataSource
from ict_trader.data_pipeline.models import Candle
from ict_trader.pda_engine import FVGDetector
from ict_trader.pda_engine.models import FVG

_ROOT = Path(__file__).resolve().parents[1]
_HARD_GATE = Decimal("0.70")
_TICK_TOL = Decimal("0.25")  # MNQ 1 tick; Pine/code geometry must be within 1 tick


async def _fetch_bars(mcp: MCPClient, symbol: str, tf: Timeframe, count: int) -> list[Candle]:
    source = TVMCPDataSource(mcp)
    bars: list[Candle] = await source.get_historical_ohlcv(
        OHLCVQuery(symbol=symbol, timeframe=tf, count=count)
    )
    return bars


async def _fetch_pine_fvg_boxes(mcp: MCPClient, study_filter: str) -> list[dict[str, Any]]:
    """Call data_get_pine_boxes and unwrap the studies[i].zones envelope."""
    args: dict[str, Any] = {}
    if study_filter:
        args["study_filter"] = study_filter
    raw = await mcp.call("data_get_pine_boxes", args)
    if not isinstance(raw, dict):
        return []
    studies = raw.get("studies", []) or []
    out: list[dict[str, Any]] = []
    for s in studies:
        if not isinstance(s, dict):
            continue
        zones = s.get("zones") or []
        for z in zones:
            if isinstance(z, dict):
                out.append({**z, "_study": s.get("name")})
    return out


async def _fetch_pine_fvg_labels(mcp: MCPClient, study_filter: str) -> list[dict[str, Any]]:
    """Pull the +ts export indicator's labels (text=ms-epoch, price=box edge anchor)."""
    args: dict[str, Any] = {"max_labels": 1000}
    if study_filter:
        args["study_filter"] = study_filter
    raw = await mcp.call("data_get_pine_labels", args)
    if not isinstance(raw, dict):
        return []
    out: list[dict[str, Any]] = []
    for s in raw.get("studies", []) or []:
        if not isinstance(s, dict):
            continue
        for lbl in s.get("labels") or []:
            if isinstance(lbl, dict):
                out.append(lbl)
    return out


def _pair_zones_with_timestamps(
    zones: list[dict[str, Any]], labels: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Each label.price equals one of (zone.high, zone.low) — that's how the
    Pine fork was written (label anchored at LEFT bar's price = box top OR
    bottom depending on direction).

    We greedy-match by price. Each label can attach to at most one zone,
    each zone gets at most one label. zones without label = no ts.
    """
    by_price: dict[float, list[int]] = {}
    for i, z in enumerate(zones):
        for key in ("high", "low"):
            v = z.get(key)
            if v is None:
                continue
            by_price.setdefault(round(float(v), 4), []).append(i)
    used: set[int] = set()
    paired = list(zones)
    for lbl in labels:
        price = lbl.get("price")
        ts_text = lbl.get("text")
        if price is None or not ts_text:
            continue
        candidates = by_price.get(round(float(price), 4), [])
        for idx in candidates:
            if idx in used:
                continue
            try:
                ts_ms = int(ts_text)
            except (TypeError, ValueError):
                continue
            paired[idx] = {**paired[idx], "_ts_ms": ts_ms}
            used.add(idx)
            break
    return paired


def _normalize_pine_fvg(box: dict[str, Any]) -> tuple[Decimal, Decimal] | None:
    """Pine zone → (top, bottom). Returns None when shape unknown."""
    try:
        top_raw = box.get("high") or box.get("top") or box.get("y2")
        bottom_raw = box.get("low") or box.get("bottom") or box.get("y1")
        if top_raw is None or bottom_raw is None:
            return None
        top = Decimal(str(top_raw))
        bottom = Decimal(str(bottom_raw))
    except Exception:
        return None
    if top == bottom:
        return None
    return (max(top, bottom), min(top, bottom))


def _compare(code_fvgs: list[FVG], pine_boxes: list[dict[str, Any]]) -> dict[str, Any]:
    pine_pairs: list[tuple[Decimal, Decimal]] = []
    for box in pine_boxes:
        norm = _normalize_pine_fvg(box)
        if norm is not None:
            pine_pairs.append(norm)

    matched: list[dict[str, Any]] = []
    missed: list[tuple[Decimal, Decimal]] = list(pine_pairs)

    for fvg in code_fvgs:
        best_idx: int | None = None
        best_err = Decimal("1e9")
        for i, (p_top, p_bot) in enumerate(missed):
            err = abs(p_top - fvg.top) + abs(p_bot - fvg.bottom)
            if err < best_err:
                best_err = err
                best_idx = i
        if best_idx is not None and best_err <= _TICK_TOL * Decimal(2):
            p = missed.pop(best_idx)
            matched.append(
                {
                    "code_top": str(fvg.top),
                    "code_bot": str(fvg.bottom),
                    "pine_top": str(p[0]),
                    "pine_bot": str(p[1]),
                    "ts": fvg.mid_ts.isoformat(),
                    "dir": fvg.direction.value,
                    "state": fvg.state.value,
                    "abs_err": str(best_err),
                }
            )

    extra = [
        {
            "code_top": str(f.top),
            "code_bot": str(f.bottom),
            "ts": f.mid_ts.isoformat(),
            "dir": f.direction.value,
            "state": f.state.value,
        }
        for f in code_fvgs
        if not any(m["ts"] == f.mid_ts.isoformat() for m in matched)
    ]
    total_union = len(matched) + len(missed) + len(extra)
    alignment = Decimal(len(matched)) / Decimal(max(total_union, 1))

    return {
        "matched": len(matched),
        "missed": len(missed),
        "extra": len(extra),
        "alignment_pct": str(alignment),
        "hard_gate_70pct_pass": alignment >= _HARD_GATE,
        "pairs": matched,
        "missed_pine": [{"top": str(p[0]), "bot": str(p[1])} for p in missed],
        "extra_code": extra,
    }


async def main_async(args: argparse.Namespace) -> int:
    cfg = load_tv_config(_ROOT / "config" / "tradingview.yaml")
    mcp = MCPClient(MCPConfig.from_yaml_dict(cfg))
    await mcp.start()
    try:
        # 1. Make sure chart is the right symbol/tf (detector fetch also does this).
        bars = await _fetch_bars(mcp, args.symbol, Timeframe(args.timeframe), args.count)
        if not bars:
            print("ERROR: no bars from TV", file=sys.stderr)
            return 2

        # 2. Run our detector.
        code_fvgs = FVGDetector(tick_size=Decimal(args.tick_size)).scan_closed_bars(bars)

        # 3. Pull Pine boxes + labels (the +ts export fork exposes timestamps).
        pine_boxes = await _fetch_pine_fvg_boxes(mcp, args.study_filter)
        pine_labels = await _fetch_pine_fvg_labels(mcp, args.study_filter)
        if not pine_boxes:
            print(
                "WARN: no Pine boxes returned. " "Is the +ts indicator active on this chart?",
                file=sys.stderr,
            )
    finally:
        await mcp.close()

    # 4. Pair zones with their LEFT-bar timestamp from labels.
    zones_with_ts = _pair_zones_with_timestamps(pine_boxes, pine_labels)
    paired_count = sum(1 for z in zones_with_ts if "_ts_ms" in z)
    print(f"# pairing: {paired_count}/{len(zones_with_ts)} Pine zones got a timestamp")

    # 5. Filter Pine zones to my data's [first_bar, last_bar] UTC window.
    if not bars:
        return 2
    win_start_ms = int(bars[0].ts_utc.timestamp() * 1000)
    win_end_ms = int(bars[-1].ts_utc.timestamp() * 1000)
    in_window = [
        z for z in zones_with_ts if "_ts_ms" in z and win_start_ms <= z["_ts_ms"] <= win_end_ms
    ]
    print(f"# my data window: {bars[0].ts_utc.isoformat()} → {bars[-1].ts_utc.isoformat()}")
    print(
        f"# Pine zones in my window (by ts): {len(in_window)} " f"(of {len(zones_with_ts)} total)"
    )

    report = _compare(code_fvgs, in_window)
    report["pine_total_zones"] = len(zones_with_ts)
    report["pine_zones_in_window"] = len(in_window)
    report["pine_zones_with_ts"] = paired_count
    report["my_window_start"] = bars[0].ts_utc.isoformat()
    report["my_window_end"] = bars[-1].ts_utc.isoformat()

    out_dir = _ROOT / "data" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_symbol = args.symbol.replace("!", "").replace("/", "_")
    out = out_dir / f"pine_alignment_{safe_symbol}_{args.timeframe}_{ts}.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False))

    print(f"# wrote {out}")
    print(
        f"# alignment {report['alignment_pct']}  "
        f"matched={report['matched']}  missed={report['missed']}  extra={report['extra']}  "
        f"gate_70pct={'PASS' if report['hard_gate_70pct_pass'] else 'FAIL'}"
    )
    return 0 if report["hard_gate_70pct_pass"] else 1


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--symbol", default="MNQ1!")
    p.add_argument("--timeframe", default="5m")
    p.add_argument("--count", type=int, default=500)
    p.add_argument("--tick-size", default="0.25")
    p.add_argument(
        "--study-filter",
        default="+ts",
        help=(
            "Pine study name filter. Default '+ts' matches our fork "
            "'FVGs & CEs + Alerts: simple method (+ts export)'. "
            "Use 'FVGs' to fall back to original twingall (no timestamps → window filter disabled)."
        ),
    )
    args = p.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
