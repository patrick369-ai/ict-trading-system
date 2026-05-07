"""Pydantic v2 models for the Review Engine v1.

Per ``docs/m2/review_engine_spec.md`` §4 / §5 / §8 — this module locks the
Report and Metric schemas, the ``LessonLabelTaxonomy v1`` 32-value set, and
the chain envelopes consumed by the engine.

Design notes:

- Reports are ``frozen=True`` + ``extra="forbid"`` + ``validate_assignment=True``
  per spec §1.1.2; they are the public contract surface (CCR-0014 pending
  Architecture Lead Accept).
- ``LESSON_LABEL_TAXONOMY_V1`` is intentionally a frozenset of 32 strings —
  ``StrEnum`` was rejected because it widens taxonomy maintenance to require
  Python releases. The frozenset + ``model_validator`` reject path keeps the
  vocabulary editable without breaking ABI.
- ``PostTradeReviewChain`` / ``DailyReviewChain`` are engine-internal
  envelopes; they exist so ``_compute_*_metrics`` is a pure sync function
  with one BaseModel argument and the I/O happens elsewhere (per spec §1.3.6
  / §1.3.14).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..bias_engine.daily import BiasDirection, ExpectedDayType
from ..entry_engine.models import TradeCandidate
from ..execution_engine.models import ExecutionReport
from ..order_engine.models import OrderIntent
from ..planning.models import MarketNarrative, TradingPlan
from ..risk_engine.models import RiskDecision
from ..setup_engine.models import SetupDecision
from ..trade_manager.models import PositionState, TradeReview

# ---------------------------------------------------------------------------
# Enums (spec §4.1 / §5.1)
# ---------------------------------------------------------------------------


class TradeOutcome(StrEnum):
    """Discrete trade outcome per spec §4.1.

    The five values cover every terminal ``PositionStatus``:

    - ``WIN`` / ``LOSS`` / ``BREAKEVEN`` for ``PositionStatus.CLOSED``
      (further split by realized PnL sign).
    - ``CANCELLED`` for ``PositionStatus.CANCELLED`` (no fill ever occurred).
    - ``INVALIDATED`` for ``PositionStatus.INVALIDATED`` (rejected after risk
      gate or invalidated by SL breach pre-trigger).
    """

    WIN = "win"
    LOSS = "loss"
    BREAKEVEN = "breakeven"
    INVALIDATED = "invalidated"
    CANCELLED = "cancelled"


class BiasAlignmentExPost(StrEnum):
    """Ex-post alignment between realized direction and narrative bias."""

    ALIGNED = "aligned"
    PARTIALLY_ALIGNED = "partially_aligned"
    MISALIGNED = "misaligned"
    N_A = "n_a"


class ChecklistOutcome(StrEnum):
    """A+ checklist execution outcome per spec §4.1."""

    ALL_PASS = "all_pass"
    PARTIAL = "partial"
    BYPASSED = "bypassed"
    NOT_APPLICABLE = "not_applicable"


class BiasAccuracy(StrEnum):
    """Daily review bias accuracy verdict per spec §5.1."""

    CORRECT = "correct"
    PARTIALLY_CORRECT = "partially_correct"
    INCORRECT = "incorrect"
    UNKNOWN = "unknown"


# ---------------------------------------------------------------------------
# Lesson label taxonomy (spec §8)
# ---------------------------------------------------------------------------


LESSON_LABEL_TAXONOMY_V1: frozenset[str] = frozenset(
    {
        # execution
        "entry_clean_at_plan",
        "entry_chasing",
        "entry_premature",
        "entry_late_after_displacement",
        "sl_hit_clean",
        "sl_widened_during_trade",
        # trade_management
        "tp1_partial_clean",
        "tp1_skipped_into_full_stop",
        "trailing_sl_too_tight",
        "eod_force_close_loss",
        "eod_force_close_profit",
        # bias
        "bias_aligned_executed",
        "bias_misalign_executed",
        "bias_neutral_executed",
        "htf_narrative_match",
        "htf_narrative_miss",
        # killzone
        "killzone_in",
        "killzone_miss",
        # dol
        "dol_primary_hit",
        "dol_primary_miss",
        "dol_secondary_hit",
        # setup
        "setup_a_plus_clean",
        "setup_a_plus_partial",
        "setup_overlap_thin",
        "setup_at_ote_sweet_spot",
        "setup_below_ote_62",
        # news
        "news_blackout_violated",
        "news_avoided_correctly",
        # discipline
        "discipline_overtrading",
        "discipline_revenge_trading",
        "discipline_paused_on_dlg",
        "discipline_paused_on_streak",
    }
)
"""Locked v1 set; spec §8.2 enforces exactly 32 labels."""

LESSON_LABEL_TAXONOMY_VERSION: str = "v1"


def _validate_lesson_labels(value: list[str]) -> list[str]:
    """Reject any label outside ``LESSON_LABEL_TAXONOMY_V1``.

    Used as a Pydantic ``field_validator`` on every Report / Metrics model
    that surfaces ``lesson_labels`` so the LLM cannot leak hallucinated
    labels into the journal (spec §8.4 model_validator rule).
    """
    illegal = [label for label in value if label not in LESSON_LABEL_TAXONOMY_V1]
    if illegal:
        raise ValueError(
            f"lesson_labels contains values outside LessonLabelTaxonomy v1: "
            f"{illegal!r}"
        )
    return list(value)


# ---------------------------------------------------------------------------
# PostTradeReviewChain envelope (spec §3.1)
# ---------------------------------------------------------------------------


class PostTradeReviewChain(BaseModel):
    """Frozen envelope of all entities required to review one closed trade."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    position_state: PositionState
    trade_review_skeleton: TradeReview
    trading_plan: TradingPlan
    market_narrative: MarketNarrative
    setup_decision: SetupDecision
    trade_candidate: TradeCandidate
    risk_decision: RiskDecision
    order_intent: OrderIntent
    entry_execution_reports: list[ExecutionReport] = Field(min_length=1)
    exit_execution_reports: list[ExecutionReport] = Field(default_factory=list)
    realized_pnl: Decimal = Decimal("0")
    actual_duration_bars: int | None = None
    daily_bias_snapshot: dict[str, str | None] | None = None
    """Compact ``DailyBiasOutput`` projection — engine v1 keeps a Mapping
    rather than the full Pydantic model so the chain can be assembled by
    callers that haven't wired the bias output repo yet (spec §1.2.5
    chart_snapshot pattern).
    """


# ---------------------------------------------------------------------------
# PostTradeMetrics (spec §4.2)
# ---------------------------------------------------------------------------


class PostTradeMetrics(BaseModel):
    """Code-deterministic metrics from steps 1-3 of POST_TRADE_REVIEW_SOP."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # --- step 1: checklist 执行度 ---
    checklist_outcome: ChecklistOutcome
    checklist_passed_items: int = Field(ge=0, le=8)
    checklist_failed_items: list[str] = Field(default_factory=list)

    # --- step 2: 执行品质 ---
    entry_deviation_ticks: int | None = None
    actual_rr: Decimal | None = None
    planned_rr: Decimal | None = None
    rr_delta: Decimal | None = None
    sl_deviation_ticks: int | None = None
    tp_deviation_ticks: int | None = None

    # --- step 3: bias 吻合度 ---
    bias_alignment_ex_post: BiasAlignmentExPost
    htf_narrative_match: bool | None = None

    # --- 通用 outcome ---
    outcome: TradeOutcome
    realized_pnl: Decimal
    setup_quality_score: Decimal | None = None


# ---------------------------------------------------------------------------
# PostTradeReviewReport (spec §4.3)
# ---------------------------------------------------------------------------


class PostTradeReviewReport(BaseModel):
    """Engine output — frozen v1 contract entity (CCR-0014 pending)."""

    model_config = ConfigDict(
        frozen=True, extra="forbid", validate_assignment=True
    )

    # --- identification ---
    id: UUID = Field(default_factory=uuid4)
    trade_review_id: UUID
    position_state_id: UUID
    trade_id: UUID
    plan_id: UUID
    setup_decision_id: UUID
    candidate_id: UUID
    risk_decision_id: UUID
    order_intent_id: UUID
    symbol: str
    review_date: date
    reviewed_at: datetime
    correlation_id: UUID

    # --- engine-computed ---
    outcome: TradeOutcome
    realized_pnl: Decimal
    actual_rr: Decimal | None = None
    planned_rr: Decimal | None = None
    rr_delta: Decimal | None = None
    setup_quality_score: Decimal | None = None
    bias_alignment_ex_post: BiasAlignmentExPost
    checklist_outcome: ChecklistOutcome
    checklist_passed_items: int = Field(ge=0, le=8)
    checklist_failed_items: list[str] = Field(default_factory=list)
    entry_deviation_ticks: int | None = None
    sl_deviation_ticks: int | None = None
    tp_deviation_ticks: int | None = None
    htf_narrative_match: bool | None = None

    # --- LLM-produced ---
    reflection_highlights: list[str] = Field(default_factory=list)
    reflection_errors: list[str] = Field(default_factory=list)
    reflection_improvements: list[str] = Field(default_factory=list)
    lesson_labels: list[str] = Field(default_factory=list)
    harness_label: str | None = Field(default=None, max_length=200)

    # --- screenshot (v1 always None per spec §1.2.5) ---
    screenshot_path: str | None = None

    # --- audit / observability ---
    engine_version: str = "v1"
    taxonomy_version: str = LESSON_LABEL_TAXONOMY_VERSION
    llm_provider: str | None = None
    llm_model_tier: str = "post_trade_review"
    llm_response_cache_hit: bool = False
    warnings: list[str] = Field(default_factory=list)

    @field_validator("reviewed_at")
    @classmethod
    def _require_aware_reviewed_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("reviewed_at must be timezone-aware")
        return value

    @field_validator("setup_quality_score")
    @classmethod
    def _validate_quality_score_range(
        cls, value: Decimal | None
    ) -> Decimal | None:
        if value is not None and (value < Decimal("0") or value > Decimal("1")):
            raise ValueError(
                "setup_quality_score must satisfy 0 <= x <= 1; "
                f"got {value}"
            )
        return value

    @field_validator("lesson_labels")
    @classmethod
    def _validate_taxonomy_membership(cls, value: list[str]) -> list[str]:
        return _validate_lesson_labels(value)

    @field_validator("taxonomy_version")
    @classmethod
    def _validate_taxonomy_version_format(cls, value: str) -> str:
        if not value:
            raise ValueError("taxonomy_version must be non-empty")
        return value

    @model_validator(mode="after")
    def _validate_outcome_invariants(self) -> PostTradeReviewReport:
        """Spec §4.4 invariants between outcome ↔ pnl ↔ rr ↔ alignment."""
        if self.outcome == TradeOutcome.CANCELLED:
            if self.realized_pnl != Decimal("0"):
                raise ValueError(
                    "outcome=cancelled requires realized_pnl=0; got "
                    f"{self.realized_pnl}"
                )
            if self.actual_rr is not None:
                raise ValueError(
                    "outcome=cancelled requires actual_rr=None; got "
                    f"{self.actual_rr}"
                )
            if self.bias_alignment_ex_post != BiasAlignmentExPost.N_A:
                raise ValueError(
                    "outcome=cancelled requires bias_alignment_ex_post=n_a; "
                    f"got {self.bias_alignment_ex_post}"
                )
            if self.checklist_outcome != ChecklistOutcome.NOT_APPLICABLE:
                raise ValueError(
                    "outcome=cancelled requires checklist_outcome=not_applicable; "
                    f"got {self.checklist_outcome}"
                )
        elif self.outcome == TradeOutcome.INVALIDATED:
            if self.realized_pnl != Decimal("0"):
                raise ValueError(
                    "outcome=invalidated requires realized_pnl=0; got "
                    f"{self.realized_pnl}"
                )
            if self.bias_alignment_ex_post != BiasAlignmentExPost.N_A:
                raise ValueError(
                    "outcome=invalidated requires bias_alignment_ex_post=n_a"
                )
        elif self.outcome == TradeOutcome.WIN:
            if self.realized_pnl <= Decimal("0"):
                raise ValueError(
                    "outcome=win requires realized_pnl>0; got "
                    f"{self.realized_pnl}"
                )
            if self.actual_rr is None or self.actual_rr <= Decimal("0"):
                raise ValueError(
                    "outcome=win requires actual_rr>0; got "
                    f"{self.actual_rr}"
                )
        elif self.outcome == TradeOutcome.LOSS:
            if self.realized_pnl >= Decimal("0"):
                raise ValueError(
                    "outcome=loss requires realized_pnl<0; got "
                    f"{self.realized_pnl}"
                )
            if self.actual_rr is None or self.actual_rr >= Decimal("0"):
                raise ValueError(
                    "outcome=loss requires actual_rr<0; got "
                    f"{self.actual_rr}"
                )
        elif self.outcome == TradeOutcome.BREAKEVEN:
            if self.realized_pnl != Decimal("0"):
                raise ValueError(
                    "outcome=breakeven requires realized_pnl=0; got "
                    f"{self.realized_pnl}"
                )
            if self.actual_rr is not None and self.actual_rr != Decimal("0"):
                raise ValueError(
                    "outcome=breakeven requires actual_rr=0 or None; got "
                    f"{self.actual_rr}"
                )
        return self


# ---------------------------------------------------------------------------
# WeeklyTrackingDelta (spec §5.5)
# ---------------------------------------------------------------------------


class WeeklyTrackingDelta(BaseModel):
    """Per-day projection appended to ``DailyReviewReport`` for weekly aggregation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    date: date
    weekday: int = Field(ge=0, le=6)
    daily_pnl: Decimal
    trade_count: int = Field(ge=0)
    win_count: int = Field(ge=0)
    bias_correct: bool | None = None
    primary_dol_hit: bool | None = None
    matched_daily_profile: ExpectedDayType | None = None
    top_lesson_label: str | None = None


# ---------------------------------------------------------------------------
# DailyReviewChain envelope (spec §3.3)
# ---------------------------------------------------------------------------


class DailyReviewChain(BaseModel):
    """Frozen envelope of inputs required to render one daily review."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    target_date: date
    daily_bias_direction: BiasDirection
    daily_bias_narrative: str = ""
    realized_bias_direction: BiasDirection
    primary_dol_hit: bool | None = None
    dol_targets_achievement: dict[str, bool] = Field(default_factory=dict)
    matched_daily_profile: ExpectedDayType | None = None
    matched_weekday_behavior: str = ""
    session_pnl_breakdown: dict[str, Decimal] = Field(default_factory=dict)
    daily_pnl_state_realized: Decimal | None = None
    post_trade_reviews: list[PostTradeReviewReport] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# DailyMetrics (spec §5.2)
# ---------------------------------------------------------------------------


class DailyMetrics(BaseModel):
    """Code-deterministic metrics from steps 1-4+6 of DAILY_REVIEW_SOP."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    target_date: date
    weekday: int = Field(ge=0, le=6)

    # --- step 1: 交易汇总 ---
    trade_count: int = Field(ge=0)
    win_count: int = Field(ge=0)
    loss_count: int = Field(ge=0)
    breakeven_count: int = Field(ge=0)
    invalidated_count: int = Field(ge=0)
    cancelled_count: int = Field(ge=0)
    win_rate: Decimal | None = None
    daily_pnl: Decimal
    entry_model_breakdown: dict[str, dict[str, Decimal]] = Field(default_factory=dict)

    # --- step 2: DOL 达成度 ---
    dol_targets_achievement: dict[str, bool] = Field(default_factory=dict)
    primary_dol_hit: bool | None = None

    # --- step 3: bias 准确度 ---
    bias_accuracy: BiasAccuracy
    bias_direction_planned: BiasDirection
    bias_direction_realized: BiasDirection

    # --- step 4: session 行为 ---
    session_pnl_breakdown: dict[str, Decimal] = Field(default_factory=dict)
    matched_daily_profile: ExpectedDayType | None = None
    matched_weekday_behavior: str = ""

    # --- aggregated lesson labels (top-N from PostTradeReview) ---
    aggregated_lesson_labels: list[str] = Field(default_factory=list)
    top_lesson_label: str | None = None

    # --- reconciliation ---
    pnl_reconciliation_drift: Decimal | None = None

    @field_validator("aggregated_lesson_labels")
    @classmethod
    def _validate_taxonomy_membership(cls, value: list[str]) -> list[str]:
        return _validate_lesson_labels(value)

    @model_validator(mode="after")
    def _validate_count_partition(self) -> DailyMetrics:
        partition_sum = (
            self.win_count
            + self.loss_count
            + self.breakeven_count
            + self.invalidated_count
            + self.cancelled_count
        )
        if partition_sum != self.trade_count:
            raise ValueError(
                "DailyMetrics outcome counts must partition trade_count; "
                f"got partition={partition_sum} vs trade_count={self.trade_count}"
            )
        return self


# ---------------------------------------------------------------------------
# DailyReviewReport (spec §5.3)
# ---------------------------------------------------------------------------


class DailyReviewReport(BaseModel):
    """Engine output — frozen v1 contract entity (CCR-0014 pending)."""

    model_config = ConfigDict(
        frozen=True, extra="forbid", validate_assignment=True
    )

    # --- identification ---
    id: UUID = Field(default_factory=uuid4)
    target_date: date
    reviewed_at: datetime
    correlation_id: UUID

    # --- engine-computed ---
    trade_count: int = Field(ge=0)
    win_count: int = Field(ge=0)
    loss_count: int = Field(ge=0)
    breakeven_count: int = Field(default=0, ge=0)
    invalidated_count: int = Field(default=0, ge=0)
    cancelled_count: int = Field(default=0, ge=0)
    win_rate: Decimal | None = None
    daily_pnl: Decimal
    daily_bias_accuracy: BiasAccuracy
    bias_direction_planned: BiasDirection
    bias_direction_realized: BiasDirection
    primary_dol_hit: bool | None = None
    dol_targets_achievement: dict[str, bool] = Field(default_factory=dict)
    matched_daily_profile: ExpectedDayType | None = None
    matched_weekday_behavior: str = ""
    session_pnl_breakdown: dict[str, Decimal] = Field(default_factory=dict)
    entry_model_breakdown: dict[str, dict[str, Decimal]] = Field(default_factory=dict)
    pnl_reconciliation_drift: Decimal | None = None

    # --- LLM-produced ---
    matched_expected_profile: bool | None = None
    repeated_error_scenarios: list[str] = Field(default_factory=list)
    next_day_focus: str = ""
    key_observations: list[str] = Field(default_factory=list)
    aggregated_lesson_labels: list[str] = Field(default_factory=list)

    # --- audit / observability ---
    engine_version: str = "v1"
    taxonomy_version: str = LESSON_LABEL_TAXONOMY_VERSION
    llm_provider: str | None = None
    llm_model_tier: str = "daily_review"
    llm_response_cache_hit: bool = False
    warnings: list[str] = Field(default_factory=list)

    # --- weekly accumulator ---
    weekly_tracking_delta: WeeklyTrackingDelta

    @field_validator("reviewed_at")
    @classmethod
    def _require_aware_reviewed_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("reviewed_at must be timezone-aware")
        return value

    @field_validator("aggregated_lesson_labels")
    @classmethod
    def _validate_taxonomy_membership(cls, value: list[str]) -> list[str]:
        return _validate_lesson_labels(value)

    @model_validator(mode="after")
    def _validate_count_partition(self) -> DailyReviewReport:
        partition_sum = (
            self.win_count
            + self.loss_count
            + self.breakeven_count
            + self.invalidated_count
            + self.cancelled_count
        )
        if partition_sum != self.trade_count:
            raise ValueError(
                "DailyReviewReport outcome counts must partition trade_count; "
                f"got partition={partition_sum} vs trade_count={self.trade_count}"
            )
        return self


# ---------------------------------------------------------------------------
# LLM response shapes (parsed from the prompt JSON output)
# ---------------------------------------------------------------------------


class PostTradeLLMReflection(BaseModel):
    """Strict shape of the LLM's JSON response for post-trade review step 4."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    reflection_highlights: list[str] = Field(default_factory=list, max_length=5)
    reflection_errors: list[str] = Field(default_factory=list, max_length=5)
    reflection_improvements: list[str] = Field(default_factory=list, max_length=5)
    lesson_labels: list[str] = Field(default_factory=list, max_length=8)
    harness_label: str | None = Field(default=None, max_length=200)

    @field_validator("lesson_labels")
    @classmethod
    def _validate_taxonomy_membership(cls, value: list[str]) -> list[str]:
        return _validate_lesson_labels(value)


class DailyLLMObservations(BaseModel):
    """Strict shape of the LLM's JSON response for daily review step 5."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    matched_expected_profile: bool | None = None
    repeated_error_scenarios: list[str] = Field(default_factory=list, max_length=5)
    next_day_focus: str = ""
    key_observations: list[str] = Field(default_factory=list, max_length=7)
    aggregated_lesson_labels: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("aggregated_lesson_labels")
    @classmethod
    def _validate_taxonomy_membership(cls, value: list[str]) -> list[str]:
        return _validate_lesson_labels(value)


__all__ = [
    "LESSON_LABEL_TAXONOMY_V1",
    "LESSON_LABEL_TAXONOMY_VERSION",
    "BiasAccuracy",
    "BiasAlignmentExPost",
    "ChecklistOutcome",
    "DailyLLMObservations",
    "DailyMetrics",
    "DailyReviewChain",
    "DailyReviewReport",
    "PostTradeLLMReflection",
    "PostTradeMetrics",
    "PostTradeReviewChain",
    "PostTradeReviewReport",
    "TradeOutcome",
    "WeeklyTrackingDelta",
]
