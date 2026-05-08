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

Model-specific quality flags (per W1-01 §17.4 isolation directive + W2-08
``EntryModelProtocol`` v1 spec §3.2 / §4) live on ``Setup.specific_flags``
as a discriminated-union sub-model. v1 materialises ``UnicornSpecificFlags``
(INN-170) and ``OTESpecificFlags`` (INN-171); other entry models migrate
in their own EXEC issues.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..core import SetupModel as SetupModel  # mypy: explicit re-export for downstream detectors
from ..data_pipeline.models import Timeframe
from ..market_structure.models import Direction, EntityRef, PriceZone
from ..time_engine.models import KillzoneTier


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

    ``bias_aligned`` is three-valued (Decision #25 + INN-199 弹性原则
    2026-05-08 lock — None ≠ False):
        True  → daily-bias direction matches setup direction (atom geometry)
        False → daily-bias direction opposes setup direction
        None  → daily-bias direction is NEUTRAL (no alignment information,
                still emits — bias is a soft confluence quality flag, NOT a
                hard gate; ConfluenceEngine bias_alignment subscore consumes
                MarketNarrative.directional_bias directly and treats NEUTRAL
                as a 0.5 mid-score, never as a -reject)

    Every other field follows the project None convention:
        None  → layer 未实现 / data not available (e.g. killzone before time
                engine ships, news_blackout before news adapter ships)
        True  → quality good
        False → quality poor (still emits, downstream may downweight)

    Model-specific fields (``dealing_range_clear`` / ``entered_at_sweet_spot`` /
    ``overlap_size_ticks``) are kept on this generic shape for back-compat
    with downstream ConfluenceEngine calculators / fixtures that still read
    them directly (W3-01 wave-3+ migration tracks dropping these). Both
    Unicorn (INN-170) and OTE (INN-171) detectors no longer populate them
    here — the canonical location is now the per-model ``*SpecificFlags``
    discriminated-union arm on ``Setup.specific_flags`` (per W1-01 §17.4
    isolation directive + W2-08 spec §3.2 / §4).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Core (v0 always populated by detectors). Three-valued per INN-199.
    bias_aligned: bool | None

    # Time / news (None until time-engine + news-adapter ship)
    killzone: bool | None = None
    news_blackout: bool | None = None

    # Bias-derived
    htf_narrative_clear: bool | None = None  # daily_bias.confidence >= threshold

    # Legacy model-specific carry-over fields (retained for ConfluenceEngine
    # calculator back-compat; v1 detectors no longer populate — read from
    # ``Setup.specific_flags`` instead — W1-01 isolation directive).
    dealing_range_clear: bool | None = None
    entered_at_sweet_spot: bool | None = None
    overlap_size_ticks: int | None = None

    # Liquidity proximity
    near_dol: bool | None = None


class UnicornSpecificFlags(BaseModel):
    """Unicorn-specific quality flags (per W2-08 spec §4.1 + INN-170 v1 extensions).

    SOP source: ``knowledge/sops/entry/unicorn.yaml``. Three-valued logic
    (Decision #21 + project None convention):
        None  → corresponding input layer not provided / atom missing
        True  → quality good
        False → quality poor (still emits — soft confluence only)

    v1 extensions (INN-170 wave-3): four soft-confluence flags fed by
    upstream Inducement (W1-04) / TimeEngine (W2-01) / SmtDivergence
    (W2-06) / HTFPDAOverlap (W1-05) detectors. None of these gate ARMED
    formation — Breaker∩FVG geometric overlap is still the only emit
    trigger. ConfluenceEngine integration (W3-01) consumes these via the
    deciding-layer score only, not the entry-model trigger path.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_name: Literal[SetupModel.UNICORN] = SetupModel.UNICORN

    # Geometry — overlap zone size (per unicorn.yaml step 6 + min_overlap_ticks)
    overlap_size_ticks: int | None = None  # >=0; None when computation unavailable

    # Pre-formation event confluence (v0 helpers; per unicorn.yaml steps 2/3/5)
    had_recent_sweep: bool | None = None  # CLASSIFIED LiquiditySweep w/ had_reversal in lookback
    had_recent_mss: bool | None = None  # MSS event matching direction in lookback
    had_recent_displacement: bool | None = None  # Displacement matching direction in lookback

    # Breaker confirmation (pass-through of BreakerBlock.mss_confirmed)
    breaker_mss_confirmed: bool | None = None

    # v1 (INN-170) — Inducement (W1-04) confluence
    prior_inducement_swept: bool | None = None  # SWEPT inducement in lookback before Breaker

    # v1 (INN-170) — Killzone tier (W2-01 TimeEngine quality flag, no hard gate)
    in_killzone_tier: KillzoneTier | None = None  # active KZ tier or None (dead zone / no input)

    # v1 (INN-170) — SMT Divergence (W2-06) confluence
    smt_divergence_present: bool | None = None  # SMT matching direction in lookback

    # v1 (INN-170) — HTF PDA multi-TF overlap (W1-05) — entry zone inside overlap
    at_htf_pda_overlap: bool | None = None  # ACTIVE overlap covering entry price


class OTESpecificFlags(BaseModel):
    """OTE-specific quality flags (per W2-08 spec §4.1 + INN-171 v1 extensions).

    SOP source: ``knowledge/sops/entry/ote.yaml``. Three-valued logic
    (Decision #21 + project None convention):
        None  → corresponding input layer not provided / atom missing
        True  → quality good
        False → quality poor (still emits — soft confluence only)

    v1 extensions (INN-171 wave-3): four soft-confluence flags fed by
    upstream Inducement (W1-04) / TimeEngine (W2-01) / SmtDivergence
    (W2-06) / HTFPDAOverlap (W1-05) detectors. None of these gate ARMED
    formation — OTEZone (Fib 0.62..0.79) ∩ FVG/OB overlap is still the
    only emit trigger. ConfluenceEngine integration (W3-01) consumes
    these via the deciding-layer score only, not the entry-model trigger
    path.

    Pre-migration legacy carry-over: ``overlap_size_ticks`` /
    ``dealing_range_clear`` / ``entered_at_sweet_spot`` move from
    ``SetupQualityFlags`` to this per-model arm so the universal flags
    shape stops carrying OTE-specific concepts (per W1-01 isolation).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_name: Literal[SetupModel.OTE] = SetupModel.OTE

    # Geometry — OTE zone size in ticks (per ote.yaml step 3 + tick_size).
    # Replaces ``SetupQualityFlags.overlap_size_ticks`` for OTE detectors
    # per W1-01 §17.4 isolation directive.
    overlap_size_ticks: int | None = None  # >=0; None when computation unavailable

    # Dealing-range / sweet-spot quality (legacy OTE flags, W1-01 isolation).
    dealing_range_clear: bool | None = None  # OTEZone presence implies a swing-leg
    entered_at_sweet_spot: bool | None = None  # backfilled True/False at fill time

    # Pre/post-formation event confluence (v0 helpers; per ote.yaml steps 1/2).
    had_recent_sweep: bool | None = None  # opposite-side CLASSIFIED sweep before leg_start
    had_recent_mss: bool | None = None  # same-direction MSS in [leg_end_ts, snapshot_ts]

    # v1 (INN-171) — Inducement (W1-04) confluence
    prior_inducement_swept: bool | None = None  # SWEPT inducement in lookback before OTE leg

    # v1 (INN-171) — Killzone tier (W2-01 TimeEngine quality flag, no hard gate)
    in_killzone_tier: KillzoneTier | None = None  # active KZ tier or None (dead zone / no input)

    # v1 (INN-171) — SMT Divergence (W2-06) confluence
    smt_divergence_present: bool | None = None  # SMT matching direction in lookback

    # v1 (INN-171) — HTF PDA multi-TF overlap (W1-05) — sweet-spot inside overlap
    at_htf_pda_overlap: bool | None = None  # ACTIVE overlap covering entry price


SpecificFlags = Annotated[
    UnicornSpecificFlags | OTESpecificFlags,
    Field(discriminator="model_name"),
]
"""Discriminated-union sub-model for ``Setup.specific_flags``.

v1 carries ``UnicornSpecificFlags`` (INN-170) and ``OTESpecificFlags``
(INN-171). SilverBullet / Judas / NWOG / OpeningRange / Reversal /
Continuation migrate via their own EXEC issues (per W2-08 spec §3.3 +
CCR-0012). Adding a new ``<Model>SpecificFlags`` extends this alias by
appending a new union arm; the discriminator field ``model_name`` is
already locked on every member so cross-model leakage is rejected at the
Pydantic v2 union layer plus the explicit cross-field check on ``Setup``.
"""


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

    # v1 (per W2-08 spec §3.3 + CCR-0012) — model-specific quality sub-model.
    # None for legacy / pre-migration callers; populated by v1 detectors
    # (Unicorn first; OTE / others migrate via their own EXEC).
    specific_flags: SpecificFlags | None = None

    @model_validator(mode="after")
    def _validate_specific_flags_discriminator(self) -> Setup:
        """Layer 3 fail-closed enforcement (per W2-08 spec §3.4).

        Pydantic v2 discriminated union (Layer 2) only checks that the
        attached sub-model has a known ``model_name``; it does NOT verify
        that ``specific_flags.model_name`` matches ``Setup.model_name``.
        We add the cross-field check here so ``Setup(model_name=OTE,
        specific_flags=UnicornSpecificFlags(...))`` cannot be constructed —
        cross-model leakage is rejected at the frozen-ledger boundary.
        """
        if self.specific_flags is None:
            return self
        if self.specific_flags.model_name != self.model_name:
            raise ValueError(
                f"Setup.specific_flags.model_name {self.specific_flags.model_name} "
                f"!= Setup.model_name {self.model_name} — discriminator mismatch"
            )
        return self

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
            "specific_flags": (
                None if self.specific_flags is None else self.specific_flags.model_dump(mode="json")
            ),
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
