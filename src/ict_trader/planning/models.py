"""M1 planning contract models."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..entry_engine.models import SetupModel
from ..market_structure.models import Direction, EntityRef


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


class MarketNarrative(BaseModel):
    """Structured narrative input for a future plan builder."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    snapshot_id: UUID
    generated_at: datetime
    directional_bias: Direction
    draw_on_liquidity: EntityRef | Decimal | None = None
    confidence: float
    weekly_profile: str | None = None
    daily_profile: str | None = None
    session_state: str | None = None
    market_regime: str | None = None
    reasoning: str = ""
    invalidation_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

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


__all__ = ["MarketNarrative", "RiskBudget", "TradingPlan"]
