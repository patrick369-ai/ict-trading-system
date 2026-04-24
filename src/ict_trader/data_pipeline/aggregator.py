"""Multi-timeframe OHLCV aggregator.

Stage C-agg-min scope:
    - Batch aggregate a 1m bar list into 5m / 15m / 1h buckets.
    - Realtime incremental update: given the current HTF bar and a new 1m bar,
      return the updated HTF bar (same bucket) or a brand-new HTF bar (bucket
      roll-over).
    - Buckets are UTC-aligned: ``bucket_start = (ts // tf.seconds()) * tf.seconds()``.
      This is correct for 5m / 15m / 1h (they're all UTC-minute-aligned and the
      futures calendar respects UTC hours). 4h / 1d + ICT session boundaries
      (NY Open, London Open) are deferred to C-agg-full because session logic
      brings DST, weekend-splice, and Chicago vs NY alignment questions that
      Phase 2 FVG PILOT does not need.

Aggregation rule (standard OHLCV compression):
    open     = first.open
    high     = max(high)
    low      = min(low)
    close    = last.close
    volume   = sum(volume)
    source   = carry from the underlying bars (mixed sources unsupported)
    is_closed:
        True  if bucket_start + tf.seconds() ≤ now_utc  (window elapsed)
        False otherwise (still forming)
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import UTC, datetime
from decimal import Decimal

from .models import Candle, Timeframe


class AggregationError(ValueError):
    """Raised when input bars cannot be aggregated (mixed symbols, gaps, etc.)."""


def bucket_start(ts: datetime, target_tf: Timeframe) -> datetime:
    """Floor ``ts`` to the nearest ``target_tf`` bucket start (UTC)."""
    epoch = int(ts.replace(tzinfo=ts.tzinfo or UTC).timestamp())
    size = target_tf.seconds()
    floored = (epoch // size) * size
    return datetime.fromtimestamp(floored, tz=UTC)


def aggregate_batch(
    bars: list[Candle],
    target_tf: Timeframe,
    now_utc: datetime | None = None,
) -> list[Candle]:
    """Compress ``bars`` (expected to be a single-symbol M1 series) into ``target_tf``.

    Bars MUST share one ``symbol`` and ``timeframe=Timeframe.M1``. Mixing
    raises ``AggregationError``. Order of input does not matter — the function
    groups by bucket and sorts output by ``ts_utc``.
    """
    if not bars:
        return []
    symbol = bars[0].symbol
    source = bars[0].source
    for b in bars:
        if b.symbol != symbol:
            raise AggregationError(f"mixed symbols: expected {symbol}, got {b.symbol}")
        if b.timeframe != Timeframe.M1:
            raise AggregationError(f"aggregate_batch requires M1 input, got {b.timeframe.value}")

    buckets: OrderedDict[datetime, list[Candle]] = OrderedDict()
    for b in sorted(bars, key=lambda c: c.ts_utc):
        key = bucket_start(b.ts_utc, target_tf)
        buckets.setdefault(key, []).append(b)

    now = now_utc or datetime.now(tz=UTC)
    window = target_tf.seconds()
    out: list[Candle] = []
    for start, group in buckets.items():
        opens = group[0].open
        highs = max(c.high for c in group)
        lows = min(c.low for c in group)
        closes = group[-1].close
        volumes = sum((c.volume for c in group), Decimal(0))
        closes_at = start.timestamp() + window
        is_closed = closes_at <= now.timestamp()
        out.append(
            Candle(
                symbol=symbol,
                timeframe=target_tf,
                ts_utc=start,
                open=opens,
                high=highs,
                low=lows,
                close=closes,
                volume=volumes,
                source=source,
                is_closed=is_closed,
            )
        )
    return out


def update_realtime(
    current_htf: Candle | None,
    new_m1: Candle,
    target_tf: Timeframe,
    now_utc: datetime | None = None,
) -> Candle:
    """Apply a freshly-arrived M1 bar to the HTF bucket it belongs to.

    - If ``current_htf is None`` OR the new bar belongs to a later bucket,
      open a brand-new HTF bar from this single M1 bar.
    - Otherwise merge into ``current_htf`` (high/low/close/volume update).

    Used by realtime consumers: keep a per-target-tf "current HTF bar" cache,
    call this on every M1 tick, write the returned bar to state/Redis.
    """
    if new_m1.timeframe != Timeframe.M1:
        raise AggregationError(f"update_realtime requires M1 input, got {new_m1.timeframe.value}")
    start = bucket_start(new_m1.ts_utc, target_tf)
    now = now_utc or datetime.now(tz=UTC)
    window = target_tf.seconds()
    is_closed = start.timestamp() + window <= now.timestamp()

    if current_htf is None or current_htf.ts_utc != start:
        return Candle(
            symbol=new_m1.symbol,
            timeframe=target_tf,
            ts_utc=start,
            open=new_m1.open,
            high=new_m1.high,
            low=new_m1.low,
            close=new_m1.close,
            volume=new_m1.volume,
            source=new_m1.source,
            is_closed=is_closed,
        )

    if current_htf.symbol != new_m1.symbol:
        raise AggregationError(
            f"symbol mismatch in same bucket: {current_htf.symbol} vs {new_m1.symbol}"
        )

    return Candle(
        symbol=current_htf.symbol,
        timeframe=target_tf,
        ts_utc=current_htf.ts_utc,
        open=current_htf.open,
        high=max(current_htf.high, new_m1.high),
        low=min(current_htf.low, new_m1.low),
        close=new_m1.close,
        volume=current_htf.volume + new_m1.volume,
        source=current_htf.source,
        is_closed=is_closed,
    )
