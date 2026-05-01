"""M1 market structure contract models.

These models are the detector layer envelope consumed by market state and
trading flow. Legacy detectors can keep their private schemas, but their
observable output should project into ``MarketStructureEvent``.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TypeAlias
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..data_pipeline.models import Timeframe


class Direction(StrEnum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"


class EventStatus(StrEnum):
    CANDIDATE = "candidate"
    CONFIRMED = "confirmed"
    INVALIDATED = "invalidated"
    CONSUMED = "consumed"


class EventFamily(StrEnum):
    STRUCTURE = "structure"
    PDA = "pda"
    LIQUIDITY = "liquidity"
    KEY_LEVEL = "key_level"


QualityFlagValue: TypeAlias = bool | Decimal | str | None
QualityFlags: TypeAlias = dict[str, QualityFlagValue]


class EntityRef(BaseModel):
    """Stable reference to a contract-visible entity."""

    model_config = ConfigDict(frozen=True)

    kind: str
    id: UUID
    context: str


class PriceZone(BaseModel):
    """Non-zero price region; single-price levels should use ``price_level``."""

    model_config = ConfigDict(frozen=True)

    top: Decimal
    bottom: Decimal
    ce: Decimal | None = None

    @model_validator(mode="after")
    def _validate_bounds(self) -> PriceZone:
        if self.top <= self.bottom:
            raise ValueError(f"PriceZone top ({self.top}) must be > bottom ({self.bottom})")
        if self.ce is not None and not (self.bottom <= self.ce <= self.top):
            raise ValueError(
                f"PriceZone ce ({self.ce}) must be inside [{self.bottom}, {self.top}]"
            )
        return self


class MarketStructureEvent(BaseModel):
    """Detector layer event envelope defined by ``docs/m1/contracts.md``."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    family: EventFamily
    event_type: str
    direction: Direction | None = None
    status: EventStatus
    formed_at: datetime
    confirmed_at: datetime | None = None
    invalidated_at: datetime | None = None
    price_zone: PriceZone | None = None
    price_level: Decimal | None = None
    source_refs: list[EntityRef] = Field(default_factory=list)
    quality_flags: QualityFlags = Field(default_factory=dict)
    raw_ref: EntityRef | None = None

    @field_validator("formed_at", "confirmed_at", "invalidated_at")
    @classmethod
    def _require_aware_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("datetime fields must be timezone-aware")
        return value

    @model_validator(mode="after")
    def _validate_detector_direction(self) -> MarketStructureEvent:
        if self.direction == Direction.NEUTRAL:
            raise ValueError("detector events cannot use neutral direction")
        if self.invalidated_at is not None and self.status != EventStatus.INVALIDATED:
            raise ValueError("invalidated_at is only valid when status=invalidated")
        if self.price_zone is not None and self.price_level is not None:
            raise ValueError("use either price_zone or price_level, not both")
        return self

    @property
    def ref(self) -> EntityRef:
        return EntityRef(kind=self.event_type, id=self.id, context="market_structure")


__all__ = [
    "Direction",
    "EntityRef",
    "EventFamily",
    "EventStatus",
    "MarketStructureEvent",
    "PriceZone",
    "QualityFlagValue",
    "QualityFlags",
]
