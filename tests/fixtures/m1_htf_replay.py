"""INN-64 offline HTF / multi-timeframe fixture policy helpers."""

from __future__ import annotations

from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from ict_trader.data_pipeline import (
    AggregationError,
    Candle,
    CandleSeries,
    Timeframe,
    aggregate_batch,
    bucket_start,
)

OFFLINE_HTF_AGGREGATION_SOURCE_ID = "m1-offline-htf-fixtures-v1"
OFFLINE_HTF_AGGREGATION_DATASET_ID = "m1-offline-mnq-1m-htf-aggregation-policy-gate"
OFFLINE_HTF_AGGREGATION_SYMBOL = "MNQ"
OFFLINE_HTF_AGGREGATION_AS_OF = datetime(2026, 5, 1, 14, 0, tzinfo=UTC)
OFFLINE_HTF_AGGREGATED_TIMEFRAMES = (Timeframe.M5, Timeframe.M15, Timeframe.H1)
OFFLINE_HTF_NO_GO_TIMEFRAMES = (Timeframe.H4, Timeframe.D1)
OFFLINE_HTF_FIXTURE_POLICY = {
    Timeframe.M5: "deterministic_m1_aggregation",
    Timeframe.M15: "deterministic_m1_aggregation",
    Timeframe.H1: "deterministic_m1_aggregation",
    Timeframe.H4: "no_go_without_session_calendar_policy_or_recorded_fixture",
    Timeframe.D1: "no_go_without_session_calendar_policy_or_recorded_fixture",
}


def build_offline_htf_m1_candle_series() -> CandleSeries:
    """Return a fully closed 60-bar M1 fixture for M5 / M15 / H1 aggregation tests."""

    start = datetime(2026, 5, 1, 13, 0, tzinfo=UTC)
    candles = tuple(_m1_fixture_candle(index=index, start=start) for index in range(60))
    source_id = f"{OFFLINE_HTF_AGGREGATION_SOURCE_ID}:{OFFLINE_HTF_AGGREGATION_DATASET_ID}"
    return CandleSeries(
        id=uuid5(
            NAMESPACE_URL,
            ":".join(
                [
                    OFFLINE_HTF_AGGREGATION_SOURCE_ID,
                    OFFLINE_HTF_AGGREGATION_DATASET_ID,
                    OFFLINE_HTF_AGGREGATION_SYMBOL,
                    Timeframe.M1.value,
                ]
            ),
        ),
        source_id=source_id,
        symbol=OFFLINE_HTF_AGGREGATION_SYMBOL,
        timeframe=Timeframe.M1,
        candles=candles,
    )


def build_offline_htf_recent_candles(
    series: CandleSeries | None = None,
    *,
    as_of: datetime = OFFLINE_HTF_AGGREGATION_AS_OF,
    target_timeframes: tuple[Timeframe, ...] = OFFLINE_HTF_AGGREGATED_TIMEFRAMES,
) -> dict[Timeframe, list[Candle]]:
    """Build snapshot-ready recent candles for accepted deterministic HTF targets."""

    base_series = series or build_offline_htf_m1_candle_series()
    recent_candles: dict[Timeframe, list[Candle]] = {Timeframe.M1: list(base_series.candles)}
    for timeframe in target_timeframes:
        aggregated = aggregate_offline_m1_to_closed_htf(
            base_series,
            timeframe,
            as_of=as_of,
        )
        recent_candles[timeframe] = list(aggregated.candles)
    return recent_candles


def aggregate_offline_m1_to_closed_htf(
    series: CandleSeries,
    target_tf: Timeframe,
    *,
    as_of: datetime = OFFLINE_HTF_AGGREGATION_AS_OF,
) -> CandleSeries:
    """Aggregate only fully supported closed M1 buckets into accepted HTF targets."""

    _validate_target_timeframe(target_tf)
    _require_utc(as_of, "as_of")
    candles = _validated_m1_fixture_candles(series, as_of=as_of)
    expected_m1_count = target_tf.seconds() // Timeframe.M1.seconds()
    buckets = _bucket_groups(candles, target_tf)
    partial_buckets = {
        start: len(group) for start, group in buckets.items() if len(group) != expected_m1_count
    }
    if partial_buckets:
        details = ", ".join(
            f"{start.isoformat()} has {count}/{expected_m1_count}"
            for start, count in partial_buckets.items()
        )
        raise _data_error(f"partial {target_tf.value} bucket(s): {details}")

    aggregated = aggregate_batch(list(candles), target_tf, now_utc=as_of)
    closed_candles: list[Candle] = []
    for candle in aggregated:
        bucket_end = candle.ts_utc + timedelta(seconds=target_tf.seconds())
        if bucket_end > as_of:
            raise _data_error(
                f"{target_tf.value} bucket ending {bucket_end.isoformat()} is later than "
                f"as_of {as_of.isoformat()}"
            )
        if not candle.is_closed:
            raise _data_error(f"{target_tf.value} bucket {candle.ts_utc.isoformat()} is not closed")
        closed_candles.append(
            candle.model_copy(
                update={
                    "raw": {
                        "aggregation_policy": OFFLINE_HTF_FIXTURE_POLICY[target_tf],
                        "input_series_id": str(series.id),
                        "input_source_id": series.source_id,
                        "target_timeframe": target_tf.value,
                        "required_m1_bars": expected_m1_count,
                        "bucket_end_utc": bucket_end.isoformat(),
                    }
                }
            )
        )

    return CandleSeries(
        id=uuid5(NAMESPACE_URL, f"{series.id}:aggregated:{target_tf.value}"),
        source_id=f"{series.source_id}:aggregated:{target_tf.value}",
        symbol=series.symbol,
        timeframe=target_tf,
        candles=tuple(closed_candles),
    )


def _m1_fixture_candle(*, index: int, start: datetime) -> Candle:
    price = Decimal("10000") + Decimal(index)
    ts_utc = start + timedelta(minutes=index)
    source = f"local_fixture:{OFFLINE_HTF_AGGREGATION_SOURCE_ID}:{OFFLINE_HTF_AGGREGATION_DATASET_ID}"
    return Candle(
        symbol=OFFLINE_HTF_AGGREGATION_SYMBOL,
        timeframe=Timeframe.M1,
        ts_utc=ts_utc,
        open=price,
        high=price + Decimal("2"),
        low=price - Decimal("3"),
        close=price + Decimal("0.5"),
        volume=Decimal(100 + index),
        source=source,
        is_closed=True,
        raw={
            "fixture_source_id": OFFLINE_HTF_AGGREGATION_SOURCE_ID,
            "dataset_id": OFFLINE_HTF_AGGREGATION_DATASET_ID,
            "row_index": index,
        },
    )


def _validate_target_timeframe(target_tf: Timeframe) -> None:
    if target_tf in OFFLINE_HTF_NO_GO_TIMEFRAMES:
        raise _data_error(
            f"{target_tf.value} aggregation is no-go until a session / calendar policy or "
            "versioned recorded fixture is accepted"
        )
    if target_tf not in OFFLINE_HTF_AGGREGATED_TIMEFRAMES:
        raise _data_error(f"unsupported offline HTF target timeframe {target_tf.value!r}")


def _validated_m1_fixture_candles(
    series: CandleSeries,
    *,
    as_of: datetime,
) -> tuple[Candle, ...]:
    if series.timeframe != Timeframe.M1:
        raise _data_error(
            f"fixture policy requires an M1 CandleSeries, got {series.timeframe.value!r}"
        )
    if not series.candles:
        raise _data_error("fixture policy requires at least one M1 candle")

    seen_ts: set[datetime] = set()
    sources: set[str] = set()
    previous_ts: datetime | None = None
    expected_step = timedelta(seconds=Timeframe.M1.seconds())
    for candle in series.candles:
        if candle.symbol != series.symbol:
            raise _data_error(
                f"mixed symbol in M1 fixture: expected {series.symbol!r}, got {candle.symbol!r}"
            )
        if candle.timeframe != Timeframe.M1:
            raise _data_error(
                f"mixed timeframe in M1 fixture: expected '1m', got {candle.timeframe.value!r}"
            )
        _require_utc(candle.ts_utc, "candle.ts_utc")
        if candle.ts_utc in seen_ts:
            raise _data_error(f"duplicate M1 candle timestamp {candle.ts_utc.isoformat()}")
        if previous_ts is not None:
            if candle.ts_utc <= previous_ts:
                raise _data_error("M1 candles must be strictly increasing by ts_utc")
            if candle.ts_utc - previous_ts != expected_step:
                raise _data_error(
                    "1m continuity gap before "
                    f"{candle.ts_utc.isoformat()}: previous {previous_ts.isoformat()}"
                )
        if not candle.is_closed:
            raise _data_error(f"open M1 candle cannot feed HTF aggregation: {candle.ts_utc.isoformat()}")
        close_time = candle.ts_utc + expected_step
        if close_time > as_of:
            raise _data_error(
                f"future leakage: M1 candle closing {close_time.isoformat()} is later than "
                f"as_of {as_of.isoformat()}"
            )
        seen_ts.add(candle.ts_utc)
        sources.add(candle.source)
        previous_ts = candle.ts_utc

    if len(sources) != 1:
        raise _data_error(f"mixed source tags in M1 fixture: {sorted(sources)}")
    return tuple(series.candles)


def _bucket_groups(
    candles: tuple[Candle, ...],
    target_tf: Timeframe,
) -> OrderedDict[datetime, list[Candle]]:
    groups: OrderedDict[datetime, list[Candle]] = OrderedDict()
    for candle in candles:
        groups.setdefault(bucket_start(candle.ts_utc, target_tf), []).append(candle)
    return groups


def _require_utc(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise _data_error(f"{field_name} must be timezone-aware UTC")


def _data_error(message: str) -> AggregationError:
    return AggregationError(f"[data] offline HTF aggregation policy: {message}")


__all__ = [
    "OFFLINE_HTF_AGGREGATED_TIMEFRAMES",
    "OFFLINE_HTF_AGGREGATION_AS_OF",
    "OFFLINE_HTF_AGGREGATION_DATASET_ID",
    "OFFLINE_HTF_AGGREGATION_SOURCE_ID",
    "OFFLINE_HTF_AGGREGATION_SYMBOL",
    "OFFLINE_HTF_FIXTURE_POLICY",
    "OFFLINE_HTF_NO_GO_TIMEFRAMES",
    "aggregate_offline_m1_to_closed_htf",
    "build_offline_htf_m1_candle_series",
    "build_offline_htf_recent_candles",
]
