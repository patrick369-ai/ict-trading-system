"""FVG / IFVG / OB data structures.

Phase 2: FVG + IFVG (per docs/design/fvg_detector.md v4).
Phase 3: OrderBlock (per docs/design/order_block.md v1, Decision #23).

Authoritative types live here; downstream consumers (Phase 5 Confluence /
Phase 6 Entry / Phase 7 Bias LLM / Phase 10 OrderMgr) read the fields
declared in this module — their schemas are frozen at the phase that
introduced each type.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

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


# ---------------------------------------------------------------------------
# Order Block (Phase 3 — Decision #23 / conflicts #019/#022 lock)
# ---------------------------------------------------------------------------


class OBFormationType(StrEnum):
    """Per docs/design/order_block.md v2 §2 + conflicts.md #019-r1.

    Decision #25 (2026-04-27): Phase 3 OB detector does NOT classify
    reversal vs continuation. The canonical distinction is whether the
    displacement accompanies an LTF structure reversal (MSS vs BOS), which
    needs the MSS detector — Phase 4. Until then, all OBs emit as
    ``UNCLASSIFIED``; Phase 4 backfills retroactively.
    """

    UNCLASSIFIED = "unclassified"  # Phase 3 default — Phase 4 MSS backfills
    REVERSAL = "reversal"  # Phase 4 backfill (displacement reverses LTF trend)
    CONTINUATION = "continuation"  # Phase 4 backfill (displacement extends LTF trend)


class OBState(StrEnum):
    """Per docs/design/order_block.md v2 §3.5.

    Phase 3 simplified state machine (Decision #25 / integration 3):
        ACTIVE → TESTED → VALIDATED  (entry candidate, terminal)
        ACTIVE → BROKEN              (rare; close-through with no retest)
        TESTED → BROKEN              (close-through after retest)

    Removed states:
      - ``MITIGATED`` deleted in v2 (was misclassifying stop hunts; real
        OB-consumed judgment moves to Phase 5/6 using ``state == TESTED + age``)
      - ``formed`` candidate state omitted (Q4 simplification — emit-as-active)
      - ``nullified`` deferred to Phase 9 (RB tap-back per mentorship-2024 Lec 14)
    """

    ACTIVE = "active"
    TESTED = "tested"
    VALIDATED = "validated"  # post-retest follow-through, terminal entry-positive
    BROKEN = "broken"  # body close past OB, terminal entry-negative


_OB_TRANSITIONS: dict[OBState, frozenset[OBState]] = {
    OBState.ACTIVE: frozenset({OBState.TESTED, OBState.BROKEN}),
    OBState.TESTED: frozenset({OBState.VALIDATED, OBState.BROKEN}),
    OBState.VALIDATED: frozenset(),
    OBState.BROKEN: frozenset(),
}


class IllegalOBTransitionError(ValueError):
    """Tried to advance an OrderBlock past a terminal state or skip."""


class OrderBlock(BaseModel):
    """Smart Money entry footprint (3-part: sweep + cluster + displacement).

    Per Decision #23 (Patrick 2026-04-26) + Decision #25 / conflicts.md #019-r1
    (Patrick 2026-04-27 v2 整改):

      Formation (geometric, no subjective threshold):
        (1) opposing-close cluster (1..N consecutive bars)
        (2) displacement: displacement_bar.close crosses cluster_last.open
        (3) [reversal_ob only — backfilled Phase 4] LTF structure reversal (MSS)

      Liquidity sweep is recorded as a quality flag (``swept_liquidity_before``)
      and does NOT determine ``formation_type``. Phase 3 emits all OBs as
      ``UNCLASSIFIED``; Phase 4 MSSDetector backfills REVERSAL / CONTINUATION
      based on displacement direction vs LTF trend (MSS vs BOS).

    Quality flags (Decision #21 generalized to all PDAs):
      - htf_aligned / at_htf_pda / in_killzone: Phase 5/7 backfill (None = unknown)
      - displacement_left_fvg / displacement_size_atr_multiple: detector inline
      - swept_liquidity_before / sweep_ts / sweep_swing_price: detector inline
      - cluster_truncated_at_data_start: cluster walk-back hit data window edge
      - had_stop_hunt_through_ob: bar pierced opposite edge but closed back inside

    Consumer convention (architectural §3.8): None / UNCLASSIFIED == "unknown
    pending phase backfill", NOT False. Always check ``is True`` / ``is False``
    explicitly — never use truthy.
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection

    # Phase 3 default UNCLASSIFIED; Phase 4 MSS backfills (#019-r1).
    formation_type: OBFormationType = OBFormationType.UNCLASSIFIED

    # Cluster geometry (1..N consecutive opposing-close candles).
    cluster_first_ts: datetime
    cluster_last_ts: datetime
    cluster_size: int
    high: Decimal  # max(K.high) over cluster
    low: Decimal  # min(K.low) over cluster
    cluster_last_open: Decimal  # = displacement anchor

    # Sweep evidence — None when no sweep detected. Validator enforces consistency
    # with ``swept_liquidity_before`` (T1 integration 4).
    sweep_ts: datetime | None = None
    sweep_swing_price: Decimal | None = None

    # Displacement linkage (Phase 3 detector composition).
    displacement_id: UUID
    displacement_bar_ts: datetime
    displacement_bar_close: Decimal

    # State machine (v2: MITIGATED removed — see OBState docstring).
    state: OBState = OBState.ACTIVE
    state_history: list[tuple[OBState, datetime]] = Field(default_factory=list)

    # Quality flags (Decision #21, never reject emission).
    # None == "unknown, pending phase backfill" (NOT False). See class docstring.
    htf_aligned: bool | None = None  # Phase 7 Bias backfill
    at_htf_pda: bool | None = None  # Phase 5 Confluence backfill
    in_killzone: bool | None = None  # Phase 5 time-engine backfill
    displacement_left_fvg: bool | None = None  # detector inline (FVG check)
    displacement_size_atr_multiple: Decimal | None = None  # detector inline

    # v2 quality flags (detector inline; default False = "no").
    swept_liquidity_before: bool = False  # paired with sweep_ts/sweep_swing_price (validator)
    cluster_truncated_at_data_start: bool = False  # cluster walk-back hit bars[0]
    had_stop_hunt_through_ob: bool = False  # wick pierced opposite edge, close returned inside

    @model_validator(mode="after")
    def _validate_sweep_consistency(self) -> OrderBlock:
        """T1 integration 4: ``swept_liquidity_before`` must agree with
        ``sweep_ts`` / ``sweep_swing_price`` — both set together, both None
        together. Prevents ambiguous OB schemas downstream (Phase 5 Confluence
        cannot tell "no sweep" from "sweep but data missing")."""
        if self.swept_liquidity_before:
            if self.sweep_ts is None or self.sweep_swing_price is None:
                raise ValueError(
                    "swept_liquidity_before=True requires sweep_ts and sweep_swing_price"
                )
        else:
            if self.sweep_ts is not None or self.sweep_swing_price is not None:
                raise ValueError("swept_liquidity_before=False forbids sweep_ts/sweep_swing_price")
        return self

    @property
    def mt(self) -> Decimal:
        """Mean Threshold = (high + low) / 2 — primary reaction level."""
        return (self.high + self.low) / Decimal(2)

    @property
    def size(self) -> Decimal:
        return self.high - self.low

    @property
    def open_entry_price(self) -> Decimal:
        """Open-entry mode anchor (Phase 6 Entry SOP applies ±N tick offset)."""
        return self.cluster_last_open

    @staticmethod
    def check_transition(old: OBState, new: OBState) -> None:
        if old == new:
            return
        allowed = _OB_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalOBTransitionError(
                f"illegal OB transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(self, new: OBState, ts: datetime) -> OrderBlock:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        return OrderBlock(**data)
