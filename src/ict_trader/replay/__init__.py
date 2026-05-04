"""Replay audit and observability helpers for M1 acceptance gates."""

from importlib import import_module
from typing import Any

from .closed_bar_adapter import m1_closed_bar_inputs_from_source_steps
from .observability import (
    ReplayAuditSummary,
    ReplayStage,
    ReplayStageStatus,
    ReplayStageSummary,
    build_replay_audit_summary,
)
from .runner import (
    M1BarDrivenCandleResult,
    M1BarDrivenReplayMetadata,
    M1BarDrivenRunner,
    M1BarDrivenRunResult,
    M1ClosedBarInput,
)

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "EntrySetup": (".entry_setup_smoke", "EntrySetup"),
    "EntrySetupSmokeSummary": (".entry_setup_smoke", "EntrySetupSmokeSummary"),
    "run_entry_setup_smoke": (".entry_setup_smoke", "run_entry_setup_smoke"),
}


def __getattr__(name: str) -> Any:
    if name not in _LAZY_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = _LAZY_EXPORTS[name]
    value = getattr(import_module(module_name, __name__), attr_name)
    globals()[name] = value
    return value


__all__ = [
    "EntrySetup",
    "EntrySetupSmokeSummary",
    "M1BarDrivenCandleResult",
    "M1BarDrivenReplayMetadata",
    "M1BarDrivenRunResult",
    "M1BarDrivenRunner",
    "M1ClosedBarInput",
    "ReplayAuditSummary",
    "ReplayStage",
    "ReplayStageStatus",
    "ReplayStageSummary",
    "build_replay_audit_summary",
    "m1_closed_bar_inputs_from_source_steps",
    "run_entry_setup_smoke",
]
