"""``LLMCallLogRepo`` unit smoke (SQLite in-memory).

Per ``docs/m2/storage_layer_contract.md`` §7.1 + §10.2 acceptance.

Includes the api-key redaction assertion required by spec acceptance:
``LLMCallLogRepo.append(...)`` must not persist api keys, and the
``redact_secret_substrings`` helper exposed by ``storage.types`` is the
canonical scrub used by callers before constructing entries.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.storage.models import Base
from ict_trader.storage.repositories import LLMCallLogRepo
from ict_trader.storage.types import LLMCallLogEntry, redact_secret_substrings


@pytest_asyncio.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    try:
        async with factory() as sess:
            yield sess
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_append_and_fetch_round_trip(session: AsyncSession) -> None:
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
        recorded_at=base,
    )

    await repo.append(entry)
    await session.commit()

    fetched = await repo.fetch_by_provider("anthropic", since=base)
    assert len(fetched) == 1
    assert fetched[0] == entry


@pytest.mark.asyncio
async def test_fetch_by_provider_newest_first_with_limit(
    session: AsyncSession,
) -> None:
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
    session: AsyncSession,
) -> None:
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
    assert len(only_google) == 1
    assert only_google[0].provider == "google"


@pytest.mark.asyncio
async def test_error_event_does_not_persist_api_key(
    session: AsyncSession,
) -> None:
    """Spec §2.2 + §10.2 acceptance: ``error_message`` MUST NOT carry api keys.

    Callers redact via ``redact_secret_substrings`` before constructing
    the entry; this test confirms the round-trip preserves the redacted
    string verbatim (no accidental restoration on read).
    """

    repo = LLMCallLogRepo(session)
    api_key = "sk-ant-DO-NOT-LEAK-1234567890"
    raw_message = (
        f"401 Unauthorized: invalid Authorization header bearer={api_key}"
    )
    redacted = redact_secret_substrings(raw_message, [api_key])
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
async def test_defaults_round_trip(session: AsyncSession) -> None:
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
    assert fetched[0].attempt == 1
    assert fetched[0].fallback_index == 0
    assert fetched[0].response_cache_hit is False
    assert fetched[0].input_tokens is None
