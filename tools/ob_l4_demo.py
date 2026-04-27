"""Phase 3 Order Block detector L4 closed-loop demo.

Per docs/design/order_block.md v1 §11 + Decision #23. Mirrors
`fvg_l4_demo.py` for OB — proves OrderBlockDetector + DisplacementDetector
output can drive Phase 6 Entry Model + BrokerAdapter `Order` mapping.

What this demo verifies (the L4 closed-loop guarantee for OB):
    1. Detector runs end-to-end on real TV-MCP / parquet data
    2. OrderBlock schema (4 variants x state x quality flags) carries
       enough for Phase 6 Entry Model + Phase 10 Risk Manager
    3. Trivial mapping function builds a valid `Order`:
         entry = OB.mt (Mean Threshold = 50%)
         SL    = OB outer extreme + 2 ticks
         TP    = entry + 1:2 RR
    4. Quality flags (Decision #21 generalized to OB) surface for
       Phase 5/6/7 downstream filtering — Phase 3 PILOT does not filter.

Default 5m / 300 bars (per Decision #20 + Phase 2 PILOT precedent).

Exits non-zero if no OB detected, or any candidate fails to map into
a valid `Order` (would indicate detector ↔ broker schema gap).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from decimal import Decimal
from pathlib import Path

from ict_trader.adapters.broker.factory import load_tv_config
from ict_trader.adapters.broker.models import Order, OrderSide, OrderType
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


def _pseudo_entry(ob: OrderBlock, sl_buffer: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """MT entry mode (Phase 6 Entry SOP will offer multiple modes).

    entry = OB.mt (50% mean threshold)
    SL    = OB outer extreme ± sl_buffer
    TP    = 1:2 RR
    """
    entry = ob.mt
    if ob.direction == FVGDirection.BULLISH:
        sl = ob.low - sl_buffer
        risk = entry - sl
        tp = entry + (risk * Decimal(2))
    else:
        sl = ob.high + sl_buffer
        risk = sl - entry
        tp = entry - (risk * Decimal(2))
    return entry, sl, tp


def _build_order_from_ob(ob: OrderBlock, sl_buffer: Decimal, qty: Decimal = Decimal("1")) -> Order:
    """OB → BrokerAdapter Order. Phase 6 Entry Models will replace this
    with their richer rules; the schema bridge guarantees it can."""
    entry, sl, tp = _pseudo_entry(ob, sl_buffer)
    side = OrderSide.BUY if ob.direction == FVGDirection.BULLISH else OrderSide.SELL
    return Order(
        symbol=ob.symbol,
        side=side,
        order_type=OrderType.LIMIT,
        qty=qty,
        limit_price=entry,
        sl_price=sl,
        tp_price=tp,
    )


def _print_table(obs: list[OrderBlock]) -> None:
    """Per Decision #21 — show quality flags alongside identification."""
    header = (
        f"{'cluster_last_ts':<25} {'dir':<8} {'type':<13} {'state':<10} "
        f"{'high':>10} {'low':>10} {'mt':>10} {'size':>6} "
        f"{'sweep':<6} {'cls':>3}"
    )
    print(header)
    print("-" * len(header))
    for ob in obs:
        # v2 (#019-r1): formation_type all UNCLASSIFIED in Phase 3.
        # Sweep column reads ``swept_liquidity_before`` quality flag directly.
        sweep_str = "Y" if ob.swept_liquidity_before else "—"
        print(
            f"{ob.cluster_last_ts.isoformat():<25} "
            f"{ob.direction.value:<8} {ob.formation_type.value:<13} {ob.state.value:<10} "
            f"{ob.high:>10} {ob.low:>10} {ob.mt:>10} {ob.size:>6} "
            f"{sweep_str:<6} {ob.cluster_size:>3}"
        )


def _validate_schema_bridge(obs: list[OrderBlock], sl_buffer: Decimal) -> tuple[int, list[str]]:
    """Map every entry-eligible OB (ACTIVE / TESTED) into a valid Order."""
    eligible = [o for o in obs if o.state in {OBState.ACTIVE, OBState.TESTED}]
    errors: list[str] = []
    success = 0
    for ob in eligible:
        try:
            order = _build_order_from_ob(ob, sl_buffer)
            _ = order.with_status(order.status)  # no-op state transition check
            success += 1
        except Exception as exc:
            errors.append(
                f"OB {ob.cluster_last_ts.isoformat()} "
                f"{ob.direction.value}/{ob.formation_type.value}: {exc}"
            )
    return success, errors


def _summary(bars: list[Candle], obs: list[OrderBlock]) -> dict[str, int | str]:
    state_counts: dict[str, int] = {}
    type_counts: dict[str, int] = {}
    direction_counts: dict[str, int] = {}
    swept_count = 0
    for ob in obs:
        state_counts[ob.state.value] = state_counts.get(ob.state.value, 0) + 1
        type_counts[ob.formation_type.value] = type_counts.get(ob.formation_type.value, 0) + 1
        direction_counts[ob.direction.value] = direction_counts.get(ob.direction.value, 0) + 1
        if ob.swept_liquidity_before:
            swept_count += 1
    validated_rate = state_counts.get("validated", 0) / max(len(obs), 1)
    # v2 (#025): MITIGATED state removed; type_counts will mostly show
    # UNCLASSIFIED in Phase 3 (Phase 4 MSS detector backfills REVERSAL/CONTINUATION).
    return {
        "bars": len(bars),
        "window_start": bars[0].ts_utc.isoformat() if bars else "(empty)",
        "window_end": bars[-1].ts_utc.isoformat() if bars else "(empty)",
        "ob_total": len(obs),
        "ob_active": state_counts.get("active", 0),
        "ob_tested": state_counts.get("tested", 0),
        "ob_validated": state_counts.get("validated", 0),
        "ob_broken": state_counts.get("broken", 0),
        "validated_rate": f"{validated_rate:.1%}",
        "swept_liquidity_before_count": swept_count,
        "unclassified_obs": type_counts.get("unclassified", 0),
        "reversal_obs": type_counts.get("reversal", 0),
        "continuation_obs": type_counts.get("continuation", 0),
        "bullish": direction_counts.get("bullish", 0),
        "bearish": direction_counts.get("bearish", 0),
    }


async def main_async(args: argparse.Namespace) -> int:
    symbol = args.symbol
    tf = Timeframe(args.timeframe)
    sl_buffer = Decimal(args.sl_buffer)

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

    obs = OrderBlockDetector().scan_closed_bars(bars)

    print()
    _print_table(obs)
    print()
    print("# summary:", _summary(bars, obs))

    print()
    print("# === L4 schema bridge: OB → BrokerAdapter Order ===")
    eligible_count = sum(1 for o in obs if o.state in {OBState.ACTIVE, OBState.TESTED})
    success, errors = _validate_schema_bridge(obs, sl_buffer)
    print(f"# eligible (ACTIVE+TESTED) OBs: {eligible_count}")
    print(f"# successfully mapped to valid Order: {success}/{eligible_count}")
    if errors:
        print("# schema bridge ERRORS:")
        for err in errors:
            print(f"#   {err}")
        return 1

    eligible_obs = [o for o in obs if o.state in {OBState.ACTIVE, OBState.TESTED}]
    if eligible_obs:
        sample = eligible_obs[0]
        order = _build_order_from_ob(sample, sl_buffer)
        print()
        print("# === sample Order (first eligible OB) ===")
        print(
            f"#   OB: {sample.direction.value}/{sample.formation_type.value} "
            f"@ cluster_last={sample.cluster_last_ts.isoformat()}"
        )
        print(
            f"#       high={sample.high} low={sample.low} mt={sample.mt} "
            f"cluster_size={sample.cluster_size}"
        )
        print(f"#   Order: {order.side.value} {order.qty} {order.symbol}")
        print(
            f"#          limit={order.limit_price} sl={order.sl_price} "
            f"tp={order.tp_price} status={order.status.value}"
        )
        print(f"#   local_id={order.local_id}")

    if not obs:
        print(
            "WARN: zero OBs detected — detector or data may have an issue",
            file=sys.stderr,
        )
        return 1
    print()
    print("# L4 closed-loop: PASS — OB schema is broker-ready")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--symbol", default="MNQ1!")
    p.add_argument(
        "--timeframe",
        default="5m",
        help="Default 5m per Decision #20 — Phase 2/3 PILOT lives on 5m+",
    )
    p.add_argument("--count", type=int, default=300)
    p.add_argument(
        "--sl-buffer",
        default="0.50",
        help="SL buffer past OB extreme (default 0.50 = 2 MNQ ticks)",
    )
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
