"""Data models for setup_engine — transitions, trades, instrument specs."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..entry_engine.models import SetupModel, SetupState
from ..market_structure.models import Direction, EntityRef
from ..pda_engine.models import FVGDirection


class TransitionReason(StrEnum):
    """Why a state transition fired. Drives explain trail + simulator
    exit_reason aggregation."""

    TAP_TRIGGERED = "tap_triggered"  # ARMED → TRIGGERED (price overlap entry)
    INSTANT_FILL = "instant_fill"  # TRIGGERED → FILLED (v0 simplification)
    SL_HIT = "sl_hit"  # FILLED → CLOSED at SL
    TP1_PARTIAL = "tp1_partial"  # FILLED → FILLED (50% partial close)
    TP2_HIT = "tp2_hit"  # FILLED → CLOSED at TP2
    EOD_FORCE_CLOSE = "eod_force_close"  # FILLED → CLOSED at NY 15:55 ET (ADR-009)
    EXPIRED_NO_TRIGGER = "expired_no_trigger"  # ARMED → EXPIRED (entry_wait_bars)
    INVALIDATED_SL_BREACH = "invalidated_sl_breach"  # ARMED → INVALIDATED (close past SL)
    BIAS_FLIPPED = "bias_flipped"  # ARMED/FILLED → INVALIDATED (v1; placeholder)


class SetupDecisionStatus(StrEnum):
    """Contract status for setup-level decisions."""

    NOT_APPLICABLE = "not_applicable"
    CANDIDATE = "candidate"
    CONFIRMED = "confirmed"
    INVALIDATED = "invalidated"
    EXPIRED = "expired"


class SetupDecision(BaseModel):
    """M1 contract: setup validity before a trade candidate exists."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    snapshot_id: UUID
    plan_id: UUID
    setup_model: SetupModel
    status: SetupDecisionStatus
    direction: Direction | None = None
    decided_at: datetime
    evidence: list[EntityRef] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)
    invalidation: list[str] = Field(default_factory=list)
    explain: list[str] = Field(default_factory=list)

    @field_validator("direction")
    @classmethod
    def _disallow_neutral_direction(cls, value: Direction | None) -> Direction | None:
        if value == Direction.NEUTRAL:
            raise ValueError("SetupDecision.direction cannot be neutral")
        return value

    @field_validator("decided_at")
    @classmethod
    def _require_aware_decided_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("decided_at must be timezone-aware")
        return value

    @model_validator(mode="after")
    def _validate_confirmed_decision(self) -> SetupDecision:
        if self.status == SetupDecisionStatus.CONFIRMED:
            if self.direction is None:
                raise ValueError("confirmed SetupDecision requires direction")
            if not self.evidence:
                raise ValueError("confirmed SetupDecision requires evidence")
            if self.missing_requirements:
                raise ValueError("confirmed SetupDecision cannot have missing requirements")
            if self.invalidation:
                raise ValueError("confirmed SetupDecision cannot have invalidation")
        return self


# Aggregate exit_reasons surface in SimulatedTrade — subset of TransitionReason
# values that close a trade rather than just transitioning state.
EXIT_REASONS: Final[frozenset[TransitionReason]] = frozenset(
    {
        TransitionReason.SL_HIT,
        TransitionReason.TP2_HIT,
        TransitionReason.EOD_FORCE_CLOSE,
        TransitionReason.EXPIRED_NO_TRIGGER,
        TransitionReason.INVALIDATED_SL_BREACH,
        TransitionReason.BIAS_FLIPPED,
    }
)


class InstrumentSpec(BaseModel):
    """Tick value + dollar value for P&L computation.

    Defaults track MNQ (Micro E-mini Nasdaq-100):
        tick_size = 0.25 points; tick_value = $0.50; point_value = $2.0.
    Caller overrides per symbol (ES = $12.50/tick; NQ = $5/tick; MGC = $1/tick).
    """

    model_config = ConfigDict(frozen=True)

    symbol: str = "MNQ"
    tick_size: Decimal = Decimal("0.25")
    tick_value_dollars: Decimal = Decimal("0.50")  # $ per tick per contract

    @property
    def point_value_dollars(self) -> Decimal:
        """$ per 1.00 price-point per contract = tick_value / tick_size."""
        return self.tick_value_dollars / self.tick_size


class SetupTransitionEvent(BaseModel):
    """One state-machine transition event. Audit + replay record."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    setup_id: UUID
    ts: datetime  # bar timestamp when the transition fired
    from_state: SetupState
    to_state: SetupState
    reason: TransitionReason
    price_at_event: Decimal | None = None  # entry/sl/tp1/tp2 hit price
    bar_high: Decimal | None = None
    bar_low: Decimal | None = None
    bar_close: Decimal | None = None
    note: str = ""  # human-readable supplement


class SimulatedTrade(BaseModel):
    """One closed setup's trade record — what a paper-trading log would show.

    v0 contract:
        - 1 contract per setup (sizing留 v1 / Risk Manager Phase 10)
        - Slippage = 0 (fills at exact entry/SL/TP price)
        - TP1 = 50% partial, then SL → BE (per SOP yaml management.after_tp1)
          v0 simplification: BE move tracked via partial_exits; full close still
          happens at TP2 / EOD / SL (no early "BE stopped" exit yet)
    """

    model_config = ConfigDict(frozen=True)

    setup_id: UUID
    model_name: SetupModel
    symbol: str
    direction: FVGDirection

    armed_ts: datetime
    triggered_ts: datetime
    filled_ts: datetime  # v0: triggered_ts == filled_ts (instant fill)
    closed_ts: datetime
    exit_reason: TransitionReason

    entry_price: Decimal
    exit_price: Decimal
    sl_price: Decimal
    tp1_price: Decimal | None
    tp2_price: Decimal | None

    # Partial-close events: list of (ts, price, qty_pct, reason)
    partial_exits: list[tuple[datetime, Decimal, Decimal, TransitionReason]] = Field(
        default_factory=list
    )

    bars_in_trade: int

    pnl_points: Decimal  # net price-distance gain (direction-respecting),
    # accounting for partial-close weighted average
    pnl_ticks: Decimal
    pnl_dollars: Decimal | None = None  # None when InstrumentSpec not provided

    @model_validator(mode="after")
    def _validate(self) -> SimulatedTrade:
        if self.exit_reason not in EXIT_REASONS:
            raise ValueError(
                f"exit_reason {self.exit_reason} is not a closing reason "
                f"(expected one of {sorted(r.value for r in EXIT_REASONS)})"
            )
        if self.bars_in_trade < 0:
            raise ValueError(f"bars_in_trade ({self.bars_in_trade}) must be >= 0")
        return self
