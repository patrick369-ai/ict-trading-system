"""Entry Engine — Phase 6 entry-model detectors.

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
"""

from .base import AtomSnapshot, EntryDetectorError, EntryDetectorProtocol
from .models import Setup, SetupModel, SetupQualityFlags, SetupState, TradeCandidate
from .ote import OTEEntryConfig, OTEEntryDetector
from .unicorn import UnicornEntryConfig, UnicornEntryDetector

__all__ = [
    "AtomSnapshot",
    "EntryDetectorError",
    "EntryDetectorProtocol",
    "OTEEntryConfig",
    "OTEEntryDetector",
    "Setup",
    "SetupModel",
    "SetupQualityFlags",
    "SetupState",
    "TradeCandidate",
    "UnicornEntryConfig",
    "UnicornEntryDetector",
]
