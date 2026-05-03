"""M1 execution report contract models."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..market_structure.models import EntityRef
from ..order_engine.models import OrderSide

_BROKER_ADAPTER_EVIDENCE_CONTEXT = "broker_adapter"


class ExecutionReportStatus(StrEnum):
    ACCEPTED = "accepted"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"


class ExecutionSource(StrEnum):
    REPLAY = "replay"
    PAPER_SIM = "paper_sim"
    BROKER = "broker"


class ExecutionReport(BaseModel):
    """Contract-facing report from replay, paper-sim, or future broker execution."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    order_intent_id: UUID
    symbol: str
    side: OrderSide
    status: ExecutionReportStatus
    source: ExecutionSource
    reported_at: datetime
    filled_at: datetime | None = None
    filled_quantity: Decimal | None = None
    avg_fill_price: Decimal | None = None
    fees: Decimal | None = None
    slippage: Decimal | None = None
    rejection_reasons: list[str] = Field(default_factory=list)
    raw_ref: EntityRef | None = None

    @field_validator("reported_at", "filled_at")
    @classmethod
    def _require_aware_utc_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("ExecutionReport datetime fields must be timezone-aware")
        if value.utcoffset() != timedelta(0):
            raise ValueError("ExecutionReport datetime fields must be UTC")
        return value

    @field_validator("fees", "slippage")
    @classmethod
    def _require_non_negative_decimal(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and value < 0:
            raise ValueError("ExecutionReport fees/slippage cannot be negative")
        return value

    @model_validator(mode="after")
    def _validate_status_payload(self) -> ExecutionReport:
        has_fill = self.status in {
            ExecutionReportStatus.FILLED,
            ExecutionReportStatus.PARTIALLY_FILLED,
        }

        if has_fill:
            if self.filled_at is None:
                raise ValueError(f"{self.status.value} ExecutionReport requires filled_at")
            if self.filled_at > self.reported_at:
                raise ValueError("ExecutionReport.filled_at cannot be after reported_at")
            if self.filled_quantity is None or self.filled_quantity <= 0:
                raise ValueError(
                    f"{self.status.value} ExecutionReport requires positive filled_quantity"
                )
            if self.avg_fill_price is None:
                raise ValueError(f"{self.status.value} ExecutionReport requires avg_fill_price")
        else:
            if self.filled_at is not None:
                raise ValueError(f"{self.status.value} ExecutionReport cannot include filled_at")
            if self.filled_quantity is not None:
                raise ValueError(
                    f"{self.status.value} ExecutionReport cannot include filled_quantity"
                )
            if self.avg_fill_price is not None:
                raise ValueError(
                    f"{self.status.value} ExecutionReport cannot include avg_fill_price"
                )
            if self.fees is not None:
                raise ValueError(f"{self.status.value} ExecutionReport cannot include fees")
            if self.slippage is not None:
                raise ValueError(f"{self.status.value} ExecutionReport cannot include slippage")

        if self.status == ExecutionReportStatus.REJECTED and not self.rejection_reasons:
            raise ValueError("rejected ExecutionReport requires rejection_reasons")

        if self.source == ExecutionSource.BROKER:
            if self.raw_ref is None:
                raise ValueError("broker ExecutionReport requires raw_ref")
            if self.raw_ref.context != _BROKER_ADAPTER_EVIDENCE_CONTEXT:
                raise ValueError(
                    "broker ExecutionReport raw_ref must use broker_adapter context"
                )

        if self.raw_ref is not None and self.source in {
            ExecutionSource.REPLAY,
            ExecutionSource.PAPER_SIM,
        }:
            if self.raw_ref.context == "broker":
                raise ValueError("replay/paper_sim ExecutionReport raw_ref cannot be broker")

        return self

    @property
    def ref(self) -> EntityRef:
        return EntityRef(kind="execution_report", id=self.id, context="execution")


__all__ = ["ExecutionReport", "ExecutionReportStatus", "ExecutionSource"]
