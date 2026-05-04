"""Market Structure Detector Layer public API for M1."""

from importlib import import_module
from typing import Any

from .base import MarketStructureDetector, MarketStructureError, MarketStructureInputError
from .models import (
    Direction,
    EntityRef,
    EventFamily,
    EventStatus,
    MarketStructureEvent,
    PriceZone,
    QualityFlags,
)

_LAZY_PROJECTION_EXPORTS: dict[str, tuple[str, str]] = {
    "M1DetectorStack": (".detector_stack", "M1DetectorStack"),
    "M1DetectorStackConfig": (".detector_stack", "M1DetectorStackConfig"),
    "UnsupportedLegacyProjectionError": (".projections", "UnsupportedLegacyProjectionError"),
    "infer_tick_size": (".detector_stack", "infer_tick_size"),
    "project_bpr": (".projections", "project_bpr"),
    "project_breaker_block": (".projections", "project_breaker_block"),
    "project_cisd": (".projections", "project_cisd"),
    "project_displacement": (".projections", "project_displacement"),
    "project_equal_levels": (".projections", "project_equal_levels"),
    "project_fvg": (".projections", "project_fvg"),
    "project_ifvg": (".projections", "project_ifvg"),
    "project_legacy_event": (".projections", "project_legacy_event"),
    "project_legacy_events": (".projections", "project_legacy_events"),
    "project_liquidity_pool": (".projections", "project_liquidity_pool"),
    "project_liquidity_sweep": (".projections", "project_liquidity_sweep"),
    "project_opening_gap": (".projections", "project_opening_gap"),
    "project_order_block": (".projections", "project_order_block"),
    "project_ote_zone": (".projections", "project_ote_zone"),
    "project_structure_event": (".projections", "project_structure_event"),
    "scan_closed_candles_to_market_structure_events": (
        ".detector_stack",
        "scan_closed_candles_to_market_structure_events",
    ),
}


def __getattr__(name: str) -> Any:
    if name not in _LAZY_PROJECTION_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = _LAZY_PROJECTION_EXPORTS[name]
    value = getattr(import_module(module_name, __name__), attr_name)
    globals()[name] = value
    return value

__all__ = [
    "Direction",
    "EntityRef",
    "EventFamily",
    "EventStatus",
    "M1DetectorStack",
    "M1DetectorStackConfig",
    "MarketStructureDetector",
    "MarketStructureError",
    "MarketStructureEvent",
    "MarketStructureInputError",
    "PriceZone",
    "QualityFlags",
    "UnsupportedLegacyProjectionError",
    "infer_tick_size",
    "project_bpr",
    "project_breaker_block",
    "project_cisd",
    "project_displacement",
    "project_equal_levels",
    "project_fvg",
    "project_ifvg",
    "project_legacy_event",
    "project_legacy_events",
    "project_liquidity_pool",
    "project_liquidity_sweep",
    "project_opening_gap",
    "project_order_block",
    "project_ote_zone",
    "project_structure_event",
    "scan_closed_candles_to_market_structure_events",
]
