"""INN-196 Bug 2 — ``LLMClient`` persists ``llm_call_log`` per call.

Daemon-mode 60s smoke landed real DeepSeek HTTP 200 responses but
``llm_call_log`` had 0 rows because the client only emitted structured logs
without writing anything to PG.  These tests cover the new
``call_log_writer`` injection point — successful + failed dispatches both
produce one ``LLMCallLogEntry``, and writer exceptions never crash the
caller.

All tests run offline — the LLM transport is stubbed.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.adapters.llm import LLMClient, LLMResponse
from ict_trader.adapters.llm.client import (
    _DEEPSEEK_MODEL_MAP,
    _ProviderEntry,
    _TransientLLMError,
)
from ict_trader.storage.models import Base
from ict_trader.storage.repositories import LLMCallLogRepo
from ict_trader.storage.types import LLMCallLogEntry
from tests.unit.adapters.llm.test_client_m2 import _make_config


def _entry_provider(
    *,
    name: str = "deepseek",
    text: str = "ok",
    input_tokens: int | None = 100,
    output_tokens: int | None = 200,
    fail_with: BaseException | None = None,
) -> _ProviderEntry:
    """Construct a deterministic _ProviderEntry that returns / raises on demand."""

    async def _call(
        *,
        system: str,
        user: str,
        model: str,
        timeout_seconds: int,
        prompt_cache: bool,
    ) -> LLMResponse:
        if fail_with is not None:
            raise fail_with
        return LLMResponse(
            text=text,
            model=model,
            provider=name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            message_id="chatcmpl-INN196",
        )

    return _ProviderEntry(
        name=name,
        call=_call,
        api_key="present",
        default_model=_DEEPSEEK_MODEL_MAP["sonnet"],
        tier_model_map=dict(_DEEPSEEK_MODEL_MAP),
    )


@pytest.mark.asyncio
async def test_call_log_writer_invoked_on_success() -> None:
    """A successful provider call produces exactly one ``llm.call`` entry
    and the writer receives the populated ``message_id`` + tokens.
    """
    captured: list[LLMCallLogEntry] = []

    async def writer(entry: LLMCallLogEntry) -> None:
        captured.append(entry)

    client = LLMClient(
        config=_make_config(),
        providers=[_entry_provider()],
        call_log_writer=writer,
    )
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")

    assert resp.text == "ok"
    assert len(captured) == 1
    entry = captured[0]
    assert entry.event == "llm.call"
    assert entry.provider == "deepseek"
    assert entry.model_tier == "daily_bias"
    assert entry.tier_short == "sonnet"
    assert entry.input_tokens == 100
    assert entry.output_tokens == 200
    assert entry.message_id == "chatcmpl-INN196"
    assert entry.attempt == 1
    assert entry.recorded_at.tzinfo is UTC


@pytest.mark.asyncio
async def test_call_log_writer_invoked_on_failure_and_then_success() -> None:
    """Each transient failure + the eventual success each emit one entry."""

    captured: list[LLMCallLogEntry] = []

    async def writer(entry: LLMCallLogEntry) -> None:
        captured.append(entry)

    failing = _entry_provider(name="deepseek", fail_with=_TransientLLMError("boom"))
    fallback = _entry_provider(name="anthropic_primary", text="ok-fallback")
    client = LLMClient(
        config=_make_config(),
        providers=[failing, fallback],
        call_log_writer=writer,
    )
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    assert resp.text == "ok-fallback"

    failure_entries = [e for e in captured if e.event == "llm.call_failed"]
    success_entries = [e for e in captured if e.event == "llm.call"]
    # 3 failed attempts on the deepseek provider (max_retries=3 default) +
    # one success on the fallback.
    assert len(failure_entries) == 3
    assert all(e.provider == "deepseek" for e in failure_entries)
    assert all(e.error_class == "_TransientLLMError" for e in failure_entries)
    assert len(success_entries) == 1
    assert success_entries[0].provider == "anthropic_primary"


@pytest.mark.asyncio
async def test_call_log_writer_failure_is_swallowed_so_llm_call_succeeds() -> None:
    """A flaky writer (PG hiccup, etc.) must NOT propagate into the LLM call."""

    async def boom_writer(_entry: LLMCallLogEntry) -> None:
        raise RuntimeError("PG is sad")

    client = LLMClient(
        config=_make_config(),
        providers=[_entry_provider()],
        call_log_writer=boom_writer,
    )
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    assert resp.text == "ok"  # the LLM call still wins


@pytest.mark.asyncio
async def test_call_log_writer_optional_for_unit_test_path() -> None:
    """``call_log_writer=None`` (the default) must not change behaviour."""

    client = LLMClient(
        config=_make_config(),
        providers=[_entry_provider()],
        call_log_writer=None,
    )
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    assert resp.text == "ok"


# ---------------------------------------------------------------------------
# End-to-end: client → writer → SQLite repo round-trip
# ---------------------------------------------------------------------------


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
async def test_client_writes_real_llm_call_log_row(session: AsyncSession) -> None:
    """The full daemon path: every successful client.complete() writes one
    persisted row that PM can grep for SD2 evidence.
    """

    repo = LLMCallLogRepo(session)

    async def writer(entry: LLMCallLogEntry) -> None:
        await repo.append(entry)
        await session.commit()

    client = LLMClient(
        config=_make_config(),
        providers=[_entry_provider()],
        call_log_writer=writer,
    )

    base = datetime.now(UTC)
    await client.complete(system="s", user="u", model_tier="daily_bias")
    rows = await repo.fetch_by_provider("deepseek", since=base)
    assert len(rows) == 1
    row = rows[0]
    assert row.event == "llm.call"
    assert row.provider == "deepseek"
    assert row.tier_short == "sonnet"
    assert row.message_id == "chatcmpl-INN196"
    assert row.input_tokens == 100
    assert row.output_tokens == 200
