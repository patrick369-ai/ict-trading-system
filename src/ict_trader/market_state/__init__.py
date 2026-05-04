"""Market state snapshot public API for M1."""

from importlib import import_module
from typing import Any

from .builder import (
    SnapshotRefResolutionError,
    assert_snapshot_refs_resolve,
    build_market_state_snapshot,
    find_unresolved_event_source_refs,
    find_unresolved_snapshot_refs,
    iter_snapshot_visible_refs,
)
from .models import LiquidityMap, MarketStateSnapshot, StructureMap, TimeframeState

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "DetectorBackedSnapshotConfig": (".hydration", "DetectorBackedSnapshotConfig"),
    "build_detector_backed_snapshot": (".hydration", "build_detector_backed_snapshot"),
}


def __getattr__(name: str) -> Any:
    if name not in _LAZY_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = _LAZY_EXPORTS[name]
    value = getattr(import_module(module_name, __name__), attr_name)
    globals()[name] = value
    return value


__all__ = [
    "DetectorBackedSnapshotConfig",
    "LiquidityMap",
    "MarketStateSnapshot",
    "SnapshotRefResolutionError",
    "StructureMap",
    "TimeframeState",
    "assert_snapshot_refs_resolve",
    "build_detector_backed_snapshot",
    "build_market_state_snapshot",
    "find_unresolved_event_source_refs",
    "find_unresolved_snapshot_refs",
    "iter_snapshot_visible_refs",
]
