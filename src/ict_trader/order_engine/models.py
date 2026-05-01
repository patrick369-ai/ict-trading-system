"""M1 order intent contract models."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderType(StrEnum):
    LIMIT = "limit"
    MARKET = "market"
    STOP_LIMIT = "stop_limit"


class OrderIntentStatus(StrEnum):
    DRAFT = "draft"
    READY = "ready"
    SUBMITTED = "submitted"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class OrderIntent(BaseModel):
    """Internal order plan; not a broker order."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    candidate_id: UUID
    risk_decision_id: UUID
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: Decimal
    entry_price: Decimal
    stop_price: Decimal
    target_prices: list[Decimal] = Field(default_factory=list)
    time_in_force: str
    status: OrderIntentStatus
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def _require_aware_created_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        return value

    @model_validator(mode="after")
    def _validate_ready_payload(self) -> OrderIntent:
        if self.status in (OrderIntentStatus.READY, OrderIntentStatus.SUBMITTED):
            if self.quantity <= 0:
                raise ValueError("ready/submitted OrderIntent requires positive quantity")
            if not self.target_prices:
                raise ValueError("ready/submitted OrderIntent requires target_prices")
        return self


__all__ = ["OrderIntent", "OrderIntentStatus", "OrderSide", "OrderType"]
