"""M1 market state snapshot contract models."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..data_pipeline.models import Candle, Timeframe
from ..market_structure.models import Direction, EntityRef, MarketStructureEvent


class TimeframeState(BaseModel):
    """Structure summary for one timeframe."""

    model_config = ConfigDict(frozen=True)

    timeframe: Timeframe
    last_closed_candle_at: datetime
    orderflow_direction: Direction | None = None
    last_mss: EntityRef | None = None
    last_bos: EntityRef | None = None
    active_displacement: EntityRef | None = None
    active_pda_refs: list[EntityRef] = Field(default_factory=list)
    active_liquidity_refs: list[EntityRef] = Field(default_factory=list)

    @field_validator("last_closed_candle_at")
    @classmethod
    def _require_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("last_closed_candle_at must be timezone-aware")
        return value


class LiquidityMap(BaseModel):
    """Snapshot-visible liquidity references."""

    model_config = ConfigDict(frozen=True)

    nearest_bsl: EntityRef | None = None
    nearest_ssl: EntityRef | None = None
    draw_candidates: list[EntityRef] = Field(default_factory=list)
    recently_swept: list[EntityRef] = Field(default_factory=list)


class StructureMap(BaseModel):
    """Snapshot-visible structure and PDA references."""

    model_config = ConfigDict(frozen=True)

    primary_timeframe: Timeframe
    current_direction: Direction | None = None
    last_shift: EntityRef | None = None
    last_continuation: EntityRef | None = None
    active_breakers: list[EntityRef] = Field(default_factory=list)
    active_fvgs: list[EntityRef] = Field(default_factory=list)
    active_order_blocks: list[EntityRef] = Field(default_factory=list)


class MarketStateSnapshot(BaseModel):
    """Single contract entry point for setup, flow and replay consumers."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    as_of: datetime
    base_timeframe: Timeframe
    data_watermark: datetime
    latest_price: Decimal | None = None
    timeframe_states: dict[Timeframe, TimeframeState] = Field(default_factory=dict)
    active_events: list[MarketStructureEvent] = Field(default_factory=list)
    recent_events: list[MarketStructureEvent] = Field(default_factory=list)
    liquidity_map: LiquidityMap = Field(default_factory=LiquidityMap)
    structure_map: StructureMap
    recent_candles: dict[Timeframe, list[Candle]] = Field(default_factory=dict)
    build_warnings: list[str] = Field(default_factory=list)

    @field_validator("as_of", "data_watermark")
    @classmethod
    def _require_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("snapshot datetime fields must be timezone-aware")
        return value

    def event_index(self) -> dict[EntityRef, MarketStructureEvent]:
        return {event.ref: event for event in [*self.active_events, *self.recent_events]}

    def resolve_ref(self, ref: EntityRef) -> MarketStructureEvent | None:
        return self.event_index().get(ref)


__all__ = [
    "LiquidityMap",
    "MarketStateSnapshot",
    "StructureMap",
    "TimeframeState",
]
