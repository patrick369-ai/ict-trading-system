"""PDA base Protocol — every PDA detector (FVG, OB, Breaker, ...) honors this shape.

Phase 2 PILOT locks the interface so Phase 3 batch rollout (OrderBlock,
Breaker, Propulsion, Unicorn, OTE) inherits it unchanged. Detector is a
**pure function** — no event emission, no Redis IO. Event wrapping happens
in Phase 5 `HTF_PDA_DETECTION_SOP` (see events.yaml).
"""

from __future__ import annotations

from abc import abstractmethod
from typing import Any, Protocol, runtime_checkable

from ..data_pipeline.models import Candle


class PDAError(Exception):
    """Base class for PDA detector failures."""


class PDAInputError(PDAError, ValueError):
    """Input bars violate invariants (mixed symbols, unclosed tail, bad order)."""


@runtime_checkable
class PDADetector(Protocol):
    """All PDA detectors share this signature — Phase 2 frozen."""

    @abstractmethod
    def scan_closed_bars(self, bars: list[Candle]) -> list[Any]:
        """Scan a closed-bar series and return detected PDA entities.

        Caller guarantees:
          - all bars share one symbol + timeframe
          - bars are time-ordered, no duplicates
          - every bar has is_closed=True (realtime consumers filter upstream)

        Returns concrete types (FVG, IFVG, OB, ...); Any is used at the
        Protocol level to keep the interface open for Phase 3 rollout.
        """
        ...
