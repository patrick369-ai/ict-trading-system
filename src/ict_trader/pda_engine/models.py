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
from ..market_structure.models import EntityRef, PriceZone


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


# ---------------------------------------------------------------------------
# Breaker Block (Sprint 1.A.3 — derived from OB.BROKEN per LuxAlgo Pine
# `element.breaker := true` semantics. Pine source URL:
# https://www.tradingview.com/v/ib4uqBJx/, © LuxAlgo, CC BY-NC-SA 4.0)
# ---------------------------------------------------------------------------


class BreakerState(StrEnum):
    """Breaker lifecycle (per knowledge/concepts/delivery/breaker_block.yaml §states).

    Adapted to LuxAlgo OB-derived path:
        FORMED       — parent OB just transitioned to BROKEN, breaker emitted
        TESTED       — price has re-entered the breaker zone (acts in inverted role)
        VALIDATED    — price reacted from breaker by ≥ 50% size (terminal, success)
        INVALIDATED  — price closed through breaker (terminal, failed inversion)

    Note vs yaml: ``potential`` omitted (handled by parent OB lifecycle);
    ``inverted`` renamed to ``INVALIDATED`` for clarity (no INVERSION_BREAKER
    spawn — that's tier2 deferred per yaml notes).
    """

    FORMED = "formed"
    TESTED = "tested"
    VALIDATED = "validated"
    INVALIDATED = "invalidated"


_BREAKER_TRANSITIONS: dict[BreakerState, frozenset[BreakerState]] = {
    BreakerState.FORMED: frozenset({BreakerState.TESTED, BreakerState.INVALIDATED}),
    BreakerState.TESTED: frozenset({BreakerState.VALIDATED, BreakerState.INVALIDATED}),
    BreakerState.VALIDATED: frozenset(),
    BreakerState.INVALIDATED: frozenset(),
}


class IllegalBreakerTransitionError(ValueError):
    """Tried to advance a BreakerBlock past a terminal state or skip."""


class BreakerBlock(BaseModel):
    """Order-flow inversion footprint — flips role of a broken OB.

    Per LuxAlgo Pine `element.breaker := true` (line ~810): when an OB body-
    closes through its boundary, the OB is "broken" and now acts in the
    OPPOSITE role on retest. Bullish OB (support) → broken → acts as resistance
    (Bearish Breaker). Bearish OB (resistance) → broken → acts as support
    (Bullish Breaker).

    Direction convention (matches breaker_block.yaml roles):
        - parent_ob.direction == BULLISH (was support) → BreakerBlock.direction
          = BEARISH (now resistance, "-BB")
        - parent_ob.direction == BEARISH (was resistance) → BreakerBlock.direction
          = BULLISH (now support, "+BB")

    Geometry inherits parent OB top / bottom unchanged. The same price zone is
    reused — only the role / direction flips.

    LuxAlgo simplification (Sprint 1.A.3 / Decision #26):
        ICT canonical Breaker requires ``sweep + MSS`` confluence at formation
        (yaml §formation_sequence). LuxAlgo Pine treats Breaker purely as
        "broken OB → inverted role"; our v3 follows the LuxAlgo path. Phase 4
        MSS detector backfills ``mss_confirmed`` quality flag retroactively.

    Quality flags (Decision #21 — never reject formation):
        - mss_confirmed:        Phase 4 MSS detector backfill (None = unknown)
        - htf_aligned:          Phase 7 Bias backfill
        - in_killzone:          Phase 5 time engine backfill
        - at_htf_pda:            Phase 5 Confluence backfill
        - parent_had_stop_hunt: pulled from parent OB.had_stop_hunt_through_ob
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    parent_ob_id: UUID
    symbol: str
    timeframe: Timeframe

    # OPPOSITE of parent_ob.direction (role flip, see class docstring).
    direction: FVGDirection

    # Geometry inherited from parent OB.
    top: Decimal
    bottom: Decimal
    formed_ts: datetime  # bar ts at which parent OB transitioned to BROKEN
    parent_ob_displacement_id: UUID  # link back to original displacement context

    state: BreakerState = BreakerState.FORMED
    state_history: list[tuple[BreakerState, datetime]] = Field(default_factory=list)

    # Quality flags — None = pending phase backfill (Decision #21 / §3.8).
    mss_confirmed: bool | None = None  # Phase 4 MSS detector
    htf_aligned: bool | None = None  # Phase 7 Bias
    at_htf_pda: bool | None = None  # Phase 5 Confluence
    in_killzone: bool | None = None  # Phase 5 time engine
    parent_had_stop_hunt: bool = False  # carried from parent OB.had_stop_hunt_through_ob

    @model_validator(mode="after")
    def _validate_geometry(self) -> BreakerBlock:
        if self.top <= self.bottom:
            raise ValueError(f"BreakerBlock top ({self.top}) must be > bottom ({self.bottom})")
        return self

    @property
    def ce(self) -> Decimal:
        """Mean Threshold = (top + bottom) / 2 — primary reaction level."""
        return (self.top + self.bottom) / Decimal(2)

    @property
    def size(self) -> Decimal:
        return self.top - self.bottom

    @staticmethod
    def check_transition(old: BreakerState, new: BreakerState) -> None:
        if old == new:
            return
        allowed = _BREAKER_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalBreakerTransitionError(
                f"illegal Breaker transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(self, new: BreakerState, ts: datetime) -> BreakerBlock:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        return BreakerBlock(**data)


# ---------------------------------------------------------------------------
# Structure Event (Sprint 1.A.4 — MSS + BOS via LuxAlgo Pine)
# Pine source: https://www.tradingview.com/v/ib4uqBJx/, © LuxAlgo, CC BY-NC-SA 4.0
# ---------------------------------------------------------------------------


class StructureEventType(StrEnum):
    """Structure event class.

    LuxAlgo Pine treats both as `close > swing_high` / `close < swing_low`
    triggers — direction state machine determines the type:
        - prior dir reverses → MSS (Market Structure Shift, reversal)
        - prior dir continues → BOS (Break of Structure, continuation)

    Per ICT canonical (mss.yaml + bos.yaml + Decision #019-r1):
        MSS triggers reversal-context OB classification (formation_type=REVERSAL)
        BOS triggers continuation-context OB classification (formation_type=CONTINUATION)
    """

    MSS = "mss"  # Market Structure Shift (reversal)
    BOS = "bos"  # Break of Structure (continuation)


class StructureEventState(StrEnum):
    """Structure event lifecycle.

    Phase 1 simplified state machine — all events emit as DETECTED. Phase 5+
    SOP/Engine layer can advance to VALIDATED (trend continued, new swing
    formed) or FAILED (immediate reversal, judas swing).
    """

    DETECTED = "detected"
    VALIDATED = "validated"
    FAILED = "failed"


_STRUCTURE_EVENT_TRANSITIONS: dict[StructureEventState, frozenset[StructureEventState]] = {
    StructureEventState.DETECTED: frozenset(
        {StructureEventState.VALIDATED, StructureEventState.FAILED}
    ),
    StructureEventState.VALIDATED: frozenset(),
    StructureEventState.FAILED: frozenset(),
}


class IllegalStructureEventTransitionError(ValueError):
    """Tried to advance a StructureEvent past a terminal state or skip."""


class StructureEvent(BaseModel):
    """MSS / BOS event — swing close-through with directional context.

    Per LuxAlgo Pine `close > swing_high` (bullish) / `close < swing_low`
    (bearish), the event_type is determined by the prior LTF direction state:
        - direction reverses prior dir → event_type = MSS (reversal)
        - direction continues prior dir → event_type = BOS (continuation)

    Used by:
        - OBFormationType backfill (Decision #019-r1):
            MSS context → REVERSAL OB
            BOS context → CONTINUATION OB
        - BreakerBlock.mss_confirmed backfill (conflicts.md #036):
            Breaker formed within N bars after MSS → mss_confirmed=True
        - Phase 5 Confluence Engine (HTF alignment, Premium/Discount context)
        - Phase 6 Entry SOPs (MSS-confirmed entry triggers)

    Quality flags (Decision #21 — never reject formation):
        - displacement_size_atr_multiple: optional ATR-multiple of trigger bar
          (Phase 4 Displacement detector backfill)
        - htf_aligned: Phase 7 Bias engine backfill
        - in_killzone: Phase 5 time engine backfill
        - prior_liquidity_swept: True if a sweep preceded the close-through
          (Phase 4 LiquiditySweepDetector backfill, None until then)
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    event_type: StructureEventType
    direction: FVGDirection  # bullish: broke swing_high upward; bearish: swing_low downward

    # Geometry: the swing that was closed-through and the trigger bar.
    swing_idx: int  # bar index of the broken swing K (within the input series)
    swing_price: Decimal  # high of broken swing high (bullish) or low of swing low (bearish)
    swing_ts: datetime  # timestamp of the broken swing K
    trigger_bar_ts: datetime  # bar that closed through the swing
    trigger_bar_close: Decimal

    # Direction state machine context (Pine `dir` variable).
    prior_dir: int  # -1 / 0 / +1 before this event
    new_dir: int  # +1 if bullish event, -1 if bearish event (always non-zero)

    state: StructureEventState = StructureEventState.DETECTED
    state_history: list[tuple[StructureEventState, datetime]] = Field(default_factory=list)

    # Quality flags — None = pending phase backfill (Decision #21 / §3.8).
    displacement_size_atr_multiple: Decimal | None = None
    htf_aligned: bool | None = None
    in_killzone: bool | None = None
    prior_liquidity_swept: bool | None = None

    @model_validator(mode="after")
    def _validate_direction_consistency(self) -> StructureEvent:
        """new_dir must agree with direction:
        BULLISH → +1 (bullish close > swing_high)
        BEARISH → -1 (bearish close < swing_low)

        For MSS, prior_dir must be opposite or zero (reversal semantics).
        For BOS, prior_dir must equal new_dir (continuation semantics).
        """
        expected_new_dir = 1 if self.direction == FVGDirection.BULLISH else -1
        if self.new_dir != expected_new_dir:
            raise ValueError(
                f"new_dir={self.new_dir} inconsistent with direction={self.direction.value}; "
                f"expected new_dir={expected_new_dir}"
            )
        if self.event_type == StructureEventType.MSS:
            if self.prior_dir == self.new_dir:
                raise ValueError(
                    f"MSS requires reversal: prior_dir={self.prior_dir} must differ from "
                    f"new_dir={self.new_dir}"
                )
        else:  # BOS
            if self.prior_dir != self.new_dir:
                raise ValueError(
                    f"BOS requires continuation: prior_dir={self.prior_dir} must equal "
                    f"new_dir={self.new_dir}"
                )
        return self

    @staticmethod
    def check_transition(old: StructureEventState, new: StructureEventState) -> None:
        if old == new:
            return
        allowed = _STRUCTURE_EVENT_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalStructureEventTransitionError(
                f"illegal StructureEvent transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(self, new: StructureEventState, ts: datetime) -> StructureEvent:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        return StructureEvent(**data)


# ---------------------------------------------------------------------------
# Liquidity Pool (Sprint 1.A.5 — BSL / SSL via swing 1:1, no cluster)
# Pine source ref: https://www.tradingview.com/v/ib4uqBJx/, © LuxAlgo (CC BY-NC-SA 4.0)
# Patrick 2026-04-29 lock: NO cluster aggregation, 1 swing → 1 pool entity;
# state machine ACTIVE → SWEPT only (no TAPPED/BROKEN/MITIGATED);
# no tier field (deferred — yaml tier_classification not load-bearing yet).
# EQH/EQL is a separate atom (knowledge/concepts/external_liq/equal_highs_lows.yaml).
# ---------------------------------------------------------------------------


class LiquidityPoolType(StrEnum):
    """Buy-side vs sell-side liquidity classification.

    BSL = stops above old swing highs (buy-stops on short positions; trigger
          when price rises through). Targeted in bullish DOL or pre-reversal
          sweep before bearish MSS.

    SSL = stops below old swing lows (sell-stops on long positions; trigger
          when price falls through). Targeted in bearish DOL or pre-reversal
          sweep before bullish MSS.
    """

    BSL = "bsl"  # Buy-side liquidity (above swing high)
    SSL = "ssl"  # Sell-side liquidity (below swing low)


class LiquidityPoolState(StrEnum):
    """Pool lifecycle — Patrick 2026-04-29 simplified to two states.

    ACTIVE  — pool identified, price has not crossed the level
    SWEPT   — bar wick / body crossed the level (terminal); for BSL,
              ``bar.high > pool.price``;for SSL, ``bar.low < pool.price``.

    Note vs bsl.yaml §states (TAPPED/BROKEN/MITIGATED): those subdivisions
    deferred — Phase 5+ Confluence Engine can re-emit downstream events (e.g.
    body-close-through invalidation) by reading ``swept_by_bar_close`` quality
    flag on the SWEPT pool. The atom layer stays minimal.
    """

    ACTIVE = "active"
    SWEPT = "swept"


_LIQUIDITY_POOL_TRANSITIONS: dict[LiquidityPoolState, frozenset[LiquidityPoolState]] = {
    LiquidityPoolState.ACTIVE: frozenset({LiquidityPoolState.SWEPT}),
    LiquidityPoolState.SWEPT: frozenset(),
}


class IllegalLiquidityPoolTransitionError(ValueError):
    """Tried to advance a LiquidityPool past terminal SWEPT or skip."""


class LiquidityPool(BaseModel):
    """Buy-side / Sell-side liquidity pool — 1:1 with a swing point (no cluster).

    Per knowledge/concepts/external_liq/bsl.yaml + ssl.yaml definitions:
        Old high → BSL (buy-stops above, bullish-side liquidity)
        Old low  → SSL (sell-stops below, bearish-side liquidity)

    Sprint 1.A.5 design (Patrick 2026-04-29 lock):
        - 1 swing → 1 LiquidityPool entity (no ATR-based cluster aggregation;
          LuxAlgo Pine's cluster approach explicitly rejected — conflicts.md #038)
        - EQH / EQL is a separate atom + future detector that operates on the
          set of LiquidityPool entities, not embedded here
        - State machine: ACTIVE → SWEPT only (other yaml states deferred)
        - tier field omitted (not load-bearing yet; yaml `tier_classification`
          revisited when Phase 5 Confluence needs HTF aggregation)

    Direction convention:
        BSL → direction=BULLISH (at swing high; bullish-side / above market)
        SSL → direction=BEARISH (at swing low; bearish-side / below market)

    Quality flags (Decision #21 — never reject formation):
        - swept_by_bar_close: True if the SWEPT bar's body close also crossed
          the level (richer info for downstream "wick-only sweep" vs "body break"
          discrimination); None until SWEPT, then bool.
        - htf_aligned:  Phase 7 Bias backfill
        - in_killzone:  Phase 5 time engine backfill
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    pool_type: LiquidityPoolType
    direction: FVGDirection  # BULLISH for BSL (swing high) / BEARISH for SSL (swing low)

    # Geometry: 1:1 mapping to a swing point (no cluster).
    swing_idx: int  # bar index of the swing K
    swing_ts: datetime  # timestamp of the swing K
    price: Decimal  # swing high price (BSL) or swing low price (SSL)

    state: LiquidityPoolState = LiquidityPoolState.ACTIVE
    state_history: list[tuple[LiquidityPoolState, datetime]] = Field(default_factory=list)

    # Sweep evidence (None until SWEPT).
    swept_ts: datetime | None = None
    swept_by_bar_close: bool | None = None  # True = body close past level (stronger break)

    # Quality flags — None until backfilled.
    htf_aligned: bool | None = None  # Phase 7 Bias
    in_killzone: bool | None = None  # Phase 5 time engine

    @model_validator(mode="after")
    def _validate_pool_type_direction_consistency(self) -> LiquidityPool:
        """BSL ↔ BULLISH, SSL ↔ BEARISH (role-direction lock)."""
        expected = (
            FVGDirection.BULLISH
            if self.pool_type == LiquidityPoolType.BSL
            else FVGDirection.BEARISH
        )
        if self.direction != expected:
            raise ValueError(
                f"pool_type={self.pool_type.value} requires direction={expected.value}, "
                f"got {self.direction.value}"
            )
        return self

    @model_validator(mode="after")
    def _validate_swept_consistency(self) -> LiquidityPool:
        """SWEPT requires swept_ts set; ACTIVE forbids it."""
        if self.state == LiquidityPoolState.SWEPT:
            if self.swept_ts is None:
                raise ValueError("state=SWEPT requires swept_ts to be set")
        else:
            if self.swept_ts is not None:
                raise ValueError("state=ACTIVE forbids swept_ts")
            if self.swept_by_bar_close is not None:
                raise ValueError("state=ACTIVE forbids swept_by_bar_close")
        return self

    @staticmethod
    def check_transition(old: LiquidityPoolState, new: LiquidityPoolState) -> None:
        if old == new:
            return
        allowed = _LIQUIDITY_POOL_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalLiquidityPoolTransitionError(
                f"illegal LiquidityPool transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(
        self,
        new: LiquidityPoolState,
        ts: datetime,
        *,
        swept_ts: datetime | None = None,
        swept_by_bar_close: bool | None = None,
    ) -> LiquidityPool:
        """Advance state, optionally setting sweep evidence on SWEPT transition."""
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        if new == LiquidityPoolState.SWEPT:
            data["swept_ts"] = swept_ts if swept_ts is not None else ts
            data["swept_by_bar_close"] = swept_by_bar_close
        return LiquidityPool(**data)


# ---------------------------------------------------------------------------
# Balanced Price Range (Sprint 2.1 — bullish FVG ∩ bearish FVG overlap)
# Per knowledge/concepts/gap/bpr.yaml + atom_minimalism rule:
#     1:1 (bullish_fvg, bearish_fvg) pair → 1 BPR (no aggregation across pairs)
#     2-state machine ACTIVE → TESTED (yaml's validated/broken deferred)
#     direction-agnostic (BPR is a reaction zone, not a directional setup)
# ---------------------------------------------------------------------------


class BPRState(StrEnum):
    """BPR lifecycle (per atom_minimalism: minimal subset, quality flags for richer info).

    ACTIVE  — overlap zone identified; no bar has tested the region.
    TESTED  — a bar's price range overlapped [bottom, top] (terminal); the
              ``test_body_inside`` quality flag distinguishes clean reaction
              (body stayed in zone) vs piercing (body crossed through).

    Note vs bpr.yaml §states (active / tested / validated / broken): the
    validated/broken subdivisions deferred — Phase 5+ Confluence Engine reads
    ``test_body_inside`` flag to discriminate continuation vs failure context.
    """

    ACTIVE = "active"
    TESTED = "tested"


_BPR_TRANSITIONS: dict[BPRState, frozenset[BPRState]] = {
    BPRState.ACTIVE: frozenset({BPRState.TESTED}),
    BPRState.TESTED: frozenset(),
}


class IllegalBPRTransitionError(ValueError):
    """Tried to advance a BPR past terminal TESTED or skip."""


class BPR(BaseModel):
    """Balanced Price Range — bullish FVG ∩ bearish FVG geometric overlap.

    Per knowledge/concepts/gap/bpr.yaml definition (region variant):
        BPR_top    = min(bull_fvg.top, bear_fvg.top)
        BPR_bottom = max(bull_fvg.bottom, bear_fvg.bottom)
        Valid when top > bottom (positive overlap)

    Atom minimalism (Patrick lock):
        - 1:1 (bullish FVG, bearish FVG) pair → 1 BPR entity (NO cluster)
        - direction-agnostic (zone, not directional setup)
        - 2-state machine ACTIVE → TESTED only

    BPR_4_CANDLE micro variant deferred (yaml §variants) — current detector
    only emits region-overlap BPR.

    Quality flags:
        - test_body_inside: bool | None
            On TESTED: True if test bar's body close is inside [bottom, top]
            (clean reaction) / False if body crossed through (potential
            break). None until TESTED.
        - htf_aligned: Phase 7 Bias backfill
        - in_killzone: Phase 5 time engine backfill
        - at_htf_pda:  Phase 5 Confluence backfill
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe

    # Parent FVG references.
    parent_bullish_fvg_id: UUID
    parent_bearish_fvg_id: UUID

    # Geometric bounds — always top > bottom.
    top: Decimal
    bottom: Decimal

    # Formation: the later of the two parent FVG right_ts.
    formed_ts: datetime

    state: BPRState = BPRState.ACTIVE
    state_history: list[tuple[BPRState, datetime]] = Field(default_factory=list)

    # Sweep / test evidence (None until TESTED).
    tested_ts: datetime | None = None
    test_body_inside: bool | None = None  # True = body close inside zone (clean reaction)

    # Phase backfill flags.
    htf_aligned: bool | None = None
    in_killzone: bool | None = None
    at_htf_pda: bool | None = None

    @model_validator(mode="after")
    def _validate_geometry(self) -> BPR:
        if self.top <= self.bottom:
            raise ValueError(f"BPR top ({self.top}) must be > bottom ({self.bottom})")
        return self

    @model_validator(mode="after")
    def _validate_tested_consistency(self) -> BPR:
        if self.state == BPRState.TESTED:
            if self.tested_ts is None:
                raise ValueError("state=TESTED requires tested_ts to be set")
        else:
            if self.tested_ts is not None:
                raise ValueError("state=ACTIVE forbids tested_ts")
            if self.test_body_inside is not None:
                raise ValueError("state=ACTIVE forbids test_body_inside")
        return self

    @property
    def ce(self) -> Decimal:
        """Mean Threshold — primary reaction level."""
        return (self.top + self.bottom) / Decimal(2)

    @property
    def size(self) -> Decimal:
        return self.top - self.bottom

    @staticmethod
    def check_transition(old: BPRState, new: BPRState) -> None:
        if old == new:
            return
        allowed = _BPR_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalBPRTransitionError(
                f"illegal BPR transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(
        self,
        new: BPRState,
        ts: datetime,
        *,
        tested_ts: datetime | None = None,
        test_body_inside: bool | None = None,
    ) -> BPR:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        if new == BPRState.TESTED:
            data["tested_ts"] = tested_ts if tested_ts is not None else ts
            data["test_body_inside"] = test_body_inside
        return BPR(**data)


# ---------------------------------------------------------------------------
# Opening Gap (Sprint 2.2 — NWOG / NDOG via session-break gap detection)
# Per knowledge/concepts/gap/{nwog,ndog}.yaml + atom_minimalism rule.
# ---------------------------------------------------------------------------


class OpeningGapType(StrEnum):
    """Session-break opening gap classification.

    NWOG = New Week Opening Gap (Fri ~16:59 ET close → Sun 18:00 ET open;
           gap ≥ 24h between consecutive bars)
    NDOG = New Day Opening Gap (17:00 ET close → 18:00 ET open; gap < 24h
           but exceeds intra-session bar interval, typically ~1h)
    """

    NWOG = "nwog"
    NDOG = "ndog"


class OpeningGapState(StrEnum):
    """Gap lifecycle (atom_minimalism: 2 states only).

    ACTIVE  — gap identified; no later bar has entered [bottom, top]
    FILLED  — a later bar's price range overlapped the gap zone (terminal)

    yaml's partially_filled / expired subdivisions deferred — Phase 5+
    Confluence reads ``filled_by_bar_close`` quality flag for richer info.
    """

    ACTIVE = "active"
    FILLED = "filled"


_OPENING_GAP_TRANSITIONS: dict[OpeningGapState, frozenset[OpeningGapState]] = {
    OpeningGapState.ACTIVE: frozenset({OpeningGapState.FILLED}),
    OpeningGapState.FILLED: frozenset(),
}


class IllegalOpeningGapTransitionError(ValueError):
    """Tried to advance an OpeningGap past terminal FILLED or skip."""


class OpeningGap(BaseModel):
    """Session-break opening gap (NWOG / NDOG).

    Geometry (per nwog.yaml / ndog.yaml §key_levels):
        gap_top    = max(prev_close, next_open)
        gap_bottom = min(prev_close, next_open)
        ce         = (gap_top + gap_bottom) / 2

    Direction:
        BULLISH (gap up):   next_open > prev_close
        BEARISH (gap down): next_open < prev_close
        Equal close/open does not emit (zero gap → not a PDA).

    Atom minimalism (Patrick lock):
        - 1:1 (prev_close, next_open) pair → 1 OpeningGap
        - 2-state machine ACTIVE → FILLED only
        - retention lifecycle (NWOG ~5w, NDOG ~5d) deferred to Phase 5+

    Quality flags:
        - filled_by_bar_close: bool | None
            On FILLED: True if test bar's close inside [bottom, top].
        - htf_aligned / in_killzone / at_htf_pda: Phase 5/7 backfill.
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    gap_type: OpeningGapType
    direction: FVGDirection  # BULLISH = gap up, BEARISH = gap down

    # Geometry: anchors at the two session-boundary bars.
    prev_close_ts: datetime
    prev_close_price: Decimal
    next_open_ts: datetime
    next_open_price: Decimal

    top: Decimal  # = max(prev_close_price, next_open_price)
    bottom: Decimal  # = min(prev_close_price, next_open_price)

    state: OpeningGapState = OpeningGapState.ACTIVE
    state_history: list[tuple[OpeningGapState, datetime]] = Field(default_factory=list)

    # Fill evidence (None until FILLED).
    filled_ts: datetime | None = None
    filled_by_bar_close: bool | None = None

    # Phase backfill flags.
    htf_aligned: bool | None = None
    in_killzone: bool | None = None
    at_htf_pda: bool | None = None

    @model_validator(mode="after")
    def _validate_geometry_and_direction(self) -> OpeningGap:
        if self.top <= self.bottom:
            raise ValueError(f"OpeningGap top ({self.top}) must be > bottom ({self.bottom})")
        # Direction must agree with gap sign.
        gap_up = self.next_open_price > self.prev_close_price
        expected = FVGDirection.BULLISH if gap_up else FVGDirection.BEARISH
        if self.direction != expected:
            raise ValueError(
                f"direction={self.direction.value} inconsistent with prev_close="
                f"{self.prev_close_price} vs next_open={self.next_open_price};"
                f" expected {expected.value}"
            )
        # top/bottom must equal max/min of the two anchor prices.
        expected_top = max(self.prev_close_price, self.next_open_price)
        expected_bottom = min(self.prev_close_price, self.next_open_price)
        if self.top != expected_top or self.bottom != expected_bottom:
            raise ValueError(
                f"top/bottom mismatch: expected ({expected_top}, {expected_bottom}), "
                f"got ({self.top}, {self.bottom})"
            )
        return self

    @model_validator(mode="after")
    def _validate_filled_consistency(self) -> OpeningGap:
        if self.state == OpeningGapState.FILLED:
            if self.filled_ts is None:
                raise ValueError("state=FILLED requires filled_ts to be set")
        else:
            if self.filled_ts is not None:
                raise ValueError("state=ACTIVE forbids filled_ts")
            if self.filled_by_bar_close is not None:
                raise ValueError("state=ACTIVE forbids filled_by_bar_close")
        return self

    @property
    def ce(self) -> Decimal:
        return (self.top + self.bottom) / Decimal(2)

    @property
    def size(self) -> Decimal:
        return self.top - self.bottom

    @staticmethod
    def check_transition(old: OpeningGapState, new: OpeningGapState) -> None:
        if old == new:
            return
        allowed = _OPENING_GAP_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalOpeningGapTransitionError(
                f"illegal OpeningGap transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(
        self,
        new: OpeningGapState,
        ts: datetime,
        *,
        filled_ts: datetime | None = None,
        filled_by_bar_close: bool | None = None,
    ) -> OpeningGap:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        if new == OpeningGapState.FILLED:
            data["filled_ts"] = filled_ts if filled_ts is not None else ts
            data["filled_by_bar_close"] = filled_by_bar_close
        return OpeningGap(**data)


# ---------------------------------------------------------------------------
# OTE Zone (Sprint 2.3 — Optimal Trade Entry Fib retracement zone)
# Per knowledge/concepts/key_level/ote_zone.yaml + atom_minimalism rule.
# Patrick lock (ote_zone.yaml fib_layers): emit_trigger = ICT canonical
# 0.62 / 0.705 / 0.79 (NOT LuxAlgo's 6-tier set).
# ---------------------------------------------------------------------------


class OTEZoneState(StrEnum):
    """OTE lifecycle (atom_minimalism: 2 states only).

    ACTIVE   — zone identified at leg-end swing; no bar has entered [bottom, top]
    ENTERED  — bar's price range overlapped the zone (terminal); the
               ``entered_at_sweet_spot`` quality flag indicates whether the
               entry bar's range also covered the 0.705 sweet spot.

    yaml's setup_pending / retracing / entry_window / validated / invalidated
    deferred — Phase 5+ Confluence Engine reads:
      - ``entered_at_sweet_spot`` (precise entry quality)
      - state machine timing (entered fast vs slow)
      - downstream displacement events (validation context)
    """

    ACTIVE = "active"
    ENTERED = "entered"


_OTE_ZONE_TRANSITIONS: dict[OTEZoneState, frozenset[OTEZoneState]] = {
    OTEZoneState.ACTIVE: frozenset({OTEZoneState.ENTERED}),
    OTEZoneState.ENTERED: frozenset(),
}


class IllegalOTEZoneTransitionError(ValueError):
    """Tried to advance OTEZone past terminal ENTERED or skip."""


class OTEZone(BaseModel):
    """Optimal Trade Entry Fib retracement zone — 62%-79% retracement of a leg.

    Per ote_zone.yaml + Patrick fib_layers lock (2026-04-29):
        emit_trigger: ICT canonical 0.62 / 0.705 / 0.79 (NOT LuxAlgo's 6-tier)
        visualization (Phase 5+ chart layer): 0.5 / 0.618 / 0.786 (LuxAlgo)
        quality_flag (Phase 5+): above 0.5 (Premium/Discount equilibrium)

    Geometry — bullish OTE (after swing low → swing high leg):
        leg_size  = leg_end_price - leg_start_price
        top       = leg_end_price - 0.62 * leg_size  (less retraced, closer to high)
        bottom    = leg_end_price - 0.79 * leg_size  (deeper retracement)
        sweet_spot = leg_end_price - 0.705 * leg_size

    Geometry — bearish OTE (after swing high → swing low leg, mirror):
        leg_size  = leg_start_price - leg_end_price
        top       = leg_end_price + 0.79 * leg_size
        bottom    = leg_end_price + 0.62 * leg_size
        sweet_spot = leg_end_price + 0.705 * leg_size

    Direction:
        BULLISH OTE → after up-leg → setup for LONG entries (price retraces down into zone)
        BEARISH OTE → after down-leg → setup for SHORT entries (price retraces up into zone)

    Atom minimalism (Patrick lock):
        - 1:1 (leg_start_swing, leg_end_swing) pair → 1 OTEZone
        - 2-state machine ACTIVE → ENTERED only
        - Invalidation (price closes past leg_start = swing extreme) handled in
          detector loop (no separate INVALIDATED state — if invalidated before
          ENTERED, state stays ACTIVE forever; consumers read leg_start_price
          to verify zone is still in scope).

    Quality flags:
        entered_at_sweet_spot: bool | None
            On ENTERED: True if entry bar's range covered ``sweet_spot_price``;
            useful for high-precision entries (cpm_01 70.5% authoritative point).
        htf_aligned / in_killzone / at_htf_pda: Phase 5/7 backfill.
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection  # BULLISH = up-leg → long-setup; BEARISH = down-leg → short-setup

    # Source leg (swing pair).
    leg_start_swing_idx: int  # bar index of the leg's anchor swing
    leg_start_ts: datetime
    leg_start_price: Decimal  # swing low (bullish OTE) or swing high (bearish OTE)
    leg_end_swing_idx: int
    leg_end_ts: datetime
    leg_end_price: Decimal  # swing high (bullish OTE) or swing low (bearish OTE)

    # OTE Fib bounds (62%-79% retracement of leg).
    top: Decimal
    bottom: Decimal
    sweet_spot_price: Decimal  # 0.705 retracement (cpm_01 authoritative entry)

    state: OTEZoneState = OTEZoneState.ACTIVE
    state_history: list[tuple[OTEZoneState, datetime]] = Field(default_factory=list)

    # Entry evidence (None until ENTERED).
    entered_ts: datetime | None = None
    entered_at_sweet_spot: bool | None = None

    # Phase backfill flags.
    htf_aligned: bool | None = None
    in_killzone: bool | None = None
    at_htf_pda: bool | None = None

    @model_validator(mode="after")
    def _validate_geometry(self) -> OTEZone:
        if self.top <= self.bottom:
            raise ValueError(f"OTEZone top ({self.top}) must be > bottom ({self.bottom})")
        if not (self.bottom <= self.sweet_spot_price <= self.top):
            raise ValueError(
                f"sweet_spot_price ({self.sweet_spot_price}) must be within "
                f"[{self.bottom}, {self.top}]"
            )
        # Direction-leg consistency:
        # bullish OTE: leg_start (swing low) < leg_end (swing high)
        # bearish OTE: leg_start (swing high) > leg_end (swing low)
        if self.direction == FVGDirection.BULLISH:
            if self.leg_start_price >= self.leg_end_price:
                raise ValueError(
                    f"BULLISH OTE requires leg_start_price ({self.leg_start_price}) "
                    f"< leg_end_price ({self.leg_end_price})"
                )
        else:
            if self.leg_start_price <= self.leg_end_price:
                raise ValueError(
                    f"BEARISH OTE requires leg_start_price ({self.leg_start_price}) "
                    f"> leg_end_price ({self.leg_end_price})"
                )
        return self

    @model_validator(mode="after")
    def _validate_entered_consistency(self) -> OTEZone:
        if self.state == OTEZoneState.ENTERED:
            if self.entered_ts is None:
                raise ValueError("state=ENTERED requires entered_ts to be set")
        else:
            if self.entered_ts is not None:
                raise ValueError("state=ACTIVE forbids entered_ts")
            if self.entered_at_sweet_spot is not None:
                raise ValueError("state=ACTIVE forbids entered_at_sweet_spot")
        return self

    @property
    def ce(self) -> Decimal:
        """Mean Threshold = (top + bottom) / 2 — approx 70.5% retracement zone center."""
        return (self.top + self.bottom) / Decimal(2)

    @property
    def size(self) -> Decimal:
        return self.top - self.bottom

    @staticmethod
    def check_transition(old: OTEZoneState, new: OTEZoneState) -> None:
        if old == new:
            return
        allowed = _OTE_ZONE_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalOTEZoneTransitionError(
                f"illegal OTEZone transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(
        self,
        new: OTEZoneState,
        ts: datetime,
        *,
        entered_ts: datetime | None = None,
        entered_at_sweet_spot: bool | None = None,
    ) -> OTEZone:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        if new == OTEZoneState.ENTERED:
            data["entered_ts"] = entered_ts if entered_ts is not None else ts
            data["entered_at_sweet_spot"] = entered_at_sweet_spot
        return OTEZone(**data)


# ---------------------------------------------------------------------------
# Equal Levels (Sprint 2.4 — EQH / EQL clustering over LiquidityPool entities)
# Per knowledge/concepts/external_liq/equal_highs_lows.yaml + atom_minimalism rule:
#     EQH/EQL is a SEPARATE atom from BSL/SSL — operates OVER the LiquidityPool
#     entity set, not embedded in pool geometry. Patrick BSL/SSL lock (#038)
#     explicitly required this separation.
# ---------------------------------------------------------------------------


class EqualLevelsType(StrEnum):
    """Equal-highs vs equal-lows classification.

    EQH = ≥2 BSL pools (swing highs) clustered within tick_tolerance (above market;
          DOL for shorts; sweep target).
    EQL = ≥2 SSL pools (swing lows) clustered within tick_tolerance (below market;
          DOL for longs; sweep target).
    """

    EQH = "eqh"
    EQL = "eql"


class EqualLevelsState(StrEnum):
    """Atom-minimalism 2-state lifecycle (yaml's forming/active/swept/invalidated → simplified).

    ACTIVE  — cluster identified; no bar has crossed the cluster price band
    SWEPT   — bar wick exceeded the band:
                EQH: bar.high > cluster.price_max
                EQL: bar.low  < cluster.price_min
              (the ``forming`` and ``invalidated`` substates collapsed; this
              detector emits only fully-formed clusters of ≥2 pools)
    """

    ACTIVE = "active"
    SWEPT = "swept"


_EQUAL_LEVELS_TRANSITIONS: dict[EqualLevelsState, frozenset[EqualLevelsState]] = {
    EqualLevelsState.ACTIVE: frozenset({EqualLevelsState.SWEPT}),
    EqualLevelsState.SWEPT: frozenset(),
}


class IllegalEqualLevelsTransitionError(ValueError):
    """Tried to advance EqualLevels past terminal SWEPT or skip."""


class EqualLevels(BaseModel):
    """Equal Highs / Equal Lows cluster — composed over LiquidityPool entities.

    Per equal_highs_lows.yaml + atom_minimalism rule (`feedback_atom_minimalism`):
        - This atom OPERATES OVER the LiquidityPool entity set; it does NOT
          re-detect swings (composition over upstream output)
        - 1 cluster = ≥2 same-direction pools within tick_tolerance + respecting
          min_gap_bars between any pair of swing indices
        - 2-state lifecycle ACTIVE → SWEPT (yaml subdivisions deferred)

    Direction convention:
        EQH → BULLISH (above market; buy-stop cluster)
        EQL → BEARISH (below market; sell-stop cluster)

    Cluster band:
        price_min = min(constituent.price)
        price_max = max(constituent.price)
        price_avg = arithmetic mean (representative DOL anchor)
        Spread (price_max - price_min) bounded by tick_tolerance at detection.

    Quality flags:
        is_smooth: bool | None
            yaml's "smooth vs jagged" distinction (m05a / 2024 Lec 1):
                spread <= smooth_tolerance_ticks → smooth (DOL candidate)
                spread > smooth_tolerance_ticks → jagged (lesser DOL)
            Detector inline (compares spread to smooth_tolerance config).
        swept_by_bar_close: bool | None
            On SWEPT: True if test bar's body close also outside the band.
        htf_aligned / in_killzone: Phase 5/7 backfill.
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    levels_type: EqualLevelsType
    direction: FVGDirection  # BULLISH for EQH, BEARISH for EQL

    # Cluster geometry.
    constituent_pool_ids: list[UUID]  # source LiquidityPool entity IDs (≥2)
    constituent_count: int
    price_min: Decimal
    price_max: Decimal
    price_avg: Decimal

    # Time anchors — earliest and latest constituent swing.
    swing_idx_first: int
    swing_idx_last: int
    formed_ts: datetime  # ts of the latest constituent swing (cluster confirmed)

    state: EqualLevelsState = EqualLevelsState.ACTIVE
    state_history: list[tuple[EqualLevelsState, datetime]] = Field(default_factory=list)

    # Sweep evidence (None until SWEPT).
    swept_ts: datetime | None = None
    swept_by_bar_close: bool | None = None

    # Quality flags.
    is_smooth: bool | None = None  # detector-inline (smooth_tolerance config)
    htf_aligned: bool | None = None
    in_killzone: bool | None = None

    @model_validator(mode="after")
    def _validate_cluster(self) -> EqualLevels:
        if self.constituent_count < 2:
            raise ValueError(f"EqualLevels requires ≥2 constituents, got {self.constituent_count}")
        if len(self.constituent_pool_ids) != self.constituent_count:
            raise ValueError(
                f"constituent_pool_ids length ({len(self.constituent_pool_ids)}) "
                f"!= constituent_count ({self.constituent_count})"
            )
        if self.price_min > self.price_max:
            raise ValueError(
                f"price_min ({self.price_min}) must be <= price_max ({self.price_max})"
            )
        if not (self.price_min <= self.price_avg <= self.price_max):
            raise ValueError(
                f"price_avg ({self.price_avg}) must be within "
                f"[{self.price_min}, {self.price_max}]"
            )
        # Direction-type lock.
        expected = (
            FVGDirection.BULLISH
            if self.levels_type == EqualLevelsType.EQH
            else FVGDirection.BEARISH
        )
        if self.direction != expected:
            raise ValueError(
                f"levels_type={self.levels_type.value} requires direction={expected.value}, "
                f"got {self.direction.value}"
            )
        if self.swing_idx_last < self.swing_idx_first:
            raise ValueError(
                f"swing_idx_last ({self.swing_idx_last}) must be >= "
                f"swing_idx_first ({self.swing_idx_first})"
            )
        return self

    @model_validator(mode="after")
    def _validate_swept_consistency(self) -> EqualLevels:
        if self.state == EqualLevelsState.SWEPT:
            if self.swept_ts is None:
                raise ValueError("state=SWEPT requires swept_ts to be set")
        else:
            if self.swept_ts is not None:
                raise ValueError("state=ACTIVE forbids swept_ts")
            if self.swept_by_bar_close is not None:
                raise ValueError("state=ACTIVE forbids swept_by_bar_close")
        return self

    @property
    def spread(self) -> Decimal:
        return self.price_max - self.price_min

    @staticmethod
    def check_transition(old: EqualLevelsState, new: EqualLevelsState) -> None:
        if old == new:
            return
        allowed = _EQUAL_LEVELS_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalEqualLevelsTransitionError(
                f"illegal EqualLevels transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(
        self,
        new: EqualLevelsState,
        ts: datetime,
        *,
        swept_ts: datetime | None = None,
        swept_by_bar_close: bool | None = None,
    ) -> EqualLevels:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        if new == EqualLevelsState.SWEPT:
            data["swept_ts"] = swept_ts if swept_ts is not None else ts
            data["swept_by_bar_close"] = swept_by_bar_close
        return EqualLevels(**data)


# ---------------------------------------------------------------------------
# Liquidity Sweep Event (Sprint 3.1 — derived from LiquidityPool.SWEPT)
# Per knowledge/concepts/event/liquidity_sweep.yaml + atom_minimalism rule:
#     1 LiquidityPool.SWEPT transition → 1 LiquiditySweep event entity
#     2-state lifecycle ACTIVE → CLASSIFIED (after reversal window resolved)
#     Stop Hunt vs Continuation distinction via had_reversal quality flag
#     (yaml variants STOP_HUNT / STOP_RAID / GENERIC stay quality flags, not separate atoms)
# ---------------------------------------------------------------------------


class LiquiditySweepState(StrEnum):
    """Sweep lifecycle (atom_minimalism: 2 states only).

    ACTIVE      — sweep just emitted (parent pool transitioned to SWEPT);
                  reversal window not yet evaluated.
    CLASSIFIED  — reversal window expired or reversal detected (terminal);
                  quality flags ``had_reversal`` and ``magnitude`` populated.

    yaml's GENERIC / STOP_HUNT / STOP_RAID variants → ``had_reversal: bool``
    quality flag instead of separate states (atom_minimalism § 2).
    """

    ACTIVE = "active"
    CLASSIFIED = "classified"


_LIQUIDITY_SWEEP_TRANSITIONS: dict[LiquiditySweepState, frozenset[LiquiditySweepState]] = {
    LiquiditySweepState.ACTIVE: frozenset({LiquiditySweepState.CLASSIFIED}),
    LiquiditySweepState.CLASSIFIED: frozenset(),
}


class IllegalLiquiditySweepTransitionError(ValueError):
    """Tried to advance LiquiditySweep past terminal CLASSIFIED or skip."""


class LiquiditySweep(BaseModel):
    """Liquidity sweep event — derived from LiquidityPool.SWEPT transition.

    Per liquidity_sweep.yaml definition:
        Event: price wick / body crossed a liquidity pool level (BSL/SSL).
        Smart Money interpretation: stops triggered → liquidity injected.

    Atom minimalism (Patrick lock):
        - 1 source LiquidityPool.SWEPT → 1 LiquiditySweep entity
        - 2-state machine ACTIVE → CLASSIFIED only
        - GENERIC / STOP_HUNT / STOP_RAID variants → ``had_reversal`` quality flag
          (yaml variants are semantic shading, not distinct geometry)

    Direction convention (mirrors parent pool):
        BSL swept → BULLISH event (price moved up through stops)
        SSL swept → BEARISH event (price moved down through stops)

    Quality flags:
        had_reversal: bool | None
            True if price reversed direction within ``reversal_window_bars``
            after sweep. Phase 5+ uses this to identify Stop Hunt setups
            (sweep + reversal = high-probability Turtle Soup / OSOK entry).
        reversal_close_through_level: bool | None
            True if reversal close also crossed back through pool.price
            (stronger reversal signal than wick-only).
        magnitude_atr: Decimal | None
            How far past the level (max excursion / ATR). None until ATR
            available (Phase 4 ATR computation backfill).
        htf_aligned / in_killzone: Phase 5/7 backfill.
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    parent_pool_id: UUID
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection  # BULLISH for BSL sweep, BEARISH for SSL sweep

    # Geometry inherited from parent pool.
    pool_price: Decimal  # the level that was swept
    swept_ts: datetime  # ts of the bar that swept (= parent pool.swept_ts)
    swept_bar_high: Decimal  # max excursion if BSL (= bar.high of swept bar)
    swept_bar_low: Decimal  # min excursion if SSL (= bar.low of swept bar)
    swept_by_bar_close: bool  # carried from parent pool

    state: LiquiditySweepState = LiquiditySweepState.ACTIVE
    state_history: list[tuple[LiquiditySweepState, datetime]] = Field(default_factory=list)

    # Reversal evidence (None until CLASSIFIED).
    classified_ts: datetime | None = None
    had_reversal: bool | None = None
    reversal_close_through_level: bool | None = None
    reversal_bar_ts: datetime | None = None  # bar that confirmed reversal (if any)

    # Phase backfill flags.
    magnitude_atr: Decimal | None = None  # Phase 4 ATR backfill
    htf_aligned: bool | None = None  # Phase 7
    in_killzone: bool | None = None  # Phase 5

    @model_validator(mode="after")
    def _validate_classified_consistency(self) -> LiquiditySweep:
        if self.state == LiquiditySweepState.CLASSIFIED:
            if self.classified_ts is None:
                raise ValueError("state=CLASSIFIED requires classified_ts to be set")
            if self.had_reversal is None:
                raise ValueError("state=CLASSIFIED requires had_reversal (True/False, not None)")
        else:
            if self.classified_ts is not None:
                raise ValueError("state=ACTIVE forbids classified_ts")
            if self.had_reversal is not None:
                raise ValueError("state=ACTIVE forbids had_reversal")
        return self

    @property
    def magnitude(self) -> Decimal:
        """Absolute price excursion past the level."""
        if self.direction == FVGDirection.BULLISH:
            return self.swept_bar_high - self.pool_price
        return self.pool_price - self.swept_bar_low

    @staticmethod
    def check_transition(old: LiquiditySweepState, new: LiquiditySweepState) -> None:
        if old == new:
            return
        allowed = _LIQUIDITY_SWEEP_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalLiquiditySweepTransitionError(
                f"illegal LiquiditySweep transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(
        self,
        new: LiquiditySweepState,
        ts: datetime,
        *,
        classified_ts: datetime | None = None,
        had_reversal: bool | None = None,
        reversal_close_through_level: bool | None = None,
        reversal_bar_ts: datetime | None = None,
    ) -> LiquiditySweep:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        if new == LiquiditySweepState.CLASSIFIED:
            data["classified_ts"] = classified_ts if classified_ts is not None else ts
            data["had_reversal"] = had_reversal
            data["reversal_close_through_level"] = reversal_close_through_level
            data["reversal_bar_ts"] = reversal_bar_ts
        return LiquiditySweep(**data)


# ---------------------------------------------------------------------------
# CISD (Change in State of Delivery) — Sprint 3.2
# Per knowledge/concepts/event/cisd.yaml + atom_minimalism rule:
#     CISD is a delivery-shift event derived from IFVG entities (parent FVG
#     was body-closed-through, marking the moment delivery direction switched).
#     1 IFVG → 1 CISD event;atom_minimalism §1 (no aggregation).
#     yaml's stop_raid/htf_level_tap/reversal_displacement preconditions stay
#     as quality flags (Phase 5+ Confluence backfill — atom layer doesn't gate).
# ---------------------------------------------------------------------------


class CISDState(StrEnum):
    """CISD lifecycle (atom_minimalism: 2 states only).

    ACTIVE      — CISD just emitted (parent IFVG just formed)
    CONFIRMED   — quality validation completed (Phase 5+); had_stop_raid_before
                  + at_htf_pda + had_reversal_displacement quality flags
                  populated (True/False, not None) by upstream events

    yaml's full lifecycle (multi-step confirmation sequence) is enforced at
    Phase 5+ Confluence Engine via the quality flag chain, NOT at atom layer.
    """

    ACTIVE = "active"
    CONFIRMED = "confirmed"


_CISD_TRANSITIONS: dict[CISDState, frozenset[CISDState]] = {
    CISDState.ACTIVE: frozenset({CISDState.CONFIRMED}),
    CISDState.CONFIRMED: frozenset(),
}


class IllegalCISDTransitionError(ValueError):
    """Tried to advance CISD past terminal CONFIRMED or skip."""


class CISD(BaseModel):
    """Change in State of Delivery — derived from IFVG entity.

    Per cisd.yaml definition:
        Dynamic event marking the moment the delivery algorithm switched
        direction (twin of OB's static structure perspective). Geometric
        core: body close-through the OPEN of the last reverse-delivery
        candle. In our v0 derivation, IFVG capture this exactly — the
        IFVG's parent FVG was body-closed-through = delivery shift.

    Atom minimalism (Patrick lock):
        - 1 IFVG → 1 CISD event entity (1:1 derivation, no aggregation)
        - 2-state machine ACTIVE → CONFIRMED only
        - yaml's confirmation_sequence (stop_raid → htf_level_tap →
          reversal_displacement) → quality flags backfilled in Phase 5+
        - yaml's BULLISH_CISD / BEARISH_CISD variants → ``direction`` field

    Quality flags (Decision #21 — never reject formation):
        had_stop_raid_before: bool | None
            True if a LiquiditySweep with had_reversal=True preceded this CISD.
            Phase 5+ Confluence sets this from the event timeline.
        at_htf_pda: bool | None
            True if the trigger bar overlapped a HTF FVG/OB/Breaker.
            Phase 5+ Confluence backfill.
        had_reversal_displacement: bool | None
            True if a Displacement event followed within window.
            Phase 4 Displacement detector backfill.
        htf_aligned / in_killzone: Phase 5/7 backfill.
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    parent_ifvg_id: UUID
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection  # mirrors parent IFVG direction

    # Geometric anchor — the bar that body-closed-through (= IFVG.formed_ts).
    trigger_bar_ts: datetime
    sensitive_price: Decimal  # open of the candle that got closed-through
    # (yaml: "该蜡烛的 opening price 成为敏感价位"; in our IFVG derivation,
    # this is parent FVG's mid-candle open or top/bottom edge)

    state: CISDState = CISDState.ACTIVE
    state_history: list[tuple[CISDState, datetime]] = Field(default_factory=list)

    confirmed_ts: datetime | None = None  # set when state advances to CONFIRMED

    # Quality flags (Phase 5+ backfill).
    had_stop_raid_before: bool | None = None
    at_htf_pda: bool | None = None
    had_reversal_displacement: bool | None = None
    htf_aligned: bool | None = None
    in_killzone: bool | None = None

    @model_validator(mode="after")
    def _validate_confirmed_consistency(self) -> CISD:
        if self.state == CISDState.CONFIRMED:
            if self.confirmed_ts is None:
                raise ValueError("state=CONFIRMED requires confirmed_ts to be set")
        else:
            if self.confirmed_ts is not None:
                raise ValueError("state=ACTIVE forbids confirmed_ts")
        return self

    @staticmethod
    def check_transition(old: CISDState, new: CISDState) -> None:
        if old == new:
            return
        allowed = _CISD_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalCISDTransitionError(
                f"illegal CISD transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(
        self,
        new: CISDState,
        ts: datetime,
        *,
        confirmed_ts: datetime | None = None,
    ) -> CISD:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        if new == CISDState.CONFIRMED:
            data["confirmed_ts"] = confirmed_ts if confirmed_ts is not None else ts
        return CISD(**data)


# ---------------------------------------------------------------------------
# Inducement (M2 / INN-156 — ICT canonical event atom)
# Per knowledge/concepts/event/inducement.yaml v2.0 + atom_minimalism rule:
#     Inducement = the counter-direction minor swing that smart money engineers
#     to trap retail before reversing into the true HTF liquidity. The minor
#     swing point itself is the Inducement entity.
#     1 minor swing → 1 Inducement entity (no aggregation).
#     2-state lifecycle PENDING → SWEPT (induced LL/HH被 stop-hunt 那一刻).
#     direction = parent main-move direction (BULLISH parent → induced LL,
#     BEARISH parent → induced HH); minor swing geometry is OPPOSITE.
# ---------------------------------------------------------------------------


class InducementState(StrEnum):
    """Inducement lifecycle (atom_minimalism: 2 states only).

    PENDING — minor swing identified relative to a parent ``StructureEvent``;
              key-level break confirmed; awaiting stop-hunt.
    SWEPT   — minor swing wicked through (induced LL: ``bar.low < minor``;
              induced HH: ``bar.high > minor``), terminal.
    """

    PENDING = "pending"
    SWEPT = "swept"


_INDUCEMENT_TRANSITIONS: dict[InducementState, frozenset[InducementState]] = {
    InducementState.PENDING: frozenset({InducementState.SWEPT}),
    InducementState.SWEPT: frozenset(),
}


class IllegalInducementTransitionError(ValueError):
    """Tried to advance an Inducement past terminal SWEPT or skip."""


class Inducement(BaseModel):
    """ICT canonical Inducement — counter-direction minor swing trap.

    Per inducement.yaml definition:
        Smart money 在去扫掠 true HTF liquidity 之前,故意制造的反方向 minor
        swing 诱饵;这个被故意制造的 minor swing point 本身即 Inducement。

    Direction convention:
        ``direction`` = parent main-move direction (parent ``StructureEvent``
        direction). The minor swing geometry is OPPOSITE:
            BULLISH parent → induced LL (swing low BELOW the HL key level)
            BEARISH parent → induced HH (swing high ABOVE the LH key level)

    Geometry (hard rule — Decision #21 identification layer):
        ``minor_swing_price`` strictly breaks ``key_level_price``:
            BULLISH: minor_swing_price < key_level_price (induced LL < HL)
            BEARISH: minor_swing_price > key_level_price (induced HH > LH)

    State machine (atom_minimalism: 2 states only):
        PENDING — minor swing emitted (parent structure + key-level break confirmed)
        SWEPT   — induced LL/HH被 stop-hunt 那一刻;``swept_by_bar_close``
                  flag 区分 wick-only vs body break;``swept_within_n_bars``
                  记录 minor swing → sweep 的 bar 间距。

    Quality flags (Decision #21 — never reject formation):
        is_below_key_level: bool | None
            Detector inline. 当前 hard rule 下始终 True,字段保留以便 Phase 5+
            放宽 emit 条件时记录边界破口情况。
        swept_by_bar_close: bool | None
            On SWEPT: True if触发 bar 的 close 也越过了 minor_swing_price.
        swept_within_n_bars: int | None
            On SWEPT: bar count between minor swing and sweep bar.
        magnitude_atr: Decimal | None
            Phase 4 ATR 计算 backfill (break depth past key level).
        htf_aligned / in_killzone: Phase 5/7 backfill.
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    parent_structure_event_id: UUID
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection  # parent main-move direction (NOT minor swing direction)

    # Minor swing geometry (the induced LL or HH itself).
    minor_swing_idx: int  # bar index of the induced minor swing K
    minor_swing_ts: datetime
    minor_swing_price: Decimal  # induced LL price (BULLISH) or HH price (BEARISH)

    # Reference key level the minor swing broke.
    # BULLISH parent: HL (most recent swing low BEFORE parent.trigger_bar_ts)
    # BEARISH parent: LH (most recent swing high BEFORE parent.trigger_bar_ts)
    key_level_swing_idx: int
    key_level_swing_ts: datetime
    key_level_price: Decimal

    state: InducementState = InducementState.PENDING
    state_history: list[tuple[InducementState, datetime]] = Field(default_factory=list)

    # Sweep evidence (None until SWEPT).
    swept_ts: datetime | None = None
    swept_by_bar_close: bool | None = None
    swept_within_n_bars: int | None = None

    # Quality flags (Decision #21).
    is_below_key_level: bool | None = None  # detector-inline geometric verification
    magnitude_atr: Decimal | None = None  # Phase 4 ATR backfill
    htf_aligned: bool | None = None  # Phase 7 Bias backfill
    in_killzone: bool | None = None  # Phase 5 time engine backfill

    @model_validator(mode="after")
    def _validate_direction_geometry(self) -> Inducement:
        """Hard rule: minor swing must strictly break key level on the
        OPPOSITE side of the parent direction (induced LL < HL for bullish;
        induced HH > LH for bearish)."""
        if self.direction == FVGDirection.BULLISH:
            if self.minor_swing_price >= self.key_level_price:
                raise ValueError(
                    f"BULLISH inducement requires minor_swing_price "
                    f"({self.minor_swing_price}) < key_level_price "
                    f"({self.key_level_price})"
                )
        else:  # BEARISH
            if self.minor_swing_price <= self.key_level_price:
                raise ValueError(
                    f"BEARISH inducement requires minor_swing_price "
                    f"({self.minor_swing_price}) > key_level_price "
                    f"({self.key_level_price})"
                )
        if self.minor_swing_idx <= self.key_level_swing_idx:
            raise ValueError(
                f"minor_swing_idx ({self.minor_swing_idx}) must be > "
                f"key_level_swing_idx ({self.key_level_swing_idx}); "
                f"the induced swing forms AFTER the key level"
            )
        return self

    @model_validator(mode="after")
    def _validate_swept_consistency(self) -> Inducement:
        """SWEPT requires swept_ts + swept_by_bar_close + swept_within_n_bars
        all set; PENDING forbids them."""
        if self.state == InducementState.SWEPT:
            if self.swept_ts is None:
                raise ValueError("state=SWEPT requires swept_ts to be set")
            if self.swept_by_bar_close is None:
                raise ValueError("state=SWEPT requires swept_by_bar_close (True/False, not None)")
            if self.swept_within_n_bars is None:
                raise ValueError("state=SWEPT requires swept_within_n_bars (int, not None)")
            if self.swept_within_n_bars <= 0:
                raise ValueError(f"swept_within_n_bars ({self.swept_within_n_bars}) must be > 0")
        else:
            if self.swept_ts is not None:
                raise ValueError("state=PENDING forbids swept_ts")
            if self.swept_by_bar_close is not None:
                raise ValueError("state=PENDING forbids swept_by_bar_close")
            if self.swept_within_n_bars is not None:
                raise ValueError("state=PENDING forbids swept_within_n_bars")
        return self

    @property
    def break_distance(self) -> Decimal:
        """Absolute distance between minor_swing_price and key_level_price."""
        if self.direction == FVGDirection.BULLISH:
            return self.key_level_price - self.minor_swing_price
        return self.minor_swing_price - self.key_level_price

    @staticmethod
    def check_transition(old: InducementState, new: InducementState) -> None:
        if old == new:
            return
        allowed = _INDUCEMENT_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalInducementTransitionError(
                f"illegal Inducement transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(
        self,
        new: InducementState,
        ts: datetime,
        *,
        swept_ts: datetime | None = None,
        swept_by_bar_close: bool | None = None,
        swept_within_n_bars: int | None = None,
    ) -> Inducement:
        """Advance state, optionally setting sweep evidence on SWEPT transition."""
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        if new == InducementState.SWEPT:
            data["swept_ts"] = swept_ts if swept_ts is not None else ts
            data["swept_by_bar_close"] = swept_by_bar_close
            data["swept_within_n_bars"] = swept_within_n_bars
        return Inducement(**data)


# ---------------------------------------------------------------------------
# HTF PDA Multi-Timeframe Overlap (M2 INN-157 — Confluence v0.2 LocationScore input)
# Per Decision #21 (geometry=identification, strength=quality flag),
# Decision #27 Taxonomy v2.1 (派生 atom — htf_key_levels-class reference),
# atom_minimalism (1 maximal cluster → 1 entity, no aggregation).
# ---------------------------------------------------------------------------


class HTFPDAOverlapState(StrEnum):
    """HTF PDA multi-TF overlap lifecycle (atom_minimalism: 2 states only).

    ACTIVE    — overlap formed; every member atom is still in its own active
                set (FVG ACTIVE/TESTED, IFVG FORMED/ACTIVE/TESTED, OB ACTIVE/
                TESTED, Breaker FORMED/TESTED).
    CONSUMED  — at least one member atom has transitioned out of its active
                set (mitigated / broken / inverted / validated terminal),
                degrading the overlap (terminal).
    """

    ACTIVE = "active"
    CONSUMED = "consumed"


_HTF_PDA_OVERLAP_TRANSITIONS: dict[HTFPDAOverlapState, frozenset[HTFPDAOverlapState]] = {
    HTFPDAOverlapState.ACTIVE: frozenset({HTFPDAOverlapState.CONSUMED}),
    HTFPDAOverlapState.CONSUMED: frozenset(),
}


class IllegalHTFPDAOverlapTransitionError(ValueError):
    """Tried to advance HTFPDAOverlap past terminal CONSUMED or skip."""


class HTFPDAOverlap(BaseModel):
    """HTF PDA multi-timeframe overlap — derived atom over PDA pool.

    Composes over already-emitted PDA atoms (FVG / IFVG / OrderBlock /
    BreakerBlock) across the M5 / M15 / H1 / H4 timeframe stack. Identifies
    price regions where ≥2 distinct timeframes simultaneously hold an active
    PDA — the canonical "HTF PDA stacking" condition that Confluence v0.2
    LocationScore (max weight 0.30) consumes.

    Atom minimalism (Patrick lock):
        - Derived: this detector NEVER re-detects geometry — it consumes
          upstream atom outputs and runs pure interval-intersection arithmetic
        - 1 maximal common-intersection cluster → 1 HTFPDAOverlap entity
          (subset clusters are subsumed; atom_minimalism §1)
        - 2-state machine ACTIVE → CONSUMED only
        - direction-agnostic (overlap is a price region, not a directional
          setup); member atoms may carry their own directions independently

    Formation:
        Overlap zone is the COMMON intersection of all member atoms:
            top    = min(member.top)
            bottom = max(member.bottom)
        Valid only when top > bottom (positive intersection) AND the cluster
        spans ≥2 distinct timeframes from {M5, M15, H1, H4}. Same-timeframe
        atom pairs do NOT contribute to the timeframe count (≥2 distinct TFs
        is the only emit gate per issue spec).

    Quality flags (Decision #21 — never reject formation):
        overlap_strength: Decimal
            Number of distinct timeframes participating (2 / 3 / 4). Drives
            Confluence v0.2 LocationScore weight (M15+H1=2x; M15+H1+H4=3x).
            Stored as Decimal so downstream Engine multipliers stay exact.
        member_count: int
            Total participating atoms (≥2). Reported separately because two
            timeframes can stack multiple atoms each (e.g. M15 has FVG+OB
            both intersecting the H1 OB).

    State machine:
        ACTIVE    — every member still active (verified by upstream pool)
        CONSUMED  — ≥1 member exited active set; ``consumed_member_id`` records
                    which member triggered the degradation (deterministic).
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str

    timeframes_overlapping: list[Timeframe]
    price_zone: PriceZone

    member_atom_refs: list[EntityRef]
    member_count: int

    formed_ts: datetime  # max(member.formation_ts) — the moment overlap completed.
    overlap_strength: Decimal  # = Decimal(len(timeframes_overlapping))

    state: HTFPDAOverlapState = HTFPDAOverlapState.ACTIVE
    state_history: list[tuple[HTFPDAOverlapState, datetime]] = Field(default_factory=list)

    consumed_ts: datetime | None = None
    consumed_member_id: UUID | None = None

    @model_validator(mode="after")
    def _validate_membership(self) -> HTFPDAOverlap:
        if len(self.timeframes_overlapping) < 2:
            raise ValueError(
                f"HTFPDAOverlap requires ≥2 distinct timeframes, "
                f"got {len(self.timeframes_overlapping)}"
            )
        if len(set(self.timeframes_overlapping)) != len(self.timeframes_overlapping):
            raise ValueError(
                f"timeframes_overlapping must be deduplicated, got {self.timeframes_overlapping}"
            )
        if self.member_count < 2:
            raise ValueError(f"HTFPDAOverlap requires ≥2 members, got {self.member_count}")
        if len(self.member_atom_refs) != self.member_count:
            raise ValueError(
                f"member_atom_refs length ({len(self.member_atom_refs)}) "
                f"!= member_count ({self.member_count})"
            )
        # Strength is the deterministic # of distinct TFs (issue spec lock).
        expected_strength = Decimal(len(self.timeframes_overlapping))
        if self.overlap_strength != expected_strength:
            raise ValueError(
                f"overlap_strength ({self.overlap_strength}) must equal "
                f"# distinct timeframes ({expected_strength})"
            )
        return self

    @model_validator(mode="after")
    def _validate_consumed_consistency(self) -> HTFPDAOverlap:
        if self.state == HTFPDAOverlapState.CONSUMED:
            if self.consumed_ts is None:
                raise ValueError("state=CONSUMED requires consumed_ts to be set")
            if self.consumed_member_id is None:
                raise ValueError("state=CONSUMED requires consumed_member_id to be set")
        else:
            if self.consumed_ts is not None:
                raise ValueError("state=ACTIVE forbids consumed_ts")
            if self.consumed_member_id is not None:
                raise ValueError("state=ACTIVE forbids consumed_member_id")
        return self

    @property
    def top(self) -> Decimal:
        return self.price_zone.top

    @property
    def bottom(self) -> Decimal:
        return self.price_zone.bottom

    @property
    def size(self) -> Decimal:
        return self.price_zone.top - self.price_zone.bottom

    @staticmethod
    def check_transition(old: HTFPDAOverlapState, new: HTFPDAOverlapState) -> None:
        if old == new:
            return
        allowed = _HTF_PDA_OVERLAP_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalHTFPDAOverlapTransitionError(
                f"illegal HTFPDAOverlap transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(
        self,
        new: HTFPDAOverlapState,
        ts: datetime,
        *,
        consumed_member_id: UUID | None = None,
    ) -> HTFPDAOverlap:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        if new == HTFPDAOverlapState.CONSUMED:
            if consumed_member_id is None:
                raise ValueError("CONSUMED transition requires consumed_member_id")
            data["consumed_ts"] = ts
            data["consumed_member_id"] = consumed_member_id
        return HTFPDAOverlap(**data)


# ---------------------------------------------------------------------------
# SMT Divergence (M2 INN-164 — intermarket atom + detector)
# Per knowledge/concepts/event/smt_divergence.yaml v2.0 (Index track scope).
# atom_minimalism v2: 1 divergent swing pair → 1 SMTDivergence; 2-state
# machine PENDING → CONFIRMED only; direction = expected reversal direction.
# Decision #21: identification = swing-pair geometry; quality flags
# (correlation_coefficient / htf_aligned / in_killzone) backfill phases.
# ---------------------------------------------------------------------------


class SMTDivergenceState(StrEnum):
    """SMT Divergence lifecycle (atom_minimalism: 2 states only).

    PENDING   — divergent swing pair identified (primary 创新极值,secondary
                未同步确认);primary 后续行情尚未越过 confirmation level。
    CONFIRMED — primary 后续 bar.close 越过 ``primary_opposing_swing.price``
                (BEARISH: close < opposing_low;BULLISH: close > opposing_high)
                — primary market 已兑现 divergent 方向(MSS-like 几何),终态。
    """

    PENDING = "pending"
    CONFIRMED = "confirmed"


_SMT_DIVERGENCE_TRANSITIONS: dict[SMTDivergenceState, frozenset[SMTDivergenceState]] = {
    SMTDivergenceState.PENDING: frozenset({SMTDivergenceState.CONFIRMED}),
    SMTDivergenceState.CONFIRMED: frozenset(),
}


class IllegalSMTDivergenceTransitionError(ValueError):
    """Tried to advance an SMTDivergence past terminal CONFIRMED or skip."""


class SMTDivergence(BaseModel):
    """ICT canonical SMT Divergence — intermarket swing-pair asymmetry.

    Per smt_divergence.yaml v2.0 (Index track focus, NQ vs ES typical pair):
        - **Bearish SMT**: primary 创 HH(primary_b > primary_a)而 secondary
          未创 HH(secondary_b ≤ secondary_a) → 预期 primary 后续下行反转。
        - **Bullish SMT**: primary 创 LL(primary_b < primary_a)而 secondary
          未创 LL(secondary_b ≥ secondary_a) → 预期 primary 后续上行反转。

    Direction convention:
        ``direction`` = primary 后续 expected 反转方向。
        BEARISH = primary HH unconfirmed by secondary(预期下行)。
        BULLISH = primary LL unconfirmed by secondary(预期上行)。

    Geometry (hard rule — Decision #21 identification layer):
        BEARISH: primary_swing_b_price > primary_swing_a_price (primary 严格创 HH)
                 secondary_swing_b_price ≤ secondary_swing_a_price (secondary 未确认)
                 primary_opposing_swing 是 primary 序列内 idx ∈ (a, b) 的 swing low
        BULLISH: primary_swing_b_price < primary_swing_a_price (primary 严格创 LL)
                 secondary_swing_b_price ≥ secondary_swing_a_price (secondary 未确认)
                 primary_opposing_swing 是 primary 序列内 idx ∈ (a, b) 的 swing high

    State machine (atom_minimalism: 2 states only):
        PENDING   — divergent pair emit;awaiting primary close-through
                    confirmation
        CONFIRMED — primary 后续 close 越过 opposing level;
                    ``confirmed_within_n_bars`` 记录 primary_b → confirmation
                    的 bar 间距,``confirmed_by_bar_close`` 当前实现下恒 True

    Quality flags (Decision #21 — never reject formation):
        pairing_offset_bars: int | None
            |primary_b.idx - secondary_b.idx| — 配对偏离;detector inline 填充。
        confirmed_by_bar_close: bool | None
            CONFIRMED 后填充;当前实现下恒为 True(state machine 仅认 close 穿越)。
        confirmed_within_n_bars: int | None
            CONFIRMED 后填充;primary_b 至 confirmation bar 的 bar 间距(>0)。
        correlation_coefficient: Decimal | None
            primary / secondary 历史窗口相关系数,Phase 7 backfill。
        htf_aligned / in_killzone: Phase 5/7 backfill。
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    primary_symbol: str
    secondary_symbol: str
    timeframe: Timeframe
    direction: FVGDirection  # expected reversal direction (see class docstring)

    # Primary market — the side that made the new extreme.
    primary_swing_a_idx: int  # earlier same-direction swing on primary
    primary_swing_a_ts: datetime
    primary_swing_a_price: Decimal
    primary_swing_b_idx: int  # later same-direction swing — divergent extreme
    primary_swing_b_ts: datetime
    primary_swing_b_price: Decimal

    # Secondary market — the side that FAILED to confirm.
    secondary_swing_a_idx: int
    secondary_swing_a_ts: datetime
    secondary_swing_a_price: Decimal
    secondary_swing_b_idx: int
    secondary_swing_b_ts: datetime
    secondary_swing_b_price: Decimal

    # Primary opposing swing (between a and b) — confirmation anchor.
    # BEARISH parent → swing low; BULLISH parent → swing high.
    primary_opposing_swing_idx: int
    primary_opposing_swing_ts: datetime
    primary_opposing_swing_price: Decimal

    state: SMTDivergenceState = SMTDivergenceState.PENDING
    state_history: list[tuple[SMTDivergenceState, datetime]] = Field(default_factory=list)

    # Confirmation evidence (None until CONFIRMED).
    confirmed_ts: datetime | None = None
    confirmed_bar_close: Decimal | None = None
    confirmed_by_bar_close: bool | None = None
    confirmed_within_n_bars: int | None = None

    # Quality flags (Decision #21).
    pairing_offset_bars: int | None = None  # detector-inline fill
    correlation_coefficient: Decimal | None = None  # Phase 7 backfill
    htf_aligned: bool | None = None  # Phase 7 Bias backfill
    in_killzone: bool | None = None  # Phase 5 time engine backfill

    @model_validator(mode="after")
    def _validate_swing_geometry(self) -> SMTDivergence:
        """Hard rule: primary strictly makes new extreme; secondary fails to;
        primary_b idx > primary_a; secondary_b idx > secondary_a;
        primary_opposing idx strictly between primary_a and primary_b."""
        if self.primary_swing_b_idx <= self.primary_swing_a_idx:
            raise ValueError(
                f"primary_swing_b_idx ({self.primary_swing_b_idx}) must be > "
                f"primary_swing_a_idx ({self.primary_swing_a_idx})"
            )
        if self.secondary_swing_b_idx <= self.secondary_swing_a_idx:
            raise ValueError(
                f"secondary_swing_b_idx ({self.secondary_swing_b_idx}) must be > "
                f"secondary_swing_a_idx ({self.secondary_swing_a_idx})"
            )
        if not (
            self.primary_swing_a_idx < self.primary_opposing_swing_idx < self.primary_swing_b_idx
        ):
            raise ValueError(
                f"primary_opposing_swing_idx ({self.primary_opposing_swing_idx}) "
                f"must be strictly between primary_swing_a_idx "
                f"({self.primary_swing_a_idx}) and primary_swing_b_idx "
                f"({self.primary_swing_b_idx})"
            )
        if self.direction == FVGDirection.BEARISH:
            if self.primary_swing_b_price <= self.primary_swing_a_price:
                raise ValueError(
                    f"BEARISH SMT requires primary_swing_b_price "
                    f"({self.primary_swing_b_price}) > primary_swing_a_price "
                    f"({self.primary_swing_a_price}) — primary must strictly make HH"
                )
            if self.secondary_swing_b_price > self.secondary_swing_a_price:
                raise ValueError(
                    f"BEARISH SMT requires secondary_swing_b_price "
                    f"({self.secondary_swing_b_price}) <= secondary_swing_a_price "
                    f"({self.secondary_swing_a_price}) — secondary must fail to "
                    f"confirm HH"
                )
            # opposing swing on primary is a swing low — must lie below both
            # primary_a and primary_b (the local low between two highs).
            if self.primary_opposing_swing_price >= self.primary_swing_a_price:
                raise ValueError(
                    f"BEARISH SMT primary_opposing_swing_price "
                    f"({self.primary_opposing_swing_price}) must be < "
                    f"primary_swing_a_price ({self.primary_swing_a_price}); "
                    f"opposing swing must be a swing LOW between the two HHs"
                )
            if self.primary_opposing_swing_price >= self.primary_swing_b_price:
                raise ValueError(
                    f"BEARISH SMT primary_opposing_swing_price "
                    f"({self.primary_opposing_swing_price}) must be < "
                    f"primary_swing_b_price ({self.primary_swing_b_price})"
                )
        else:  # BULLISH
            if self.primary_swing_b_price >= self.primary_swing_a_price:
                raise ValueError(
                    f"BULLISH SMT requires primary_swing_b_price "
                    f"({self.primary_swing_b_price}) < primary_swing_a_price "
                    f"({self.primary_swing_a_price}) — primary must strictly make LL"
                )
            if self.secondary_swing_b_price < self.secondary_swing_a_price:
                raise ValueError(
                    f"BULLISH SMT requires secondary_swing_b_price "
                    f"({self.secondary_swing_b_price}) >= secondary_swing_a_price "
                    f"({self.secondary_swing_a_price}) — secondary must fail to "
                    f"confirm LL"
                )
            if self.primary_opposing_swing_price <= self.primary_swing_a_price:
                raise ValueError(
                    f"BULLISH SMT primary_opposing_swing_price "
                    f"({self.primary_opposing_swing_price}) must be > "
                    f"primary_swing_a_price ({self.primary_swing_a_price}); "
                    f"opposing swing must be a swing HIGH between the two LLs"
                )
            if self.primary_opposing_swing_price <= self.primary_swing_b_price:
                raise ValueError(
                    f"BULLISH SMT primary_opposing_swing_price "
                    f"({self.primary_opposing_swing_price}) must be > "
                    f"primary_swing_b_price ({self.primary_swing_b_price})"
                )
        return self

    @model_validator(mode="after")
    def _validate_confirmation_consistency(self) -> SMTDivergence:
        """CONFIRMED requires confirmed_ts + confirmed_bar_close +
        confirmed_by_bar_close + confirmed_within_n_bars all set;
        PENDING forbids any of them."""
        if self.state == SMTDivergenceState.CONFIRMED:
            if self.confirmed_ts is None:
                raise ValueError("state=CONFIRMED requires confirmed_ts to be set")
            if self.confirmed_bar_close is None:
                raise ValueError("state=CONFIRMED requires confirmed_bar_close (Decimal, not None)")
            if self.confirmed_by_bar_close is None:
                raise ValueError(
                    "state=CONFIRMED requires confirmed_by_bar_close (True/False, not None)"
                )
            if self.confirmed_within_n_bars is None:
                raise ValueError("state=CONFIRMED requires confirmed_within_n_bars (int, not None)")
            if self.confirmed_within_n_bars <= 0:
                raise ValueError(
                    f"confirmed_within_n_bars ({self.confirmed_within_n_bars}) must be > 0"
                )
        else:
            if self.confirmed_ts is not None:
                raise ValueError("state=PENDING forbids confirmed_ts")
            if self.confirmed_bar_close is not None:
                raise ValueError("state=PENDING forbids confirmed_bar_close")
            if self.confirmed_by_bar_close is not None:
                raise ValueError("state=PENDING forbids confirmed_by_bar_close")
            if self.confirmed_within_n_bars is not None:
                raise ValueError("state=PENDING forbids confirmed_within_n_bars")
        return self

    @model_validator(mode="after")
    def _validate_distinct_symbols(self) -> SMTDivergence:
        """primary_symbol and secondary_symbol must differ — SMT is intermarket."""
        if self.primary_symbol == self.secondary_symbol:
            raise ValueError(
                f"SMTDivergence requires distinct primary_symbol / secondary_symbol; "
                f"both = {self.primary_symbol!r}"
            )
        return self

    @property
    def primary_break_distance(self) -> Decimal:
        """Absolute distance primary_b extended past primary_a."""
        if self.direction == FVGDirection.BEARISH:
            return self.primary_swing_b_price - self.primary_swing_a_price
        return self.primary_swing_a_price - self.primary_swing_b_price

    @property
    def secondary_failure_distance(self) -> Decimal:
        """How far secondary fell short of confirming (≥ 0).

        BEARISH (HH unconfirmed): secondary_a_price - secondary_b_price
        BULLISH (LL unconfirmed): secondary_b_price - secondary_a_price
        """
        if self.direction == FVGDirection.BEARISH:
            return self.secondary_swing_a_price - self.secondary_swing_b_price
        return self.secondary_swing_b_price - self.secondary_swing_a_price

    @staticmethod
    def check_transition(old: SMTDivergenceState, new: SMTDivergenceState) -> None:
        if old == new:
            return
        allowed = _SMT_DIVERGENCE_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalSMTDivergenceTransitionError(
                f"illegal SMTDivergence transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(
        self,
        new: SMTDivergenceState,
        ts: datetime,
        *,
        confirmed_ts: datetime | None = None,
        confirmed_bar_close: Decimal | None = None,
        confirmed_by_bar_close: bool | None = None,
        confirmed_within_n_bars: int | None = None,
    ) -> SMTDivergence:
        """Advance state, optionally setting confirmation evidence on CONFIRMED."""
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        if new == SMTDivergenceState.CONFIRMED:
            data["confirmed_ts"] = confirmed_ts if confirmed_ts is not None else ts
            data["confirmed_bar_close"] = confirmed_bar_close
            data["confirmed_by_bar_close"] = confirmed_by_bar_close
            data["confirmed_within_n_bars"] = confirmed_within_n_bars
        return SMTDivergence(**data)


# ---------------------------------------------------------------------------
# Dealing Range + Premium/Discount Zone (Sprint 2.x — INN-165)
# Per knowledge/concepts/key_level/dealing_range.yaml + premium_discount.yaml.
#     1 directional swing-leg (low↔high pair) → 1 DealingRange
#     2-state machine ACTIVE → BROKEN (atom_minimalism)
#     PremiumDiscountZone = one quadrant of the range (premium / equilibrium /
#     discount), embedded as value objects on the DealingRange entity.
# ---------------------------------------------------------------------------


class DealingRangeQuadrant(StrEnum):
    """Premium/Equilibrium/Discount classification of a price within a DealingRange.

    Per premium_discount.yaml position_check + dealing_range.yaml key_levels:
      ratio = (price - range_low) / (range_high - range_low)
      |ratio - 0.5| <= equilibrium_band_pct  → EQUILIBRIUM (neutral / no edge)
      ratio > 0.5 + band                     → PREMIUM (upper half; short bias)
      ratio < 0.5 - band                     → DISCOUNT (lower half; long bias)
    """

    PREMIUM = "premium"
    EQUILIBRIUM = "equilibrium"
    DISCOUNT = "discount"


class DealingRangeState(StrEnum):
    """Dealing-range lifecycle (atom_minimalism: 2 states).

    ACTIVE  — both anchor swings still bound the range; price within or
              retesting equilibrium / quadrants.
    BROKEN  — a closed bar has closed past ``range_high`` (premium_expansion)
              or ``range_low`` (discount_expansion); range invalidated.
              ``broken_side`` records which direction broke (BULLISH = above,
              BEARISH = below); yaml's ``rebalance`` substate is deferred to
              SOP-level Confluence flags.
    """

    ACTIVE = "active"
    BROKEN = "broken"


_DEALING_RANGE_TRANSITIONS: dict[DealingRangeState, frozenset[DealingRangeState]] = {
    DealingRangeState.ACTIVE: frozenset({DealingRangeState.BROKEN}),
    DealingRangeState.BROKEN: frozenset(),
}


class IllegalDealingRangeTransitionError(ValueError):
    """Tried to advance DealingRange past terminal BROKEN or skip a state."""


class PremiumDiscountZone(BaseModel):
    """One quadrant of a DealingRange — value object (no own state machine).

    Embedded inside :class:`DealingRange` (premium_zone / discount_zone /
    equilibrium_zone). Geometry is carried by the shared market_structure
    :class:`PriceZone` (top / bottom / optional ce) — same Pydantic type
    that W1-05 :class:`HTFPDAOverlap` uses, keeping detector-layer atoms
    on a single zone abstraction.

    Per premium_discount.yaml zones field — three sibling quadrants share
    this shape; the ``quadrant`` discriminator distinguishes them.

    Convenience accessors (``top`` / ``bottom`` / ``mid`` / ``size``) are
    properties over ``price_zone``; downstream consumers can read either
    the typed PriceZone or the bare Decimals without unpacking.
    """

    model_config = ConfigDict(frozen=True)

    quadrant: DealingRangeQuadrant
    price_zone: PriceZone

    @property
    def top(self) -> Decimal:
        return self.price_zone.top

    @property
    def bottom(self) -> Decimal:
        return self.price_zone.bottom

    @property
    def mid(self) -> Decimal:
        return (self.price_zone.top + self.price_zone.bottom) / Decimal(2)

    @property
    def size(self) -> Decimal:
        return self.price_zone.top - self.price_zone.bottom


class DealingRange(BaseModel):
    """Dealing Range — swing-anchored interval that defines the PD basis.

    Per knowledge/concepts/key_level/dealing_range.yaml + premium_discount.yaml:
        - Anchored by a most-recent opposite-direction swing pair (swing high
          and swing low) detected upstream by ``_swings.detect_swings``.
        - Defines the equilibrium (50% midpoint), premium half (50%-100%),
          discount half (0%-50%), and a narrow equilibrium band around the
          midpoint (`equilibrium_band_pct`, default 0.05).
        - Direction (`FVGDirection`) records the leg that built the range:
          BULLISH = low→high pair (range_low swing precedes range_high swing);
          BEARISH = high→low pair (range_high swing precedes range_low swing).

    Atom minimalism (Patrick lock):
        - 1:1 (leg_start_swing, leg_end_swing) opposite pair → 1 DealingRange
        - 2-state machine ACTIVE → BROKEN only
        - yaml's ``premium_expansion`` / ``discount_expansion`` / ``rebalance``
          subdivisions collapse into a single BROKEN terminal with a
          ``broken_side`` flag (Decision #21 quality-flag pattern).
        - This atom does NOT re-detect swings — it composes over
          ``_swings.detect_swings`` (shared with OB / Structure / OTE).

    Geometry — shared :class:`PriceZone` (market_structure/models.py) carries
    the full range as ``price_zone`` (top=range_high, bottom=range_low,
    ce=equilibrium). The three quadrant sub-zones each wrap their own
    PriceZone inside :class:`PremiumDiscountZone`. This matches W1-05
    :class:`HTFPDAOverlap`'s ``price_zone`` field convention so detector-
    layer atoms feeding ConfluenceEngine v0.2 LocationScore share one zone
    abstraction (per PM coordination 2026-05-07).

        equilibrium       = (range_high + range_low) / 2
        band_half_height  = equilibrium_band_pct * (range_high - range_low)
        premium_zone      = [equilibrium,                       range_high]
        discount_zone     = [range_low,                         equilibrium]
        equilibrium_zone  = [equilibrium - band_half_height,    equilibrium + band_half_height]

    Distinct from :class:`OTEZone`:
        OTEZone covers a 62%-79% Fib retracement window (entry zone, narrow);
        DealingRange covers the full interval and partitions it into halves
        (overall PD bias / LocationScore quadrant input). Both consume the
        same swing pairs but never collide.

    Quality flags (Decision #21 — never reject formation):
        equilibrium_band_pct: Decimal
            Half-width of the EQ neutral band as a fraction of range size
            (default 0.05 ⇒ ±5% around the 50% midpoint). yaml's
            ``eq_neutral_zone_ticks`` (default 5) is the tick-based
            counterpart; this model standardises on the fractional form to
            stay symbol/instrument-agnostic.
        broken_side: FVGDirection | None
            On BROKEN: BULLISH = closed above range_high (premium expansion),
            BEARISH = closed below range_low (discount expansion).
        htf_aligned / in_killzone / at_htf_pda: Phase 5/7 backfill.

    Convenience accessors (``range_high`` / ``range_low`` / ``equilibrium`` /
    ``size`` / ``ce``) project the underlying PriceZone — kept as
    properties so the canonical geometry lives in a single field.
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection  # BULLISH = built bottom-up; BEARISH = built top-down

    # Source swing anchors (delegated to upstream _swings.detect_swings).
    range_high_swing_idx: int
    range_high_swing_ts: datetime
    range_low_swing_idx: int
    range_low_swing_ts: datetime

    # Shared market_structure PriceZone view of the full range
    # (top=range_high, bottom=range_low, ce=equilibrium). Mirrors
    # HTFPDAOverlap.price_zone naming for cross-atom consistency.
    price_zone: PriceZone

    # Equilibrium neutral band width (fraction of range size).
    equilibrium_band_pct: Decimal

    # Three embedded quadrant zones (each carries its own PriceZone).
    premium_zone: PremiumDiscountZone
    discount_zone: PremiumDiscountZone
    equilibrium_zone: PremiumDiscountZone

    # Range "formed" timestamp = the later swing's bar ts (cluster confirmed).
    formed_ts: datetime

    state: DealingRangeState = DealingRangeState.ACTIVE
    state_history: list[tuple[DealingRangeState, datetime]] = Field(default_factory=list)

    # Break evidence (None until BROKEN).
    broken_ts: datetime | None = None
    broken_side: FVGDirection | None = None

    # Phase backfill flags.
    htf_aligned: bool | None = None
    in_killzone: bool | None = None
    at_htf_pda: bool | None = None

    @model_validator(mode="after")
    def _validate_geometry(self) -> DealingRange:
        # PriceZone validator already enforces top > bottom and ce in bounds;
        # here we additionally lock ce = midpoint (DealingRange invariant).
        if self.price_zone.ce is None:
            raise ValueError("DealingRange.price_zone must set ce to the equilibrium midpoint")
        expected_eq = (self.price_zone.top + self.price_zone.bottom) / Decimal(2)
        if self.price_zone.ce != expected_eq:
            raise ValueError(
                f"price_zone.ce ({self.price_zone.ce}) must equal "
                f"(range_high + range_low) / 2 ({expected_eq})"
            )
        if self.equilibrium_band_pct <= Decimal("0") or self.equilibrium_band_pct >= Decimal("0.5"):
            raise ValueError(
                f"equilibrium_band_pct ({self.equilibrium_band_pct}) must be in (0, 0.5)"
            )

        range_high = self.price_zone.top
        range_low = self.price_zone.bottom
        equilibrium = self.price_zone.ce
        size = range_high - range_low
        band_half = self.equilibrium_band_pct * size

        # Premium quadrant = upper half [equilibrium, range_high].
        if self.premium_zone.quadrant != DealingRangeQuadrant.PREMIUM:
            raise ValueError(
                f"premium_zone.quadrant must be PREMIUM, got {self.premium_zone.quadrant.value}"
            )
        if self.premium_zone.top != range_high or self.premium_zone.bottom != equilibrium:
            raise ValueError(
                f"premium_zone bounds must equal [equilibrium, range_high] = "
                f"[{equilibrium}, {range_high}], got "
                f"[{self.premium_zone.bottom}, {self.premium_zone.top}]"
            )

        # Discount quadrant = lower half [range_low, equilibrium].
        if self.discount_zone.quadrant != DealingRangeQuadrant.DISCOUNT:
            raise ValueError(
                f"discount_zone.quadrant must be DISCOUNT, got {self.discount_zone.quadrant.value}"
            )
        if self.discount_zone.top != equilibrium or self.discount_zone.bottom != range_low:
            raise ValueError(
                f"discount_zone bounds must equal [range_low, equilibrium] = "
                f"[{range_low}, {equilibrium}], got "
                f"[{self.discount_zone.bottom}, {self.discount_zone.top}]"
            )

        # Equilibrium band = [eq - band_half, eq + band_half].
        if self.equilibrium_zone.quadrant != DealingRangeQuadrant.EQUILIBRIUM:
            raise ValueError(
                f"equilibrium_zone.quadrant must be EQUILIBRIUM, got "
                f"{self.equilibrium_zone.quadrant.value}"
            )
        expected_eq_top = equilibrium + band_half
        expected_eq_bottom = equilibrium - band_half
        if (
            self.equilibrium_zone.top != expected_eq_top
            or self.equilibrium_zone.bottom != expected_eq_bottom
        ):
            raise ValueError(
                f"equilibrium_zone bounds must equal [eq - {band_half}, eq + {band_half}] = "
                f"[{expected_eq_bottom}, {expected_eq_top}], got "
                f"[{self.equilibrium_zone.bottom}, {self.equilibrium_zone.top}]"
            )

        # Direction-leg consistency: BULLISH = low swing precedes high swing.
        if self.direction == FVGDirection.BULLISH:
            if self.range_low_swing_idx >= self.range_high_swing_idx:
                raise ValueError(
                    f"BULLISH DealingRange requires range_low_swing_idx "
                    f"({self.range_low_swing_idx}) < range_high_swing_idx "
                    f"({self.range_high_swing_idx})"
                )
            if self.formed_ts != self.range_high_swing_ts:
                raise ValueError(
                    f"BULLISH DealingRange formed_ts ({self.formed_ts}) must equal "
                    f"range_high_swing_ts ({self.range_high_swing_ts})"
                )
        else:
            if self.range_high_swing_idx >= self.range_low_swing_idx:
                raise ValueError(
                    f"BEARISH DealingRange requires range_high_swing_idx "
                    f"({self.range_high_swing_idx}) < range_low_swing_idx "
                    f"({self.range_low_swing_idx})"
                )
            if self.formed_ts != self.range_low_swing_ts:
                raise ValueError(
                    f"BEARISH DealingRange formed_ts ({self.formed_ts}) must equal "
                    f"range_low_swing_ts ({self.range_low_swing_ts})"
                )
        return self

    @model_validator(mode="after")
    def _validate_broken_consistency(self) -> DealingRange:
        if self.state == DealingRangeState.BROKEN:
            if self.broken_ts is None:
                raise ValueError("state=BROKEN requires broken_ts to be set")
            if self.broken_side is None:
                raise ValueError("state=BROKEN requires broken_side to be set")
        else:
            if self.broken_ts is not None:
                raise ValueError("state=ACTIVE forbids broken_ts")
            if self.broken_side is not None:
                raise ValueError("state=ACTIVE forbids broken_side")
        return self

    @property
    def range_high(self) -> Decimal:
        """Upper anchor — alias for ``price_zone.top``."""
        return self.price_zone.top

    @property
    def range_low(self) -> Decimal:
        """Lower anchor — alias for ``price_zone.bottom``."""
        return self.price_zone.bottom

    @property
    def equilibrium(self) -> Decimal:
        """50% midpoint — alias for ``price_zone.ce`` (validator guarantees set)."""
        ce = self.price_zone.ce
        if ce is None:
            return (self.price_zone.top + self.price_zone.bottom) / Decimal(2)
        return ce

    @property
    def size(self) -> Decimal:
        return self.price_zone.top - self.price_zone.bottom

    @property
    def ce(self) -> Decimal:
        """Consequent Encroachment alias — equilibrium midpoint of the range."""
        return self.equilibrium

    @staticmethod
    def check_transition(old: DealingRangeState, new: DealingRangeState) -> None:
        if old == new:
            return
        allowed = _DEALING_RANGE_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalDealingRangeTransitionError(
                f"illegal DealingRange transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(
        self,
        new: DealingRangeState,
        ts: datetime,
        *,
        broken_side: FVGDirection | None = None,
    ) -> DealingRange:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        if new == DealingRangeState.BROKEN:
            if broken_side is None:
                raise ValueError("BROKEN transition requires broken_side")
            data["broken_ts"] = ts
            data["broken_side"] = broken_side
        return DealingRange(**data)


# ---------------------------------------------------------------------------
# Power of 3 — AMD Phase Tracking (M2 INN-188)
# Per knowledge/concepts/narrative/power_of_3_amd.yaml v1.0:
#     1 cycle anchor → 1 AMDPhase entity
#     3-state machine ACCUMULATION → MANIPULATION → DISTRIBUTION (linear,
#     no rollback) — extends atom_minimalism's 2-state default to honour
#     ICT's canonical three-phase definition.
# ---------------------------------------------------------------------------


class AMDPhaseState(StrEnum):
    """Power of 3 AMD-cycle lifecycle (3 states, linear).

    ACCUMULATION  — anchor + ``accumulation_lookback_bars`` of bars已收;
                    acc_high / acc_low 已确立;Judas Swing 尚未观察到。
    MANIPULATION  — Judas Swing 已观察 (BULLISH cycle: bar.low < acc_low and
                    bar.close >= acc_low;BEARISH cycle: bar.high > acc_high
                    and bar.close <= acc_high)。distribution 尚未触发。
    DISTRIBUTION  — 真实方向已展开 (BULLISH: bar.close > acc_high;BEARISH:
                    bar.close < acc_low) — terminal。
    """

    ACCUMULATION = "accumulation"
    MANIPULATION = "manipulation"
    DISTRIBUTION = "distribution"


_AMD_PHASE_TRANSITIONS: dict[AMDPhaseState, frozenset[AMDPhaseState]] = {
    AMDPhaseState.ACCUMULATION: frozenset({AMDPhaseState.MANIPULATION}),
    AMDPhaseState.MANIPULATION: frozenset({AMDPhaseState.DISTRIBUTION}),
    AMDPhaseState.DISTRIBUTION: frozenset(),
}


class IllegalAMDPhaseTransitionError(ValueError):
    """Tried to advance an AMDPhase along an illegal A→M→D edge."""


class AMDPhase(BaseModel):
    """ICT canonical Power of 3 (Accumulation → Manipulation → Distribution) cycle.

    Per knowledge/concepts/narrative/power_of_3_amd.yaml v1.0 — detector-spec
    投影 of POWER_OF_3 narrative concept (CLASSIC_AMD variant only;intraday
    Morning-Lunch-PM 版交给 narrative engine 直接消费 power_of_3.yaml)。

    Direction convention:
        ``direction`` = cycle 真实分发方向 = HTF bias (上游 anchor 提供):
            BULLISH → 真实方向上行;Manipulation 是 downside Judas (扫 acc_low)
                      Distribution = 后续 bar.close > acc_high
            BEARISH → 真实方向下行;Manipulation 是 upside Judas (扫 acc_high)
                      Distribution = 后续 bar.close < acc_low

    Geometry (hard rule — Decision #21 identification layer):
        - acc_high > acc_low (区间不退化)
        - cycle_anchor_idx <= accumulation_end_idx;且 accumulation_end_idx -
          cycle_anchor_idx >= 1 (至少一根 closed bar 进 accumulation 窗)
        - 当 state >= MANIPULATION:
            BULLISH: manipulation_extreme_price < acc_low
            BEARISH: manipulation_extreme_price > acc_high
            manipulation_idx > accumulation_end_idx
        - 当 state == DISTRIBUTION:
            BULLISH: distribution_trigger_close > acc_high
            BEARISH: distribution_trigger_close < acc_low
            distribution_idx > manipulation_idx

    State machine (A → M → D linear; 无回退;DISTRIBUTION = terminal):
        ACCUMULATION — acc 区间确立,Judas 未发生
        MANIPULATION — Judas Swing 已观察,distribution 未发生
        DISTRIBUTION — 真实方向 close-through 已观察,terminal

    Quality flags (Decision #21 — never reject formation):
        accumulation_range_size: Decimal | None
            acc_high - acc_low,detector inline 填充。
        manipulation_depth: Decimal | None
            仅 MANIPULATION+ 后填充。BULLISH = acc_low - manipulation_extreme;
            BEARISH = manipulation_extreme - acc_high (> 0)。
        manipulation_to_distribution_bars: int | None
            仅 DISTRIBUTION 后填充。manipulation idx → distribution idx 间距 (> 0)。
        distribution_within_n_bars: int | None
            仅 DISTRIBUTION 后填充。accumulation_end_idx → distribution idx 间距 (> 0)。
        htf_aligned / in_killzone: Phase 5/7 backfill。
    """

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection  # HTF bias direction = real distribution direction

    # Cycle anchor (上游 time engine 决定 anchor 语义)
    cycle_anchor_idx: int
    cycle_anchor_ts: datetime

    # Accumulation range (已在 acc 窗结束时确立)
    acc_high: Decimal
    acc_high_idx: int
    acc_high_ts: datetime
    acc_low: Decimal
    acc_low_idx: int
    acc_low_ts: datetime
    accumulation_end_idx: int  # last bar of acc lookback window
    accumulation_end_ts: datetime

    state: AMDPhaseState = AMDPhaseState.ACCUMULATION
    state_history: list[tuple[AMDPhaseState, datetime]] = Field(default_factory=list)

    # Manipulation evidence (None until MANIPULATION+).
    manipulation_idx: int | None = None
    manipulation_ts: datetime | None = None
    manipulation_extreme_price: Decimal | None = None
    manipulation_close: Decimal | None = None

    # Distribution evidence (None until DISTRIBUTION).
    distribution_idx: int | None = None
    distribution_ts: datetime | None = None
    distribution_trigger_close: Decimal | None = None

    # Quality flags (Decision #21).
    accumulation_range_size: Decimal | None = None  # detector-inline
    manipulation_depth: Decimal | None = None  # detector-inline (MANIPULATION+)
    manipulation_to_distribution_bars: int | None = None  # detector-inline (DISTRIBUTION)
    distribution_within_n_bars: int | None = None  # detector-inline (DISTRIBUTION)
    htf_aligned: bool | None = None  # Phase 7 Bias backfill
    in_killzone: bool | None = None  # Phase 5 time engine backfill

    @model_validator(mode="after")
    def _validate_accumulation_geometry(self) -> AMDPhase:
        if self.acc_high <= self.acc_low:
            raise ValueError(
                f"acc_high ({self.acc_high}) must be > acc_low ({self.acc_low}); "
                f"degenerate accumulation range"
            )
        if self.accumulation_end_idx < self.cycle_anchor_idx:
            raise ValueError(
                f"accumulation_end_idx ({self.accumulation_end_idx}) must be >= "
                f"cycle_anchor_idx ({self.cycle_anchor_idx})"
            )
        if self.accumulation_end_idx - self.cycle_anchor_idx < 1:
            raise ValueError(
                f"accumulation_end_idx - cycle_anchor_idx ({self.accumulation_end_idx - self.cycle_anchor_idx}) "
                f"must be >= 1 (at least one closed bar in the accumulation window)"
            )
        if self.acc_high_idx < self.cycle_anchor_idx or self.acc_high_idx > self.accumulation_end_idx:
            raise ValueError(
                f"acc_high_idx ({self.acc_high_idx}) must lie within "
                f"[cycle_anchor_idx ({self.cycle_anchor_idx}), accumulation_end_idx "
                f"({self.accumulation_end_idx})]"
            )
        if self.acc_low_idx < self.cycle_anchor_idx or self.acc_low_idx > self.accumulation_end_idx:
            raise ValueError(
                f"acc_low_idx ({self.acc_low_idx}) must lie within "
                f"[cycle_anchor_idx ({self.cycle_anchor_idx}), accumulation_end_idx "
                f"({self.accumulation_end_idx})]"
            )
        return self

    @model_validator(mode="after")
    def _validate_manipulation_consistency(self) -> AMDPhase:
        manipulation_fields = (
            self.manipulation_idx,
            self.manipulation_ts,
            self.manipulation_extreme_price,
            self.manipulation_close,
        )
        if self.state in (AMDPhaseState.MANIPULATION, AMDPhaseState.DISTRIBUTION):
            if any(f is None for f in manipulation_fields):
                raise ValueError(
                    f"state={self.state.value} requires manipulation_idx / "
                    f"manipulation_ts / manipulation_extreme_price / "
                    f"manipulation_close all set"
                )
            assert self.manipulation_idx is not None
            assert self.manipulation_extreme_price is not None
            assert self.manipulation_close is not None
            if self.manipulation_idx <= self.accumulation_end_idx:
                raise ValueError(
                    f"manipulation_idx ({self.manipulation_idx}) must be > "
                    f"accumulation_end_idx ({self.accumulation_end_idx})"
                )
            if self.direction == FVGDirection.BULLISH:
                if self.manipulation_extreme_price >= self.acc_low:
                    raise ValueError(
                        f"BULLISH AMD requires manipulation_extreme_price "
                        f"({self.manipulation_extreme_price}) < acc_low "
                        f"({self.acc_low}) — Judas must wick below acc_low"
                    )
                if self.manipulation_close < self.acc_low:
                    raise ValueError(
                        f"BULLISH AMD requires manipulation_close "
                        f"({self.manipulation_close}) >= acc_low ({self.acc_low}) — "
                        f"Judas close must recover into the acc range"
                    )
            else:  # BEARISH
                if self.manipulation_extreme_price <= self.acc_high:
                    raise ValueError(
                        f"BEARISH AMD requires manipulation_extreme_price "
                        f"({self.manipulation_extreme_price}) > acc_high "
                        f"({self.acc_high}) — Judas must wick above acc_high"
                    )
                if self.manipulation_close > self.acc_high:
                    raise ValueError(
                        f"BEARISH AMD requires manipulation_close "
                        f"({self.manipulation_close}) <= acc_high ({self.acc_high}) — "
                        f"Judas close must recover into the acc range"
                    )
        else:
            if any(f is not None for f in manipulation_fields):
                raise ValueError(
                    f"state={self.state.value} forbids any manipulation_* field; "
                    f"got idx={self.manipulation_idx}, ts={self.manipulation_ts}, "
                    f"extreme={self.manipulation_extreme_price}, "
                    f"close={self.manipulation_close}"
                )
            if self.manipulation_depth is not None:
                raise ValueError(
                    f"state=ACCUMULATION forbids manipulation_depth "
                    f"(got {self.manipulation_depth})"
                )
        return self

    @model_validator(mode="after")
    def _validate_distribution_consistency(self) -> AMDPhase:
        distribution_fields = (
            self.distribution_idx,
            self.distribution_ts,
            self.distribution_trigger_close,
        )
        if self.state == AMDPhaseState.DISTRIBUTION:
            if any(f is None for f in distribution_fields):
                raise ValueError(
                    "state=DISTRIBUTION requires distribution_idx / "
                    "distribution_ts / distribution_trigger_close all set"
                )
            assert self.distribution_idx is not None
            assert self.distribution_trigger_close is not None
            assert self.manipulation_idx is not None  # implied by manipulation validator
            if self.distribution_idx <= self.manipulation_idx:
                raise ValueError(
                    f"distribution_idx ({self.distribution_idx}) must be > "
                    f"manipulation_idx ({self.manipulation_idx})"
                )
            if self.direction == FVGDirection.BULLISH:
                if self.distribution_trigger_close <= self.acc_high:
                    raise ValueError(
                        f"BULLISH AMD requires distribution_trigger_close "
                        f"({self.distribution_trigger_close}) > acc_high "
                        f"({self.acc_high}) — distribution body break"
                    )
            else:  # BEARISH
                if self.distribution_trigger_close >= self.acc_low:
                    raise ValueError(
                        f"BEARISH AMD requires distribution_trigger_close "
                        f"({self.distribution_trigger_close}) < acc_low "
                        f"({self.acc_low}) — distribution body break"
                    )
            if (
                self.manipulation_to_distribution_bars is not None
                and self.manipulation_to_distribution_bars <= 0
            ):
                raise ValueError(
                    f"manipulation_to_distribution_bars "
                    f"({self.manipulation_to_distribution_bars}) must be > 0"
                )
            if (
                self.distribution_within_n_bars is not None
                and self.distribution_within_n_bars <= 0
            ):
                raise ValueError(
                    f"distribution_within_n_bars ({self.distribution_within_n_bars}) "
                    f"must be > 0"
                )
        else:
            if any(f is not None for f in distribution_fields):
                raise ValueError(
                    f"state={self.state.value} forbids any distribution_* field; "
                    f"got idx={self.distribution_idx}, ts={self.distribution_ts}, "
                    f"close={self.distribution_trigger_close}"
                )
            if self.manipulation_to_distribution_bars is not None:
                raise ValueError(
                    f"state={self.state.value} forbids manipulation_to_distribution_bars "
                    f"(got {self.manipulation_to_distribution_bars})"
                )
            if self.distribution_within_n_bars is not None:
                raise ValueError(
                    f"state={self.state.value} forbids distribution_within_n_bars "
                    f"(got {self.distribution_within_n_bars})"
                )
        return self

    @property
    def accumulation_size(self) -> Decimal:
        """Convenience: acc_high - acc_low (always > 0 by validator)."""
        return self.acc_high - self.acc_low

    @staticmethod
    def check_transition(old: AMDPhaseState, new: AMDPhaseState) -> None:
        if old == new:
            return
        allowed = _AMD_PHASE_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalAMDPhaseTransitionError(
                f"illegal AMDPhase transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(
        self,
        new: AMDPhaseState,
        ts: datetime,
        *,
        manipulation_idx: int | None = None,
        manipulation_ts: datetime | None = None,
        manipulation_extreme_price: Decimal | None = None,
        manipulation_close: Decimal | None = None,
        manipulation_depth: Decimal | None = None,
        distribution_idx: int | None = None,
        distribution_ts: datetime | None = None,
        distribution_trigger_close: Decimal | None = None,
        manipulation_to_distribution_bars: int | None = None,
        distribution_within_n_bars: int | None = None,
    ) -> AMDPhase:
        """Advance the cycle along A→M→D, populating evidence on the
        crossed edge."""
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        if new == AMDPhaseState.MANIPULATION:
            data["manipulation_idx"] = manipulation_idx
            data["manipulation_ts"] = manipulation_ts if manipulation_ts is not None else ts
            data["manipulation_extreme_price"] = manipulation_extreme_price
            data["manipulation_close"] = manipulation_close
            data["manipulation_depth"] = manipulation_depth
        elif new == AMDPhaseState.DISTRIBUTION:
            data["distribution_idx"] = distribution_idx
            data["distribution_ts"] = distribution_ts if distribution_ts is not None else ts
            data["distribution_trigger_close"] = distribution_trigger_close
            data["manipulation_to_distribution_bars"] = manipulation_to_distribution_bars
            data["distribution_within_n_bars"] = distribution_within_n_bars
        return AMDPhase(**data)
