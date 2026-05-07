"""``llm_call_log`` repo.

Per ``docs/m2/storage_layer_contract.md`` §3.3 + §10.2 +
``docs/m2/llm_provider_contract.md`` §7.

Persists LLM call telemetry. Per the storage spec ``error_message`` MUST
NOT carry api keys / Redis URL secrets — callers should redact before
constructing ``LLMCallLogEntry`` (or use
``ict_trader.storage.types.redact_secret_substrings`` for the standard
substring scrub).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ict_trader.storage.models.llm_call_log import LLMCallLogORM
from ict_trader.storage.types import LLMCallLogEntry, ensure_utc_aware


class LLMCallLogRepo:
    """Append-only ``llm_call_log`` repo."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append(self, log_event: LLMCallLogEntry) -> None:
        """Insert one log entry."""

        row = LLMCallLogORM(**self._entry_to_row(log_event))
        self._session.add(row)
        await self._session.flush()

    async def fetch_by_provider(
        self,
        provider: str,
        *,
        since: datetime,
        limit: int = 100,
    ) -> list[LLMCallLogEntry]:
        """Return entries for one provider with ``recorded_at >= since`` (newest first)."""

        if limit <= 0:
            return []
        stmt = (
            select(LLMCallLogORM)
            .where(
                LLMCallLogORM.provider == provider,
                LLMCallLogORM.recorded_at >= since,
            )
            .order_by(LLMCallLogORM.recorded_at.desc())
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return [self._row_to_entry(row) for row in result.scalars().all()]

    @staticmethod
    def _entry_to_row(entry: LLMCallLogEntry) -> dict[str, Any]:
        return {
            "id": entry.id,
            "event": entry.event,
            "provider": entry.provider,
            "model": entry.model,
            "model_tier": entry.model_tier,
            "tier_short": entry.tier_short,
            "input_tokens": entry.input_tokens,
            "output_tokens": entry.output_tokens,
            "prompt_cache_hit": entry.prompt_cache_hit,
            "response_cache_hit": entry.response_cache_hit,
            "latency_ms": entry.latency_ms,
            "attempt": entry.attempt,
            "fallback_index": entry.fallback_index,
            "error_class": entry.error_class,
            "error_message": entry.error_message,
            "correlation_id": entry.correlation_id,
            "message_id": entry.message_id,
            "cost_usd": entry.cost_usd,
            "recorded_at": entry.recorded_at,
        }

    @staticmethod
    def _row_to_entry(row: LLMCallLogORM) -> LLMCallLogEntry:
        return LLMCallLogEntry(
            id=row.id,
            event=row.event,
            provider=row.provider,
            model=row.model,
            model_tier=row.model_tier,
            tier_short=row.tier_short,
            input_tokens=row.input_tokens,
            output_tokens=row.output_tokens,
            prompt_cache_hit=row.prompt_cache_hit,
            response_cache_hit=row.response_cache_hit,
            latency_ms=row.latency_ms,
            attempt=row.attempt,
            fallback_index=row.fallback_index,
            error_class=row.error_class,
            error_message=row.error_message,
            correlation_id=row.correlation_id,
            message_id=row.message_id,
            cost_usd=row.cost_usd,
            recorded_at=ensure_utc_aware(row.recorded_at),
        )


__all__ = ["LLMCallLogRepo"]
