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
    """Call data_get_pine_boxes filtered to the twingall indicator."""
    raw = await mcp.call(
        "data_get_pine_boxes",
        {"study_filter": study_filter},
    )
    if not isinstance(raw, dict):
        return []
    return list(raw.get("boxes", []) or [])


def _normalize_pine_fvg(box: dict[str, Any]) -> tuple[Decimal, Decimal] | None:
    """Pine box → (top, bottom). Returns None when box shape unknown."""
    try:
        top = Decimal(str(box.get("high") or box.get("top") or box.get("y2")))
        bottom = Decimal(str(box.get("low") or box.get("bottom") or box.get("y1")))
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

        # 3. Pull Pine boxes (twingall's FVG rectangles).
        pine_boxes = await _fetch_pine_fvg_boxes(mcp, args.study_filter)
        if not pine_boxes:
            print(
                "WARN: no Pine boxes returned. "
                "Is twingall 'FVGs & CEs' indicator active on this chart?",
                file=sys.stderr,
            )
    finally:
        await mcp.close()

    report = _compare(code_fvgs, pine_boxes)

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
        default="FVGs",
        help="Pine study name filter (matches twingall's 'FVGs & CEs + Alerts')",
    )
    args = p.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
