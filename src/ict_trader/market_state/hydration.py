"""Hydrate ``MarketStateSnapshot`` from closed candles via detector output."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from ..data_pipeline.models import Candle, Timeframe
from ..market_structure.detector_stack import (
    M1DetectorStackConfig,
    scan_closed_candles_to_market_structure_events,
)
from .builder import (
    SnapshotRefResolutionError,
    build_market_state_snapshot,
    find_unresolved_event_source_refs,
)
from .models import MarketStateSnapshot


@dataclass(frozen=True)
class DetectorBackedSnapshotConfig:
    """Snapshot hydration settings for closed-bar replay."""

    detector_config: M1DetectorStackConfig | None = None
    recent_candle_limit: int = 500


def build_detector_backed_snapshot(
    closed_candles: Iterable[Candle],
    *,
    as_of: datetime | None = None,
    data_watermark: datetime | None = None,
    latest_price: Decimal | None = None,
    config: DetectorBackedSnapshotConfig | None = None,
) -> MarketStateSnapshot:
    """Build a contract-visible snapshot from closed candles.

    The output exposes only ``MarketStructureEvent`` and ``MarketStateSnapshot``
    contract fields; legacy detector objects stay private to the hydration path.
    """

    settings = config or DetectorBackedSnapshotConfig()
    bars = list(closed_candles)
    if not bars:
        raise ValueError("closed_candles is required")

    events = scan_closed_candles_to_market_structure_events(
        bars,
        config=settings.detector_config,
    )
    unresolved_source_refs = find_unresolved_event_source_refs(events)
    if unresolved_source_refs:
        raise SnapshotRefResolutionError("; ".join(unresolved_source_refs))

    recent = _recent_candles(bars, settings.recent_candle_limit)
    latest = bars[-1]
    snapshot_as_of = as_of or _candle_close_at(latest)
    watermark = data_watermark or latest.ts_utc
    return build_market_state_snapshot(
        symbol=latest.symbol,
        as_of=snapshot_as_of,
        base_timeframe=latest.timeframe,
        data_watermark=watermark,
        events=events,
        latest_price=latest_price,
        recent_candles={latest.timeframe: recent},
    )


def _recent_candles(bars: list[Candle], limit: int) -> list[Candle]:
    if limit <= 0:
        raise ValueError("recent_candle_limit must be positive")
    return bars[-limit:]


def _candle_close_at(candle: Candle) -> datetime:
    timeframe: Timeframe = candle.timeframe
    return candle.ts_utc + timedelta(seconds=timeframe.seconds())


__all__ = [
    "DetectorBackedSnapshotConfig",
    "build_detector_backed_snapshot",
]
