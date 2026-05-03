"""Adapter-local fake broker evidence for M1 projection gates.

These models are intentionally adapter-local. M1 core consumers must only see
their ``EntityRef`` through ``ExecutionReport.raw_ref``.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ...market_structure.models import EntityRef
from .models import OrderSide


class FakeBrokerEvidenceKind(StrEnum):
    BROKER_SUBMISSION = "broker_submission"
    BROKER_ORDER = "broker_order"
    BROKER_ORDER_EVENT = "broker_order_event"
    BROKER_FILL = "broker_fill"
    BROKER_REJECTION = "broker_rejection"


class FakeBrokerEvidenceStatus(StrEnum):
    COMMAND_REQUESTED = "command_requested"
    COMMAND_ACCEPTED = "command_accepted"
    COMMAND_REJECTED = "command_rejected"
    ADAPTER_REJECTED = "adapter_rejected"
    BROKER_REJECTED = "broker_rejected"
    SUBMISSION_ACCEPTED = "submission_accepted"
    ORDER_CONFIRMED = "order_confirmed"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    AMBIGUOUS = "ambiguous"


class FakeBrokerEvidence(BaseModel):
    """Local broker adapter evidence used only by fake projection tests."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    kind: FakeBrokerEvidenceKind
    order_intent_id: UUID
    symbol: str
    side: OrderSide
    status: FakeBrokerEvidenceStatus
    observed_at: datetime
    filled_at: datetime | None = None
    cumulative_filled_quantity: Decimal | None = None
    avg_fill_price: Decimal | None = None
    fees: Decimal | None = None
    slippage: Decimal | None = None
    status_reasons: list[str] = Field(default_factory=list)

    # Adapter-private diagnostics deliberately stay outside M1 contracts. Tests
    # use them as leak sentinels.
    private_native_order_id: str | None = None
    private_account_id: str | None = None
    private_dom_text: str | None = None
    private_raw_payload: dict[str, Any] | None = None
    private_adapter_state: str | None = None

    @field_validator("observed_at", "filled_at")
    @classmethod
    def _require_aware_utc_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("FakeBrokerEvidence datetime fields must be timezone-aware")
        if value.utcoffset() != timedelta(0):
            raise ValueError("FakeBrokerEvidence datetime fields must be UTC")
        return value

    @field_validator("fees", "slippage")
    @classmethod
    def _require_non_negative_decimal(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and value < 0:
            raise ValueError("FakeBrokerEvidence fees/slippage cannot be negative")
        return value

    @model_validator(mode="after")
    def _validate_status_payload(self) -> FakeBrokerEvidence:
        has_fill = self.status in {
            FakeBrokerEvidenceStatus.FILLED,
            FakeBrokerEvidenceStatus.PARTIALLY_FILLED,
        }
        if has_fill:
            if self.filled_at is None:
                raise ValueError(f"{self.status.value} evidence requires filled_at")
            if self.filled_at > self.observed_at:
                raise ValueError("FakeBrokerEvidence.filled_at cannot be after observed_at")
            if self.cumulative_filled_quantity is None or self.cumulative_filled_quantity <= 0:
                raise ValueError(
                    f"{self.status.value} evidence requires positive cumulative fill quantity"
                )
            if self.avg_fill_price is None:
                raise ValueError(f"{self.status.value} evidence requires avg_fill_price")
        else:
            if self.filled_at is not None:
                raise ValueError(f"{self.status.value} evidence cannot include filled_at")
            if self.cumulative_filled_quantity is not None:
                raise ValueError(
                    f"{self.status.value} evidence cannot include cumulative fill quantity"
                )
            if self.avg_fill_price is not None:
                raise ValueError(f"{self.status.value} evidence cannot include avg_fill_price")
            if self.fees is not None:
                raise ValueError(f"{self.status.value} evidence cannot include fees")
            if self.slippage is not None:
                raise ValueError(f"{self.status.value} evidence cannot include slippage")

        if self.status in {
            FakeBrokerEvidenceStatus.COMMAND_REJECTED,
            FakeBrokerEvidenceStatus.ADAPTER_REJECTED,
            FakeBrokerEvidenceStatus.BROKER_REJECTED,
            FakeBrokerEvidenceStatus.AMBIGUOUS,
        } and not self.status_reasons:
            raise ValueError(f"{self.status.value} evidence requires status_reasons")

        return self

    @property
    def ref(self) -> EntityRef:
        return EntityRef(kind=self.kind.value, id=self.id, context="broker_adapter")


__all__ = [
    "FakeBrokerEvidence",
    "FakeBrokerEvidenceKind",
    "FakeBrokerEvidenceStatus",
]
