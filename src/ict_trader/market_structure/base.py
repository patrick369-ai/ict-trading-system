"""Detector protocol for the M1 market structure layer."""

from __future__ import annotations

from abc import abstractmethod
from typing import Protocol, runtime_checkable

from ..data_pipeline.models import Candle
from .models import MarketStructureEvent


class MarketStructureError(Exception):
    """Base class for market structure detector failures."""


class MarketStructureInputError(MarketStructureError, ValueError):
    """Input bars violate detector invariants."""


@runtime_checkable
class MarketStructureDetector(Protocol):
    """Public detector shape for new M1 code."""

    @abstractmethod
    def scan_closed_bars(self, bars: list[Candle]) -> list[MarketStructureEvent]:
        """Scan closed bars and return contract-visible structure events."""
        ...


__all__ = [
    "MarketStructureDetector",
    "MarketStructureError",
    "MarketStructureInputError",
]
