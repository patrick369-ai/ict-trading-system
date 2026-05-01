"""M1 position and trade review contract models."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..market_structure.models import EntityRef


class PositionStatus(StrEnum):
    PLANNED = "planned"
    SUBMITTED = "submitted"
    OPEN = "open"
    PARTIAL = "partial"
    CLOSED = "closed"
    CANCELLED = "cancelled"
    INVALIDATED = "invalidated"


class PositionState(BaseModel):
    """Current replay/paper position state derived from an ``OrderIntent``."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    order_intent_id: UUID
    symbol: str
    status: PositionStatus
    opened_at: datetime | None = None
    closed_at: datetime | None = None
    avg_entry_price: Decimal | None = None
    realized_pnl: Decimal | None = None
    lifecycle_events: list[EntityRef] = Field(default_factory=list)

    @field_validator("opened_at", "closed_at")
    @classmethod
    def _require_aware_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("PositionState datetime fields must be timezone-aware")
        return value

    @model_validator(mode="after")
    def _validate_state_payload(self) -> PositionState:
        if self.status in {
            PositionStatus.OPEN,
            PositionStatus.PARTIAL,
            PositionStatus.CLOSED,
        }:
            if self.opened_at is None:
                raise ValueError(f"{self.status.value} PositionState requires opened_at")
            if self.avg_entry_price is None:
                raise ValueError(f"{self.status.value} PositionState requires avg_entry_price")

        if self.status == PositionStatus.CLOSED and self.closed_at is None:
            raise ValueError("closed PositionState requires closed_at")

        if self.status in {PositionStatus.OPEN, PositionStatus.PARTIAL} and self.closed_at:
            raise ValueError(f"{self.status.value} PositionState cannot include closed_at")

        if (
            self.opened_at is not None
            and self.closed_at is not None
            and self.closed_at < self.opened_at
        ):
            raise ValueError("PositionState.closed_at cannot be before opened_at")
        return self


class TradeReview(BaseModel):
    """Minimal review skeleton with full M1 traceability."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    position_state_id: UUID
    plan_id: UUID
    setup_decision_id: UUID
    candidate_id: UUID
    risk_decision_id: UUID
    order_intent_id: UUID
    reviewed_at: datetime
    plan_adherence: str
    setup_quality_notes: list[str] = Field(default_factory=list)
    execution_notes: list[str] = Field(default_factory=list)
    risk_notes: list[str] = Field(default_factory=list)
    lessons: list[str] = Field(default_factory=list)

    @field_validator("reviewed_at")
    @classmethod
    def _require_aware_reviewed_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("reviewed_at must be timezone-aware")
        return value

    @field_validator("plan_adherence")
    @classmethod
    def _require_plan_adherence_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("plan_adherence must be a non-empty string")
        return value


__all__ = ["PositionState", "PositionStatus", "TradeReview"]
