"""M1 risk decision contract models."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RiskDecisionStatus(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_REVIEW = "needs_review"


class RiskDecision(BaseModel):
    """Risk gate result for one ``TradeCandidate``."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    candidate_id: UUID
    status: RiskDecisionStatus
    decided_at: datetime
    rejection_reasons: list[str] = Field(default_factory=list)
    account_risk_pct: Decimal | None = None
    position_size: Decimal | None = None
    max_loss_amount: Decimal | None = None
    notes: list[str] = Field(default_factory=list)

    @field_validator("decided_at")
    @classmethod
    def _require_aware_decided_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("decided_at must be timezone-aware")
        return value

    @model_validator(mode="after")
    def _validate_status_payload(self) -> RiskDecision:
        if self.status == RiskDecisionStatus.APPROVED:
            if self.rejection_reasons:
                raise ValueError("approved RiskDecision cannot include rejection reasons")
            if self.position_size is None or self.position_size <= 0:
                raise ValueError("approved RiskDecision requires positive position_size")
            if self.account_risk_pct is None or self.account_risk_pct <= 0:
                raise ValueError("approved RiskDecision requires positive account_risk_pct")
        return self


__all__ = ["RiskDecision", "RiskDecisionStatus"]
