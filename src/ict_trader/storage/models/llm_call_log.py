"""``llm_call_log`` ORM model.

Schema spec: ``docs/m2/storage_layer_contract.md`` §2.2.

Persists ``llm_provider_contract.md`` §7 telemetry.

INN-193 (2026-05-07): added ``message_id`` (provider response id, raw
per-vendor — DeepSeek/Anthropic/Gemini do not normalize) and
``cost_usd`` (input_tokens × input_price + output_tokens × output_price
from ``config/llm_pricing.yaml``) so SD2 acceptance can directly query
real-LLM-call evidence per call.
"""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Index, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ict_trader.storage.models._compat import GUID
from ict_trader.storage.models.base import Base


class LLMCallLogORM(Base):
    __tablename__ = "llm_call_log"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)
    event: Mapped[str] = mapped_column(String, nullable=False)
    provider: Mapped[str] = mapped_column(String, nullable=False)
    model: Mapped[str] = mapped_column(String, nullable=False)
    model_tier: Mapped[str] = mapped_column(String, nullable=False)
    tier_short: Mapped[str] = mapped_column(String, nullable=False)

    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    prompt_cache_hit: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    response_cache_hit: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attempt: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    fallback_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    error_class: Mapped[str | None] = mapped_column(String, nullable=True)
    error_message: Mapped[str | None] = mapped_column(String, nullable=True)

    correlation_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)

    message_id: Mapped[str | None] = mapped_column(String, nullable=True)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)

    recorded_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_llm_call_log_provider_recorded_at", "provider", "recorded_at"),
        Index(
            "ix_llm_call_log_model_tier_recorded_at",
            "model_tier",
            "recorded_at",
        ),
        Index("ix_llm_call_log_correlation_id", "correlation_id"),
    )


__all__ = ["LLMCallLogORM"]
