"""``LLMCallLogRepo`` PG-specific integration.

Per ``docs/m2/storage_layer_contract.md`` §7.2 + §10.2 acceptance.

Covers:

- Round-trip through real PG (TIMESTAMPTZ + nullable BOOLEAN).
- ``fetch_by_provider`` ordering on real PG.
- Spec §10.2 acceptance: ``error_message`` MUST NOT carry api keys —
  ``redact_secret_substrings`` round-trip preserves redaction.
- Provider isolation under composite-index path.
- Default columns (``response_cache_hit=false`` / ``attempt=1`` /
  ``fallback_index=0``) materialize correctly when omitted by caller.
"""

from __future__ import annotations

import datetime as dt
from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from ict_trader.storage.repositories import LLMCallLogRepo
from ict_trader.storage.types import LLMCallLogEntry, redact_secret_substrings

pytestmark = pytest.mark.requires_timescaledb


@pytest.mark.asyncio
async def test_full_payload_round_trip(pg_session: object) -> None:
    session = cast(AsyncSession, pg_session)
    repo = LLMCallLogRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    entry = LLMCallLogEntry(
        event="llm.call",
        provider="anthropic",
        model="claude-opus-4-7",
        model_tier="weekly_bias",
        tier_short="opus",
        input_tokens=1000,
        output_tokens=200,
        prompt_cache_hit=True,
        response_cache_hit=False,
        latency_ms=1234,
        attempt=2,
        fallback_index=1,
        error_class=None,
        error_message=None,
        correlation_id=uuid4(),
        recorded_at=base,
    )

    await repo.append(entry)
    await session.commit()

    fetched = await repo.fetch_by_provider("anthropic", since=base)
    assert len(fetched) == 1
    assert fetched[0] == entry


@pytest.mark.asyncio
async def test_error_message_does_not_persist_api_key_in_pg(
    pg_session: object,
) -> None:
    """spec §10.2 acceptance: redacted error message stays redacted in PG."""

    session = cast(AsyncSession, pg_session)
    repo = LLMCallLogRepo(session)
    api_key = "sk-ant-DO-NOT-LEAK-1234567890"
    raw = f"401 Unauthorized invalid api key bearer={api_key}"
    redacted = redact_secret_substrings(raw, [api_key])
    assert redacted is not None and api_key not in redacted

    entry = LLMCallLogEntry(
        event="llm.call_failed",
        provider="anthropic",
        model="claude-opus-4-7",
        model_tier="weekly_bias",
        tier_short="opus",
        attempt=1,
        fallback_index=0,
        error_class="LLMClientError",
        error_message=redacted,
        correlation_id=uuid4(),
        recorded_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
    )

    await repo.append(entry)
    await session.commit()

    fetched = await repo.fetch_by_provider(
        "anthropic",
        since=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
    )
    assert len(fetched) == 1
    assert fetched[0].error_message is not None
    assert api_key not in fetched[0].error_message
    assert "***REDACTED***" in fetched[0].error_message


@pytest.mark.asyncio
async def test_fetch_by_provider_orders_newest_first(
    pg_session: object,
) -> None:
    session = cast(AsyncSession, pg_session)
    repo = LLMCallLogRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    for i in range(3):
        await repo.append(
            LLMCallLogEntry(
                event="llm.call",
                provider="anthropic",
                model="claude-haiku-4-5",
                model_tier="micro",
                tier_short="haiku",
                recorded_at=base + dt.timedelta(seconds=i),
            ),
        )
    await session.commit()

    recent = await repo.fetch_by_provider("anthropic", since=base, limit=2)
    assert len(recent) == 2
    assert recent[0].recorded_at == base + dt.timedelta(seconds=2)
    assert recent[1].recorded_at == base + dt.timedelta(seconds=1)


@pytest.mark.asyncio
async def test_fetch_by_provider_isolates_other_providers(
    pg_session: object,
) -> None:
    session = cast(AsyncSession, pg_session)
    repo = LLMCallLogRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    for provider in ("anthropic", "google", "deepseek"):
        await repo.append(
            LLMCallLogEntry(
                event="llm.call",
                provider=provider,
                model=f"{provider}-model",
                model_tier="daily_bias",
                tier_short="sonnet",
                recorded_at=base,
            ),
        )
    await session.commit()

    only_google = await repo.fetch_by_provider("google", since=base)
    assert [e.provider for e in only_google] == ["google"]


@pytest.mark.asyncio
async def test_default_columns_materialize_in_pg(pg_session: object) -> None:
    session = cast(AsyncSession, pg_session)
    repo = LLMCallLogRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    entry = LLMCallLogEntry(
        event="llm.call",
        provider="anthropic",
        model="claude-opus-4-7",
        model_tier="weekly_bias",
        tier_short="opus",
        recorded_at=base,
    )
    await repo.append(entry)
    await session.commit()

    fetched = await repo.fetch_by_provider("anthropic", since=base)
    assert len(fetched) == 1
    got = fetched[0]
    assert got.attempt == 1
    assert got.fallback_index == 0
    assert got.response_cache_hit is False
    assert got.prompt_cache_hit is None
    assert got.recorded_at == base
