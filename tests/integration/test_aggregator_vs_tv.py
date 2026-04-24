"""Cross-check code's 5m aggregation against TV's native 5m bars.

Pulls the last ~100 1m bars from TV, aggregates them with our aggregator,
then pulls the corresponding TV 5m bars directly. For each overlapping
closed bucket, the code output must match TV's to within tick-level
tolerance. This is the bedrock sanity check for Phase 2 FVG PILOT — if
code aggregation diverges from TV here, the FVG detector's visual cross-check
will be invalid.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig
from ict_trader.data_pipeline import (
    OHLCVQuery,
    Timeframe,
    TVMCPDataSource,
    aggregate_batch,
    bucket_start,
)

_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "tradingview.yaml"

# Tick tolerance for MNQ is 0.25; we allow up to 1 tick of drift because TV's
# final-minute boundary handling may differ by 1 bar at the edge.
_PRICE_TOL = Decimal("0.25")


@pytest.mark.requires_tv
async def test_code_m5_matches_tv_m5() -> None:
    mcp = MCPClient(MCPConfig.from_yaml_dict(load_tv_config(_CONFIG_PATH)))
    await mcp.start()
    try:
        source = TVMCPDataSource(mcp)
        m1 = await source.get_historical_ohlcv(
            OHLCVQuery(symbol="MNQ1!", timeframe=Timeframe.M1, count=200)
        )
        tv_m5 = await source.get_historical_ohlcv(
            OHLCVQuery(symbol="MNQ1!", timeframe=Timeframe.M5, count=50)
        )
    finally:
        await mcp.close()

    assert len(m1) >= 20, "not enough M1 bars for cross-check"
    assert len(tv_m5) >= 4, "not enough TV M5 bars for cross-check"

    code_m5 = aggregate_batch(m1, Timeframe.M5)
    # Map by ts_utc for pairing.
    tv_by_ts = {c.ts_utc: c for c in tv_m5}

    # The earliest M1 bar may fall inside a 5m bucket, leaving that bucket
    # partially populated. Drop any code bar whose bucket start predates or
    # equals the earliest M1's bucket — it lacks some constituent bars.
    earliest_m1_bucket = bucket_start(m1[0].ts_utc, Timeframe.M5)

    # Compare only closed code bars that fall within TV's returned window AND
    # have a fully populated 5-bar bucket.
    compared = 0
    mismatches: list[str] = []
    for code_bar in code_m5:
        if not code_bar.is_closed:
            continue
        if code_bar.ts_utc <= earliest_m1_bucket and m1[0].ts_utc > code_bar.ts_utc:
            continue  # partial leading bucket
        tv_bar = tv_by_ts.get(code_bar.ts_utc)
        if tv_bar is None:
            continue
        compared += 1
        diffs = []
        if abs(code_bar.open - tv_bar.open) > _PRICE_TOL:
            diffs.append(f"open {code_bar.open} vs {tv_bar.open}")
        if abs(code_bar.high - tv_bar.high) > _PRICE_TOL:
            diffs.append(f"high {code_bar.high} vs {tv_bar.high}")
        if abs(code_bar.low - tv_bar.low) > _PRICE_TOL:
            diffs.append(f"low {code_bar.low} vs {tv_bar.low}")
        if abs(code_bar.close - tv_bar.close) > _PRICE_TOL:
            diffs.append(f"close {code_bar.close} vs {tv_bar.close}")
        if diffs:
            mismatches.append(f"{code_bar.ts_utc.isoformat()}: " + ", ".join(diffs))

    assert (
        compared >= 3
    ), f"need ≥3 overlapping closed bars to trust the cross-check, got {compared}"
    assert not mismatches, (
        f"code aggregation diverges from TV M5 on {len(mismatches)}/{compared} "
        f"bars:\n" + "\n".join(mismatches[:10])
    )
