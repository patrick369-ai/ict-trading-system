"""M1 planning contract models."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..core import SetupModel
from ..market_structure.models import Direction, EntityRef


class WeeklyProfile(StrEnum):
    """Contract-facing weekly profile variants allowed into plan building."""

    UNKNOWN = "unknown"
    I_CLASSIC_TUESDAY_LOW = "I_CLASSIC_TUESDAY_LOW"
    II_CLASSIC_TUESDAY_HIGH = "II_CLASSIC_TUESDAY_HIGH"
    III_WEDNESDAY_LOW = "III_WEDNESDAY_LOW"
    IV_WEDNESDAY_HIGH = "IV_WEDNESDAY_HIGH"
    V_CONSOLIDATION_THU_BULLISH_REVERSAL = "V_CONSOLIDATION_THU_BULLISH_REVERSAL"
    VI_CONSOLIDATION_THU_BEARISH_REVERSAL = "VI_CONSOLIDATION_THU_BEARISH_REVERSAL"
    VII_CONSOLIDATION_MIDWEEK_RALLY = "VII_CONSOLIDATION_MIDWEEK_RALLY"
    VIII_CONSOLIDATION_MIDWEEK_DECLINE = "VIII_CONSOLIDATION_MIDWEEK_DECLINE"
    IX_SEEK_AND_DESTROY_BULLISH_FRIDAY = "IX_SEEK_AND_DESTROY_BULLISH_FRIDAY"
    X_SEEK_AND_DESTROY_BEARISH_FRIDAY = "X_SEEK_AND_DESTROY_BEARISH_FRIDAY"
    XI_WEDNESDAY_WEEKLY_BULLISH_REVERSAL = "XI_WEDNESDAY_WEEKLY_BULLISH_REVERSAL"
    XII_WEDNESDAY_WEEKLY_BEARISH_REVERSAL = "XII_WEDNESDAY_WEEKLY_BEARISH_REVERSAL"

    @classmethod
    def _missing_(cls, value: object) -> WeeklyProfile | None:
        # Case-insensitive lookup so LLM outputs like "UNKNOWN" / "unknown" /
        # "Unknown" all map onto the canonical members.  Missing → None so
        # Pydantic surfaces the standard ValidationError and the daily-bias
        # fail-safe fallback (Decision #21) kicks in instead of NEUTRAL bias
        # being blocked by an upper-case enum mismatch.
        if not isinstance(value, str):
            return None
        target = value.strip().casefold()
        for member in cls:
            if member.value.casefold() == target:
                return member
        return None


class DailyProfile(StrEnum):
    """Contract-facing daily candle delivery profile variants."""

    UNKNOWN = "unknown"
    T1_TREND_BULLISH_OLHC = "T1_TREND_BULLISH_OLHC"
    T2_TREND_BEARISH_OHLC = "T2_TREND_BEARISH_OHLC"
    T3_NY_REVERSAL_BULLISH = "T3_NY_REVERSAL_BULLISH"
    T4_NY_REVERSAL_BEARISH = "T4_NY_REVERSAL_BEARISH"
    T5_NY_MANIPULATION_BULLISH = "T5_NY_MANIPULATION_BULLISH"
    T6_NY_MANIPULATION_BEARISH = "T6_NY_MANIPULATION_BEARISH"
    T7_RANGE_OR_INSIDE_DAY = "T7_RANGE_OR_INSIDE_DAY"
    T8_REVERSAL_DAY_MIDDAY_PIVOT = "T8_REVERSAL_DAY_MIDDAY_PIVOT"

    @classmethod
    def _missing_(cls, value: object) -> DailyProfile | None:
        # Case-insensitive matching — DeepSeek frequently emits "UNKNOWN"
        # while the canonical member is "unknown"; the existing fail-safe
        # fallback was OK but blocked every NEUTRAL-day bias from carrying
        # an actual day-type label.  Other day-type values are upper-case
        # already so this only changes behaviour for the mismatched case.
        if not isinstance(value, str):
            return None
        target = value.strip().casefold()
        for member in cls:
            if member.value.casefold() == target:
                return member
        return None


class SessionPermission(StrEnum):
    """Whether a structured session state permits new setup confirmation."""

    ALLOWED = "allowed"
    BLOCKED = "blocked"
    INACTIVE = "inactive"


class SessionState(BaseModel):
    """Contract-facing session state emitted by narrative/session analysis."""

    model_config = ConfigDict(frozen=True)

    session: str
    permission: SessionPermission
    direction: Direction | None = None
    reason: str = ""
    no_trade_reasons: list[str] = Field(default_factory=list)

    @field_validator("session")
    @classmethod
    def _validate_session(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("SessionState.session must be non-empty")
        return value


class MarketRegime(StrEnum):
    """System-level market environment label consumed by plan building."""

    UNKNOWN = "unknown"
    TRENDING = "trending"
    RANGING = "ranging"
    NEWS_DRIVEN = "news_driven"
    DELIVERY_TO_PREMIUM = "delivery_to_premium"
    DELIVERY_TO_DISCOUNT = "delivery_to_discount"
    NO_TRADE = "no_trade"


class TradingPlanBuildStatus(StrEnum):
    """Explicit acceptance state for a deterministic plan build."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"


class RiskBudget(BaseModel):
    """Account-level risk budget carried by a ``TradingPlan``."""

    model_config = ConfigDict(frozen=True)

    max_risk_pct_per_trade: Decimal
    max_daily_loss_pct: Decimal | None = None
    max_open_positions: int
    allow_new_positions: bool

    @field_validator("max_risk_pct_per_trade")
    @classmethod
    def _validate_trade_risk(cls, value: Decimal) -> Decimal:
        if value < 0:
            raise ValueError("max_risk_pct_per_trade must be >= 0")
        return value

    @field_validator("max_daily_loss_pct")
    @classmethod
    def _validate_daily_loss(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and value < 0:
            raise ValueError("max_daily_loss_pct must be >= 0")
        return value

    @field_validator("max_open_positions")
    @classmethod
    def _validate_max_open_positions(cls, value: int) -> int:
        if value < 0:
            raise ValueError("max_open_positions must be >= 0")
        return value


class DOLEntry(BaseModel):
    """One Draw-on-Liquidity stack entry from a contributing bias engine.

    Carried inside ``MarketNarrative.dol_hierarchy`` per CCR-0008 so
    downstream risk / setup can iterate the HTF→LTF target stack
    instead of only seeing the single ``MarketNarrative.draw_on_liquidity``
    primary. Shape locked by ``docs/m2/bias_layer_contract.md`` §17.1.
    """

    model_config = ConfigDict(frozen=True)

    source_engine: str
    target: EntityRef | Decimal
    confidence: float
    rank: int

    @field_validator("source_engine")
    @classmethod
    def _validate_source_engine(cls, value: str) -> str:
        if value not in {"weekly", "daily", "session", "intraday"}:
            raise ValueError(
                f"DOLEntry.source_engine must be one of "
                f"{{weekly, daily, session, intraday}}; got {value!r}"
            )
        return value

    @field_validator("confidence")
    @classmethod
    def _validate_confidence(cls, value: float) -> float:
        if not 0 <= value <= 1:
            raise ValueError("DOLEntry.confidence must be in [0, 1]")
        return value

    @field_validator("rank")
    @classmethod
    def _validate_rank(cls, value: int) -> int:
        if value < 0:
            raise ValueError("DOLEntry.rank must be >= 0")
        return value


class MarketNarrative(BaseModel):
    """Structured narrative input for the plan builder boundary."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    snapshot_id: UUID
    generated_at: datetime
    directional_bias: Direction
    draw_on_liquidity: EntityRef | Decimal | None = None
    confidence: float
    weekly_profile: WeeklyProfile | None = None
    daily_profile: DailyProfile | None = None
    session_state: SessionState | None = None
    market_regime: MarketRegime | None = None
    reasoning: str = ""
    invalidation_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    # --- CCR-0008 / CCR-0009 / CCR-0010 (Accepted 2026-05-06, INN-153) ---
    dol_hierarchy: list[DOLEntry] = Field(default_factory=list)
    evidence: list[EntityRef] = Field(default_factory=list)
    aggregator_warnings: list[str] = Field(default_factory=list)
    engine_versions: dict[str, str] = Field(default_factory=dict)
    aggregator_version: str = "v0"

    @field_validator("generated_at")
    @classmethod
    def _require_aware_generated_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("generated_at must be timezone-aware")
        return value

    @field_validator("confidence")
    @classmethod
    def _validate_confidence(cls, value: float) -> float:
        if not 0 <= value <= 1:
            raise ValueError("confidence must be in [0, 1]")
        return value

    @field_validator("aggregator_version")
    @classmethod
    def _validate_aggregator_version(cls, value: str) -> str:
        if not value:
            raise ValueError("aggregator_version must be non-empty")
        return value


class ProfileNarrativeInput(BaseModel):
    """Explicit local inputs for deterministic ``MarketNarrative`` creation."""

    model_config = ConfigDict(frozen=True)

    generated_at: datetime | None = None
    directional_bias: Direction | None = None
    draw_on_liquidity: EntityRef | Decimal | None = None
    confidence: float = 1.0
    weekly_profile: WeeklyProfile | None = None
    daily_profile: DailyProfile | None = None
    session_state: SessionState | None = None
    market_regime: MarketRegime | None = None
    reasoning: str = ""
    invalidation_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @field_validator("generated_at")
    @classmethod
    def _require_aware_generated_at(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("generated_at must be timezone-aware")
        return value

    @field_validator("confidence")
    @classmethod
    def _validate_confidence(cls, value: float) -> float:
        if not 0 <= value <= 1:
            raise ValueError("confidence must be in [0, 1]")
        return value


class TradingPlan(BaseModel):
    """Executable plan contract consumed by setup and entry flow."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    trading_date: date
    narrative_id: UUID | None = None
    allowed_directions: list[Direction] = Field(default_factory=list)
    allowed_setups: list[SetupModel] = Field(default_factory=list)
    allowed_sessions: list[str] = Field(default_factory=list)
    draw_on_liquidity: EntityRef | Decimal | None = None
    no_trade_conditions: list[str] = Field(default_factory=list)
    risk_budget: RiskBudget
    invalidation_rules: list[str] = Field(default_factory=list)
    created_at: datetime

    @field_validator("allowed_directions")
    @classmethod
    def _disallow_neutral_direction(cls, value: list[Direction]) -> list[Direction]:
        if any(direction == Direction.NEUTRAL for direction in value):
            raise ValueError("TradingPlan.allowed_directions cannot include neutral")
        return value

    @field_validator("created_at")
    @classmethod
    def _require_aware_created_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        return value


class TradingPlanBuildResult(BaseModel):
    """Fail-closed result of converting structured narrative/profile input."""

    model_config = ConfigDict(frozen=True)

    status: TradingPlanBuildStatus | None = None
    narrative: MarketNarrative | None = None
    plan: TradingPlan | None = None
    rejection_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_result(self) -> TradingPlanBuildResult:
        expected_status = (
            TradingPlanBuildStatus.ACCEPTED
            if self.plan is not None
            else TradingPlanBuildStatus.REJECTED
        )
        if self.status is None:
            object.__setattr__(self, "status", expected_status)
        elif self.status != expected_status:
            raise ValueError(
                "TradingPlanBuildResult.status must match whether plan is present"
            )
        if self.plan is None and not self.rejection_reasons:
            raise ValueError("rejected TradingPlanBuildResult requires rejection_reasons")
        if self.plan is not None and self.rejection_reasons:
            raise ValueError("created TradingPlanBuildResult cannot carry rejection_reasons")
        return self

    @property
    def accepted(self) -> bool:
        return self.status == TradingPlanBuildStatus.ACCEPTED

    @property
    def rejected(self) -> bool:
        return self.status == TradingPlanBuildStatus.REJECTED


__all__ = [
    "DOLEntry",
    "DailyProfile",
    "MarketNarrative",
    "MarketRegime",
    "ProfileNarrativeInput",
    "RiskBudget",
    "SessionPermission",
    "SessionState",
    "TradingPlan",
    "TradingPlanBuildResult",
    "TradingPlanBuildStatus",
    "WeeklyProfile",
]
