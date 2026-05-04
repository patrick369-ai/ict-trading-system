"""Detector-backed M1 market structure event stack."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from itertools import pairwise

from ..data_pipeline.models import Candle
from ..pda_engine import (
    BPRDetector,
    BreakerConfig,
    BreakerDetector,
    CISDDetector,
    DisplacementDetector,
    EqualLevelsConfig,
    EqualLevelsDetector,
    FVGDetector,
    IFVGDetector,
    LiquidityPoolConfig,
    LiquidityPoolDetector,
    LiquiditySweepDetector,
    OpeningGapDetector,
    OrderBlockDetector,
    OTEZoneDetector,
    StructureEventConfig,
    StructureEventDetector,
    backfill_breaker_mss_confirmed,
    backfill_ob_formation_type,
)
from ..pda_engine.models import FVGState
from .base import MarketStructureInputError
from .models import MarketStructureEvent
from .projections import project_legacy_events


@dataclass(frozen=True)
class M1DetectorStackConfig:
    """Knobs for the repo-local M1 detector stack.

    ``require_contiguous_timestamps=False`` is only for closed-bar streams whose
    gaps were already accepted by the data/session-calendar boundary.
    """

    tick_size: Decimal | None = None
    require_contiguous_timestamps: bool = True
    liquidity_swing_length: int = 3
    structure_swing_length: int = 10
    displacement_lookback_bars: int = 60
    equal_levels_price_tolerance_ticks: int = 3
    equal_levels_smooth_tolerance_ticks: int = 2

    def resolved_tick_size(self, bars: list[Candle]) -> Decimal:
        return self.tick_size or infer_tick_size(bars)


class M1DetectorStack:
    """Run objective legacy detectors and project them to M1 contract events."""

    def __init__(self, config: M1DetectorStackConfig | None = None) -> None:
        self._config = config or M1DetectorStackConfig()

    def scan_closed_bars(self, bars: list[Candle]) -> list[MarketStructureEvent]:
        """Scan one closed candle series and return contract-visible events."""

        has_timestamp_gap = _validate_closed_series(
            bars,
            require_contiguous_timestamps=self._config.require_contiguous_timestamps,
        )
        if not bars:
            return []
        if has_timestamp_gap and self._config.tick_size is None:
            raise MarketStructureInputError(
                "tick_size is required when accepting non-contiguous timestamp gaps; "
                "pass a data/session-calendar verified detector config instead of "
                "inferring tick_size from gapped OHLC prices"
            )

        tick_size = self._config.resolved_tick_size(bars)
        fvgs = FVGDetector(tick_size).scan_closed_bars(bars)
        ifvgs = [
            ifvg
            for fvg in fvgs
            if fvg.state == FVGState.INVERTED
            for ifvg in [IFVGDetector().from_inverted_fvg(fvg, bars)]
            if ifvg is not None
        ]
        bprs = BPRDetector().scan_closed_bars(fvgs, bars)

        liquidity_pools = LiquidityPoolDetector(
            LiquidityPoolConfig(swing_length=self._config.liquidity_swing_length)
        ).scan_closed_bars(bars)
        liquidity_sweeps = LiquiditySweepDetector().scan_closed_bars(liquidity_pools, bars)
        equal_levels = EqualLevelsDetector(
            EqualLevelsConfig(
                price_tolerance=tick_size * self._config.equal_levels_price_tolerance_ticks,
                smooth_tolerance=tick_size * self._config.equal_levels_smooth_tolerance_ticks,
            )
        ).scan_closed_bars(liquidity_pools, bars)

        structure_events = StructureEventDetector(
            StructureEventConfig(swing_length=self._config.structure_swing_length)
        ).scan_closed_bars(bars)
        order_blocks = OrderBlockDetector().scan_closed_bars(bars)
        order_blocks = backfill_ob_formation_type(order_blocks, structure_events)
        breakers = BreakerDetector(BreakerConfig()).derive_from_obs(order_blocks, bars)
        breakers = backfill_breaker_mss_confirmed(breakers, structure_events, bars)

        ote_zones = OTEZoneDetector().scan_closed_bars(bars)
        opening_gaps = OpeningGapDetector().scan_closed_bars(bars)
        cisds = CISDDetector().scan_closed_bars(ifvgs)
        displacements = DisplacementDetector().find_validated(
            bars,
            window=timedelta(
                seconds=bars[0].timeframe.seconds() * self._config.displacement_lookback_bars
            ),
            end_ts=bars[-1].ts_utc,
        )

        return sorted(
            project_legacy_events(
                [
                    *fvgs,
                    *ifvgs,
                    *bprs,
                    *liquidity_pools,
                    *liquidity_sweeps,
                    *equal_levels,
                    *structure_events,
                    *displacements,
                    *order_blocks,
                    *breakers,
                    *ote_zones,
                    *opening_gaps,
                    *cisds,
                ]
            ),
            key=_event_sort_key,
        )


def scan_closed_candles_to_market_structure_events(
    bars: Iterable[Candle],
    *,
    config: M1DetectorStackConfig | None = None,
) -> list[MarketStructureEvent]:
    """Convenience API for detector-backed snapshot hydration."""

    return M1DetectorStack(config).scan_closed_bars(list(bars))


def infer_tick_size(bars: Iterable[Candle]) -> Decimal:
    """Infer the minimum observed price increment from OHLC values."""

    prices = sorted(
        {price for candle in bars for price in (candle.open, candle.high, candle.low, candle.close)}
    )
    diffs = [right - left for left, right in pairwise(prices) if right > left]
    return min(diffs) if diffs else Decimal("0.25")


def _validate_closed_series(
    bars: list[Candle],
    *,
    require_contiguous_timestamps: bool,
) -> bool:
    if not bars:
        return False
    symbol = bars[0].symbol
    timeframe = bars[0].timeframe
    expected_step = timedelta(seconds=timeframe.seconds())
    previous_ts = None
    seen_ts = set()
    has_timestamp_gap = False
    for idx, candle in enumerate(bars):
        if candle.symbol != symbol:
            raise MarketStructureInputError(
                f"bars[{idx}] symbol={candle.symbol!r} != expected {symbol!r}"
            )
        if candle.timeframe != timeframe:
            raise MarketStructureInputError(
                f"bars[{idx}] timeframe={candle.timeframe.value!r} "
                f"!= expected {timeframe.value!r}"
            )
        if not candle.is_closed:
            raise MarketStructureInputError(f"bars[{idx}] is not closed")
        if candle.ts_utc.tzinfo is None or candle.ts_utc.utcoffset() is None:
            raise MarketStructureInputError(f"bars[{idx}] timestamp must be timezone-aware UTC")
        if candle.ts_utc.utcoffset() != timedelta(0):
            raise MarketStructureInputError(f"bars[{idx}] timestamp must be UTC")
        if candle.ts_utc in seen_ts:
            raise MarketStructureInputError(
                f"duplicate candle timestamp {candle.ts_utc.isoformat()}"
            )
        if previous_ts is not None and candle.ts_utc < previous_ts:
            raise MarketStructureInputError("bars must be sorted by ts_utc ascending")
        if previous_ts is not None and candle.ts_utc - previous_ts != expected_step:
            has_timestamp_gap = True
            if require_contiguous_timestamps:
                raise MarketStructureInputError(
                    "timestamp continuity gap between "
                    f"{previous_ts.isoformat()} and {candle.ts_utc.isoformat()}; "
                    f"expected {expected_step.total_seconds():.0f}s step"
                )
        seen_ts.add(candle.ts_utc)
        previous_ts = candle.ts_utc
    return has_timestamp_gap


def _event_sort_key(event: MarketStructureEvent) -> tuple[object, str, str]:
    event_time = event.confirmed_at or event.formed_at
    return (event_time, event.family.value, event.event_type)


__all__ = [
    "M1DetectorStack",
    "M1DetectorStackConfig",
    "infer_tick_size",
    "scan_closed_candles_to_market_structure_events",
]
