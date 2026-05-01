"""Entry model data structures and M1 candidate contract.

Sprint 3.3.A scaffolding (Phase 6 entry models):
    Setup is the legacy entry-model detector emit product. In M1 it is a
    compatibility shape only: it must be projected through TradingPlan and a
    confirmed SetupDecision before any TradeCandidate exists.

    Historically, Setup was what an entry-model detector (Unicorn / OTE) emits when the
    geometric / temporal preconditions of its SOP are satisfied. v0 emits
    only the ARMED state (entry/SL/TP locked, supporting atoms recorded);
    TRIGGERED / EXPIRED / INVALIDATED state transitions are deferred to v1
    when the Order Engine / Risk Manager need to react.

Direction-respecting trade arithmetic (validator enforces, never gates emit):
    BULLISH (LONG):  sl_price < entry_price < tp1_price (< tp2_price)
    BEARISH (SHORT): tp2_price (< tp1_price) < entry_price < sl_price

Quality flags follow the project-wide None convention (Decision #21 +
``feedback_quality_flag_none_convention``): None == "layer 缺失 / 未知 pending
backfill", NOT False. Consumer compares with ``is True`` / ``is False``.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..core import SetupModel
from ..data_pipeline.models import Timeframe
from ..market_structure.models import Direction, EntityRef, PriceZone


class SetupState(StrEnum):
    """Setup lifecycle.

    v0 only emits ARMED. The remaining states are reserved for v1 when the
    Order Engine / Risk Manager track active setups across bars:

        ARMED        — geometric / temporal precondition satisfied; entry/SL/TP
                       locked; awaiting LTF trigger (per SOP step 7 for Unicorn).
        TRIGGERED    — LTF trigger fired (price tapped entry zone + LTF CISD).
        FILLED       — broker confirms fill.
        CLOSED       — position closed (TP / SL / manual / EOD).
        EXPIRED      — entry_wait_bars elapsed without trigger.
        INVALIDATED  — bias flipped / overlap broken before trigger.
    """

    ARMED = "armed"
    TRIGGERED = "triggered"
    FILLED = "filled"
    CLOSED = "closed"
    EXPIRED = "expired"
    INVALIDATED = "invalidated"


class SetupQualityFlags(BaseModel):
    """Decision #21 quality modifiers — never gate emit.

    Only ``bias_aligned`` is mandatory because both Unicorn and OTE evaluate
    the daily bias direction inline at detection time. Every other field
    follows the project None convention:
        None  → layer 未实现 / data not available (e.g. killzone before time
                engine ships, news_blackout before news adapter ships)
        True  → quality good
        False → quality poor (still emits, downstream may downweight)

    Model-specific fields (overlap_size_ticks for Unicorn,
    entered_at_sweet_spot for OTE) live here rather than per-model subclasses
    to keep Setup serializable as one shape.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Core (v0 always populated by detectors)
    bias_aligned: bool

    # Time / news (None until time-engine + news-adapter ship)
    killzone: bool | None = None
    news_blackout: bool | None = None

    # Bias-derived
    htf_narrative_clear: bool | None = None  # daily_bias.confidence >= threshold

    # OTE-specific
    dealing_range_clear: bool | None = None
    entered_at_sweet_spot: bool | None = None

    # Unicorn-specific
    overlap_size_ticks: int | None = None

    # Liquidity proximity
    near_dol: bool | None = None


class Setup(BaseModel):
    """Entry-model命中产物 — emit 时已携带完整 entry/SL/TP arithmetic.

    Frozen — downstream Engine constructs a new Setup for state transitions
    (no in-place mutation). v0 only emits ``state=ARMED``.

    ``supporting_atom_refs`` maps a model-specific role label (e.g. "breaker",
    "fvg", "mss", "sweep", "ote_zone") to the atom entity's UUID, so any
    consumer can rehydrate the full structural context for explain / audit.
    """

    model_config = ConfigDict(frozen=True, validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    model_name: SetupModel
    symbol: str
    timeframe: Timeframe
    direction: Direction  # BULLISH = LONG, BEARISH = SHORT
    formation_ts: datetime  # bar that completed all detection steps

    # Trade arithmetic — entry + protective + targets
    entry_price: Decimal
    sl_price: Decimal
    tp1_price: Decimal | None = None  # may be None when no opposing pool found
    tp2_price: Decimal | None = None  # may be None when DOL not set on bias

    state: SetupState = SetupState.ARMED

    # Audit + traceability
    supporting_atom_refs: dict[str, UUID]
    quality_flags: SetupQualityFlags
    explain: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_trade_arithmetic(self) -> Setup:
        """Direction-respecting price ordering — never gates emit, but
        catches detector bugs that put SL on the wrong side of entry (would
        mean instant SL on fill — clearly broken arithmetic, not a quality flag)."""
        if self.direction == Direction.BULLISH:
            if self.sl_price >= self.entry_price:
                raise ValueError(
                    f"BULLISH setup requires sl_price ({self.sl_price}) "
                    f"< entry_price ({self.entry_price})"
                )
            if self.tp1_price is not None and self.tp1_price <= self.entry_price:
                raise ValueError(
                    f"BULLISH setup requires tp1_price ({self.tp1_price}) "
                    f"> entry_price ({self.entry_price})"
                )
            if self.tp2_price is not None and self.tp2_price <= self.entry_price:
                raise ValueError(
                    f"BULLISH setup requires tp2_price ({self.tp2_price}) "
                    f"> entry_price ({self.entry_price})"
                )
        else:  # BEARISH
            if self.sl_price <= self.entry_price:
                raise ValueError(
                    f"BEARISH setup requires sl_price ({self.sl_price}) "
                    f"> entry_price ({self.entry_price})"
                )
            if self.tp1_price is not None and self.tp1_price >= self.entry_price:
                raise ValueError(
                    f"BEARISH setup requires tp1_price ({self.tp1_price}) "
                    f"< entry_price ({self.entry_price})"
                )
            if self.tp2_price is not None and self.tp2_price >= self.entry_price:
                raise ValueError(
                    f"BEARISH setup requires tp2_price ({self.tp2_price}) "
                    f"< entry_price ({self.entry_price})"
                )
        return self

    @property
    def risk_per_unit(self) -> Decimal:
        """Absolute SL distance — direction-agnostic; downstream sizing 用。"""
        return abs(self.entry_price - self.sl_price)

    @property
    def rr_to_tp1(self) -> Decimal | None:
        if self.tp1_price is None:
            return None
        return abs(self.tp1_price - self.entry_price) / self.risk_per_unit

    @property
    def rr_to_tp2(self) -> Decimal | None:
        if self.tp2_price is None:
            return None
        return abs(self.tp2_price - self.entry_price) / self.risk_per_unit

    def model_dump_explain(self) -> dict[str, Any]:
        """Compact dict for log / trade-plan rendering — risks bleeding into
        prod path so kept on Setup itself rather than a sibling formatter."""
        return {
            "id": str(self.id),
            "model": self.model_name.value,
            "symbol": self.symbol,
            "timeframe": self.timeframe.value,
            "direction": self.direction.value,
            "entry": str(self.entry_price),
            "sl": str(self.sl_price),
            "tp1": None if self.tp1_price is None else str(self.tp1_price),
            "tp2": None if self.tp2_price is None else str(self.tp2_price),
            "rr_to_tp1": None if self.rr_to_tp1 is None else str(self.rr_to_tp1),
            "rr_to_tp2": None if self.rr_to_tp2 is None else str(self.rr_to_tp2),
            "state": self.state.value,
            "explain": list(self.explain),
            "supporting": {k: str(v) for k, v in self.supporting_atom_refs.items()},
        }


class TradeCandidate(BaseModel):
    """M1 contract: setup wrapped into a risk-ready trade candidate."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    setup_decision_id: UUID
    plan_id: UUID
    symbol: str
    direction: Direction
    entry_zone: PriceZone | None = None
    entry_price: Decimal
    stop_price: Decimal
    target_prices: list[Decimal] = Field(min_length=1)
    expires_at: datetime | None = None
    confluence_score: Decimal | None = None
    evidence: list[EntityRef] = Field(default_factory=list)
    created_at: datetime

    @field_validator("direction")
    @classmethod
    def _disallow_neutral_direction(cls, value: Direction) -> Direction:
        if value == Direction.NEUTRAL:
            raise ValueError("TradeCandidate.direction cannot be neutral")
        return value

    @field_validator("created_at", "expires_at")
    @classmethod
    def _require_aware_datetimes(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("TradeCandidate datetime fields must be timezone-aware")
        return value

    @model_validator(mode="after")
    def _validate_trade_arithmetic(self) -> TradeCandidate:
        if self.direction == Direction.BULLISH:
            if self.stop_price >= self.entry_price:
                raise ValueError("bullish TradeCandidate requires stop_price < entry_price")
            wrong_side_targets = [
                target for target in self.target_prices if target <= self.entry_price
            ]
            if wrong_side_targets:
                raise ValueError("bullish TradeCandidate targets must be above entry_price")
        else:
            if self.stop_price <= self.entry_price:
                raise ValueError("bearish TradeCandidate requires stop_price > entry_price")
            wrong_side_targets = [
                target for target in self.target_prices if target >= self.entry_price
            ]
            if wrong_side_targets:
                raise ValueError("bearish TradeCandidate targets must be below entry_price")
        return self

    @property
    def risk_per_unit(self) -> Decimal:
        return abs(self.entry_price - self.stop_price)
