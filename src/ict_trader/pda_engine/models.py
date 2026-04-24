"""FVG + IFVG data structures (Phase 2 PILOT).

Authoritative types per docs/design/fvg_detector.md v3 §2. FVG and IFVG are
separate entities linked by parent_fvg_id. When an FVG inverts it reaches
FVGState.INVERTED (terminal from that side) and spawns a new IFVG in
IFVGState.FORMED. Downstream consumers (Phase 5 Confluence / Phase 6 Entry /
Phase 7 Bias LLM / Phase 10 OrderMgr) read the fields declared here; their
schemas are Phase 2 frozen.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from ..data_pipeline.models import Timeframe


class FVGDirection(StrEnum):
    BULLISH = "bullish"  # BISI: K[i-1].high < K[i+1].low
    BEARISH = "bearish"  # SIBI: K[i-1].low  > K[i+1].high


class FVGState(StrEnum):
    ACTIVE = "active"
    TESTED = "tested"
    MITIGATED = "mitigated"
    INVERTED = "inverted"  # terminal, spawns companion IFVG


class IFVGState(StrEnum):
    FORMED = "formed"
    ACTIVE = "active"
    TESTED = "tested"
    VALIDATED = "validated"
    FAILED = "failed"


class FVGStrength(StrEnum):
    WEAK = "weak"
    QUIETLY_STRONG = "quietly_strong"
    EXCEPTIONAL = "exceptional"


_FVG_TRANSITIONS: dict[FVGState, frozenset[FVGState]] = {
    FVGState.ACTIVE: frozenset({FVGState.TESTED, FVGState.MITIGATED, FVGState.INVERTED}),
    FVGState.TESTED: frozenset({FVGState.MITIGATED, FVGState.INVERTED}),
    FVGState.MITIGATED: frozenset({FVGState.INVERTED}),  # Patrick Q4 addition
    FVGState.INVERTED: frozenset(),  # terminal
}


_IFVG_TRANSITIONS: dict[IFVGState, frozenset[IFVGState]] = {
    IFVGState.FORMED: frozenset({IFVGState.ACTIVE}),
    IFVGState.ACTIVE: frozenset({IFVGState.TESTED}),
    IFVGState.TESTED: frozenset({IFVGState.VALIDATED, IFVGState.FAILED}),
    IFVGState.VALIDATED: frozenset(),
    IFVGState.FAILED: frozenset(),
}


class IllegalFVGTransitionError(ValueError):
    """Attempted an FVG state transition not allowed by the machine."""


class IllegalIFVGTransitionError(ValueError):
    """Attempted an IFVG state transition not allowed by the machine."""


class FVG(BaseModel):
    """Fair Value Gap — 3-candle geometric imbalance.

    Formation is pure geometry (Patrick's 2026-04-24 override of the YAML
    ``formation_conditions.required`` which incorrectly listed displacement).
    Displacement / HTF alignment / Killzone are quality modifiers on this
    entity, never rejection criteria.
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection

    # Anchor-candle timestamps (detector does not duplicate OHLCV).
    left_ts: datetime  # K[i-1]
    mid_ts: datetime  # K[i]
    right_ts: datetime  # K[i+1]

    # Geometric bounds — always top > bottom regardless of direction.
    top: Decimal
    bottom: Decimal

    # State machine — validate_assignment keeps check_transition honest.
    state: FVGState = FVGState.ACTIVE
    state_history: list[tuple[FVGState, datetime]] = Field(default_factory=list)

    # Quality modifiers (never reject formation — design doc v3 §1).
    strength: FVGStrength
    has_displacement: bool | None = None  # None when ATR14 not yet available
    htf_aligned: bool | None = None  # Populated by Phase 7 bias engine
    in_killzone: bool | None = None  # Populated by Phase 5 time engine

    # When INVERTED, points at the spawned IFVG.
    inverted_into_id: UUID | None = None

    @property
    def ce(self) -> Decimal:
        """Consequent Encroachment — FVG 50% mid."""
        return (self.top + self.bottom) / Decimal(2)

    @property
    def size(self) -> Decimal:
        return self.top - self.bottom

    @staticmethod
    def check_transition(old: FVGState, new: FVGState) -> None:
        if old == new:
            return
        allowed = _FVG_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalFVGTransitionError(
                f"illegal FVG transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(self, new: FVGState, ts: datetime) -> FVG:
        """Return a copy at the new state (or self when unchanged).

        Records the transition in state_history even when copying — Phase 10
        position manager replays this trail.
        """
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        return FVG(**data)


class IFVG(BaseModel):
    """Inversion FVG — opposite-direction companion to a body-closed-through FVG."""

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    parent_fvg_id: UUID
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection  # opposite of parent

    top: Decimal  # inherited from parent FVG
    bottom: Decimal  # inherited from parent FVG
    formed_ts: datetime  # timestamp of the candle that inverted

    state: IFVGState = IFVGState.FORMED
    state_history: list[tuple[IFVGState, datetime]] = Field(default_factory=list)

    # Quality modifiers (per inversion_fvg.yaml high_probability_prerequisites).
    had_stop_hunt_before: bool | None = None
    had_displacement_on_invert: bool = False
    in_killzone: bool | None = None
    htf_aligned: bool | None = None

    @property
    def ce(self) -> Decimal:
        return (self.top + self.bottom) / Decimal(2)

    @property
    def size(self) -> Decimal:
        return self.top - self.bottom

    @staticmethod
    def check_transition(old: IFVGState, new: IFVGState) -> None:
        if old == new:
            return
        allowed = _IFVG_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalIFVGTransitionError(
                f"illegal IFVG transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(self, new: IFVGState, ts: datetime) -> IFVG:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        return IFVG(**data)
