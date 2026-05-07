"""Entry Engine contract exports and legacy detector compatibility.

Sprint 3.3 v0:
    - Setup data structures (models.py) and detector base (base.py)
    - Unicorn entry detector (unicorn.py) — Sprint 3.3.A
    - OTE entry detector (ote.py) — Sprint 3.3.B

v0 contract: each detector is a pure function over an ``AtomSnapshot`` +
``DailyBiasOutput``;emits zero or more ``Setup`` instances in ``state=ARMED``
with full entry/SL/TP arithmetic, supporting atom refs, quality flags, and a
human-readable explain trail. State-machine evolution (TRIGGERED / EXPIRED /
INVALIDATED) is the responsibility of downstream Order Engine / Risk Manager
in v1.

M1 cleanup note:
    The contract-facing import path is intentionally lightweight. ``Setup`` is
    a legacy compatibility shape and ``TradeCandidate`` is the M1 candidate
    contract. Legacy detector classes and ``AtomSnapshot`` are loaded lazily so
    planning/setup flow imports do not pull detector-private schemas.
"""

from importlib import import_module
from typing import Any

from ..core import SetupModel
from .models import (
    OTESpecificFlags,
    Setup,
    SetupQualityFlags,
    SetupState,
    SpecificFlags,
    TradeCandidate,
    UnicornSpecificFlags,
)

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "AtomSnapshot": (".base", "AtomSnapshot"),
    "EntryDetectorError": (".base", "EntryDetectorError"),
    "EntryDetectorProtocol": (".base", "EntryDetectorProtocol"),
    "OTEEntryConfig": (".ote", "OTEEntryConfig"),
    "OTEEntryDetector": (".ote", "OTEEntryDetector"),
    "UnicornEntryConfig": (".unicorn", "UnicornEntryConfig"),
    "UnicornEntryDetector": (".unicorn", "UnicornEntryDetector"),
}


def __getattr__(name: str) -> Any:
    if name not in _LAZY_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = _LAZY_EXPORTS[name]
    value = getattr(import_module(module_name, __name__), attr_name)
    globals()[name] = value
    return value


__all__ = [
    "AtomSnapshot",
    "EntryDetectorError",
    "EntryDetectorProtocol",
    "OTEEntryConfig",
    "OTEEntryDetector",
    "OTESpecificFlags",
    "Setup",
    "SetupModel",
    "SetupQualityFlags",
    "SetupState",
    "SpecificFlags",
    "TradeCandidate",
    "UnicornEntryConfig",
    "UnicornEntryDetector",
    "UnicornSpecificFlags",
]
