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
