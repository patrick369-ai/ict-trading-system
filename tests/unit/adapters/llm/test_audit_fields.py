"""LLM audit fields — INN-193 (SD2 e2e micro-blocker).

Covers the ``message_id`` (provider response id verbatim) +
``cost_usd`` (priced from ``config/llm_pricing.yaml``) audit pair on:

- ``LLMPricingTable`` loader + lookup,
- ``compute_cost_usd`` arithmetic across DeepSeek / Anthropic / Gemini,
- ``LLMClient.complete`` enrichment (cost stamped after dispatch),
- per-provider transports (``_call_deepseek`` / ``_call_anthropic`` /
  ``_call_gemini``) extract ``message_id`` from raw SDK objects,
- structured ``llm.call`` event payload now carries the new fields,
- ``LLMCallLogEntry`` Pydantic schema round-trips Decimal cost,
- ``LLMCallLogRepo`` SQLite round-trip preserves both fields.

All tests are offline — SDKs are stubbed via ``monkeypatch.setitem``.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import AsyncIterator, Iterator
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar, cast
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.adapters.llm import (
    LLMClient,
    LLMClientError,
    LLMPricingTable,
    LLMResponse,
    compute_cost_usd,
    load_pricing_table,
)
from ict_trader.adapters.llm import client as client_module
from ict_trader.adapters.llm.client import (
    _ANTHROPIC_MODEL_MAP,
    _DEEPSEEK_MODEL_MAP,
    _call_anthropic,
    _call_deepseek,
    _call_gemini,
    _ProviderEntry,
)
from ict_trader.storage.models import Base
from ict_trader.storage.repositories import LLMCallLogRepo
from ict_trader.storage.types import LLMCallLogEntry
from tests.unit.adapters.llm.test_client_m2 import (  # type: ignore[import-not-found]
    _make_config,
    _spy_provider,
)


# ---------------------------------------------------------------------------
# Pricing table loader
# ---------------------------------------------------------------------------


def _write_pricing_yaml(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "llm_pricing.yaml"
    p.write_text(body, encoding="utf-8")
    return p


def test_pricing_table_loads_from_yaml(tmp_path: Path) -> None:
    """Round-trip the disk yaml shape through ``LLMPricingTable.from_yaml``.

    The legitimate prod default shape is per-provider × per-tier with
    ``input_per_million`` / ``output_per_million`` decimals — assert
    Decimal precision survives (no ``float`` conversion in the loader).
    """
    path = _write_pricing_yaml(
        tmp_path,
        """
deepseek:
  sonnet:
    input_per_million: 0.27
    output_per_million: 1.10
anthropic_primary:
  opus:
    input_per_million: 15.00
    output_per_million: 75.00
""",
    )
    table = LLMPricingTable.from_yaml(path)
    deepseek = table.lookup("deepseek", "sonnet")
    anthropic = table.lookup("anthropic_primary", "opus")
    assert deepseek is not None
    assert deepseek.input_per_million == Decimal("0.27")
    assert deepseek.output_per_million == Decimal("1.10")
    assert anthropic is not None
    assert anthropic.input_per_million == Decimal("15.00")
    assert anthropic.output_per_million == Decimal("75.00")


def test_pricing_table_missing_file_returns_empty(tmp_path: Path) -> None:
    """Missing pricing file is non-fatal — caller path keeps working with
    ``cost_usd=None`` per spec; the warning is logged but no crash.
    """
    table = LLMPricingTable.from_yaml(tmp_path / "does_not_exist.yaml")
    assert table.lookup("deepseek", "sonnet") is None
    assert table.lookup("anthropic_primary", "opus") is None


def test_pricing_table_invalid_top_level_raises(tmp_path: Path) -> None:
    """A yaml whose top-level is a list (not a mapping) must fail-fast
    rather than silently producing an empty table — config typos should
    be loud.
    """
    path = _write_pricing_yaml(tmp_path, "- not_a_mapping\n- still_not\n")
    with pytest.raises(LLMClientError, match="top-level must be a mapping"):
        LLMPricingTable.from_yaml(path)


def test_pricing_table_lookup_unknown_returns_none() -> None:
    """``lookup`` is the boundary for "do we have a price?" — both
    unknown provider and unknown tier_short return ``None`` so callers
    can fall through to ``cost_usd=NULL`` rather than 0 (spec §7).
    """
    table = LLMPricingTable(
        table={
            "deepseek": {
                "sonnet": client_module._TierPricing(
                    input_per_million=Decimal("0.27"),
                    output_per_million=Decimal("1.10"),
                ),
            },
        }
    )
    assert table.lookup("bogus_provider", "sonnet") is None
    assert table.lookup("deepseek", "bogus_tier") is None


def test_load_pricing_table_default_path_resolves_repo_yaml() -> None:
    """``load_pricing_table()`` with no args should locate the real
    ``config/llm_pricing.yaml`` in the repo. Asserts we find at least
    the DeepSeek block — protects against a future refactor that
    accidentally moves the file out of ``config/``.
    """
    table = load_pricing_table()
    deepseek = table.lookup("deepseek", "sonnet")
    assert deepseek is not None, "config/llm_pricing.yaml missing deepseek/sonnet"
    assert deepseek.input_per_million > Decimal("0")
    assert deepseek.output_per_million > Decimal("0")


# ---------------------------------------------------------------------------
# compute_cost_usd arithmetic
# ---------------------------------------------------------------------------


def _full_pricing() -> LLMPricingTable:
    """Pricing table mirroring INN-193 default config — kept inline so
    an ops change to ``config/llm_pricing.yaml`` doesn't accidentally
    break unit-test arithmetic assertions.
    """
    P = client_module._TierPricing  # noqa: N806 — local alias for terseness
    return LLMPricingTable(
        table={
            "deepseek": {
                "sonnet": P(
                    input_per_million=Decimal("0.27"),
                    output_per_million=Decimal("1.10"),
                ),
                "opus": P(
                    input_per_million=Decimal("0.27"),
                    output_per_million=Decimal("1.10"),
                ),
                "haiku": P(
                    input_per_million=Decimal("0.27"),
                    output_per_million=Decimal("1.10"),
                ),
            },
            "anthropic_primary": {
                "sonnet": P(
                    input_per_million=Decimal("3.00"),
                    output_per_million=Decimal("15.00"),
                ),
                "opus": P(
                    input_per_million=Decimal("15.00"),
                    output_per_million=Decimal("75.00"),
                ),
            },
            "gemini": {
                "sonnet": P(
                    input_per_million=Decimal("1.25"),
                    output_per_million=Decimal("10.00"),
                ),
            },
        }
    )


def test_compute_cost_usd_deepseek_sonnet_known_arithmetic() -> None:
    """1,000 input + 2,000 output @ DeepSeek sonnet (0.27 / 1.10 per M):

    cost = (1000 * 0.27 + 2000 * 1.10) / 1e6 = (270 + 2200) / 1e6 = 0.00247.
    """
    cost = compute_cost_usd(
        pricing=_full_pricing(),
        provider="deepseek",
        tier_short="sonnet",
        input_tokens=1_000,
        output_tokens=2_000,
    )
    assert cost == Decimal("0.00247")


def test_compute_cost_usd_anthropic_opus_known_arithmetic() -> None:
    """500 input + 250 output @ Anthropic opus (15 / 75 per M):

    cost = (500 * 15 + 250 * 75) / 1e6 = (7500 + 18750) / 1e6 = 0.02625.
    """
    cost = compute_cost_usd(
        pricing=_full_pricing(),
        provider="anthropic_primary",
        tier_short="opus",
        input_tokens=500,
        output_tokens=250,
    )
    assert cost == Decimal("0.02625")


def test_compute_cost_usd_gemini_sonnet_known_arithmetic() -> None:
    """1,200 input + 800 output @ Gemini sonnet (1.25 / 10 per M):

    cost = (1200 * 1.25 + 800 * 10) / 1e6 = (1500 + 8000) / 1e6 = 0.0095.
    """
    cost = compute_cost_usd(
        pricing=_full_pricing(),
        provider="gemini",
        tier_short="sonnet",
        input_tokens=1_200,
        output_tokens=800,
    )
    assert cost == Decimal("0.0095")


def test_compute_cost_usd_returns_none_when_tokens_unknown() -> None:
    """Provider that didn't report usage → no defensible cost number.
    Spec §7: ``input_tokens=None`` means UNKNOWN, must NOT be coerced
    to 0 (which would silently produce ``cost_usd=0`` and corrupt the
    SD2 audit ledger).
    """
    pricing = _full_pricing()
    assert (
        compute_cost_usd(
            pricing=pricing,
            provider="deepseek",
            tier_short="sonnet",
            input_tokens=None,
            output_tokens=200,
        )
        is None
    )
    assert (
        compute_cost_usd(
            pricing=pricing,
            provider="deepseek",
            tier_short="sonnet",
            input_tokens=100,
            output_tokens=None,
        )
        is None
    )


def test_compute_cost_usd_returns_none_when_pricing_missing() -> None:
    """Missing pricing entry must surface as ``None`` (caller writes
    ``cost_usd=NULL``) instead of crashing the LLM call.
    """
    cost = compute_cost_usd(
        pricing=LLMPricingTable(table={}),
        provider="deepseek",
        tier_short="sonnet",
        input_tokens=100,
        output_tokens=200,
    )
    assert cost is None


# ---------------------------------------------------------------------------
# Provider transports extract message_id
# ---------------------------------------------------------------------------


class _FakeAnthropicMessages:
    last_kwargs: ClassVar[dict[str, Any]] = {}

    async def create(self, **kwargs: Any) -> SimpleNamespace:
        type(self).last_kwargs = kwargs
        return SimpleNamespace(
            id="msg_01ABCDEF1234567890",
            content=[SimpleNamespace(type="text", text="hi-from-claude")],
            usage=SimpleNamespace(
                input_tokens=11,
                output_tokens=22,
                cache_read_input_tokens=0,
            ),
        )


class _FakeAnthropicClient:
    last_init_kwargs: ClassVar[dict[str, Any]] = {}

    def __init__(self, **kwargs: Any) -> None:
        type(self).last_init_kwargs = kwargs
        self.messages = _FakeAnthropicMessages()


@pytest.fixture
def _patch_anthropic(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[_FakeAnthropicClient]]:
    import sys

    fake = SimpleNamespace(AsyncAnthropic=_FakeAnthropicClient)
    monkeypatch.setitem(sys.modules, "anthropic", fake)
    _FakeAnthropicClient.last_init_kwargs = {}
    _FakeAnthropicMessages.last_kwargs = {}
    yield _FakeAnthropicClient


@pytest.mark.asyncio
async def test_call_anthropic_extracts_message_id(
    _patch_anthropic: type[_FakeAnthropicClient],
) -> None:
    """Anthropic SDK exposes ``message.id`` (``msg_xxx``); the transport
    must surface it on ``LLMResponse.message_id`` so SD2 audit can
    point back at the vendor side.
    """
    resp = await _call_anthropic(
        system="s",
        user="u",
        model="claude-sonnet-4-6",
        timeout_seconds=30,
        prompt_cache=False,
        provider_name="anthropic_primary",
    )
    assert resp.message_id == "msg_01ABCDEF1234567890"
    assert resp.input_tokens == 11
    assert resp.output_tokens == 22


class _FakeDeepSeekClientWithId:
    last_init_kwargs: ClassVar[dict[str, Any]] = {}
    last_create_kwargs: ClassVar[dict[str, Any]] = {}

    def __init__(self, **kwargs: Any) -> None:
        type(self).last_init_kwargs = kwargs
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs: Any) -> SimpleNamespace:
        type(self).last_create_kwargs = kwargs
        return SimpleNamespace(
            id="chatcmpl-abc123XYZ",
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="hello-from-deepseek"),
                ),
            ],
            usage=SimpleNamespace(prompt_tokens=11, completion_tokens=22),
        )


@pytest.fixture
def _patch_deepseek(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[type[_FakeDeepSeekClientWithId]]:
    import sys

    fake_openai = SimpleNamespace(
        AsyncOpenAI=_FakeDeepSeekClientWithId,
        APIConnectionError=ConnectionError,
        RateLimitError=ConnectionError,
        InternalServerError=ConnectionError,
    )
    monkeypatch.setitem(sys.modules, "openai", fake_openai)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    _FakeDeepSeekClientWithId.last_init_kwargs = {}
    _FakeDeepSeekClientWithId.last_create_kwargs = {}
    yield _FakeDeepSeekClientWithId


@pytest.mark.asyncio
async def test_call_deepseek_extracts_message_id(
    _patch_deepseek: type[_FakeDeepSeekClientWithId],
) -> None:
    """OpenAI-compatible DeepSeek response carries ``response.id``
    (``chatcmpl-...``); transport surfaces it verbatim.
    """
    resp = await _call_deepseek(
        system="s",
        user="u",
        model="deepseek-chat",
        timeout_seconds=30,
        prompt_cache=False,
    )
    assert resp.message_id == "chatcmpl-abc123XYZ"
    assert resp.input_tokens == 11
    assert resp.output_tokens == 22


@pytest.mark.asyncio
async def test_call_gemini_extracts_message_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gemini SDK exposes ``response.response_id`` (newer) or ``id``
    (older). Transport must accept the newer field name; we exercise
    that path here.
    """
    import sys

    class _FakeModels:
        @staticmethod
        def generate_content(*, model: str, contents: str) -> SimpleNamespace:
            return SimpleNamespace(
                text="hello-from-gemini",
                response_id="gem-resp-9999",
                usage_metadata=SimpleNamespace(
                    prompt_token_count=10,
                    candidates_token_count=20,
                ),
            )

    class _FakeGenaiClient:
        def __init__(self) -> None:
            self.models = _FakeModels()

    fake_genai = SimpleNamespace(genai=SimpleNamespace(Client=_FakeGenaiClient))
    monkeypatch.setitem(sys.modules, "google", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai.genai)

    resp = await _call_gemini(
        system="s",
        user="u",
        model="gemini-2.5-pro",
        timeout_seconds=30,
        prompt_cache=False,
    )
    assert resp.message_id == "gem-resp-9999"
    assert resp.input_tokens == 10
    assert resp.output_tokens == 20


# ---------------------------------------------------------------------------
# LLMClient enriches with cost_usd
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_complete_enriches_response_with_cost_usd() -> None:
    """End-to-end: provider returns tokens but no cost; LLMClient looks
    up the pricing table once and stamps ``cost_usd`` onto the
    returned ``LLMResponse`` (Decimal — no float drift).
    """
    cfg = _make_config()
    deepseek, _ = _spy_provider(
        name="deepseek",
        is_deepseek=True,
        input_tokens=1_000,
        output_tokens=2_000,
    )
    client = LLMClient(config=cfg, providers=[deepseek], pricing=_full_pricing())
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    # daily_bias → sonnet → DeepSeek (0.27 / 1.10) → 0.00247 USD.
    assert resp.cost_usd == Decimal("0.00247")
    # Provider didn't supply message_id in spy — still None, not "".
    assert resp.message_id is None


@pytest.mark.asyncio
async def test_complete_leaves_cost_none_when_pricing_missing() -> None:
    """No pricing table → no ``cost_usd``; the LLM call still succeeds
    and returns a regular ``LLMResponse``. Spec §7: missing price ≠
    failure (and ≠ 0).
    """
    cfg = _make_config()
    deepseek, _ = _spy_provider(
        name="deepseek", is_deepseek=True, input_tokens=100, output_tokens=200
    )
    client = LLMClient(config=cfg, providers=[deepseek])
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    assert resp.cost_usd is None
    assert resp.input_tokens == 100
    assert resp.output_tokens == 200


@pytest.mark.asyncio
async def test_complete_preserves_existing_cost_usd() -> None:
    """If a provider transport (e.g. recorded-LLM replay carrying a
    pinned cost) already populated ``cost_usd``, the client must NOT
    overwrite it — the recorded fixture is the audit source of truth.
    """
    cfg = _make_config()
    pinned_cost = Decimal("0.99999999")

    async def _replay(
        *,
        system: str,
        user: str,
        model: str,
        timeout_seconds: int,
        prompt_cache: bool,
    ) -> LLMResponse:
        return LLMResponse(
            text="replay",
            model=model,
            provider="deepseek",
            input_tokens=10,
            output_tokens=20,
            message_id="msg-replay-001",
            cost_usd=pinned_cost,
        )

    entry = _ProviderEntry(
        name="deepseek",
        call=_replay,
        api_key="present",
        default_model=_DEEPSEEK_MODEL_MAP["sonnet"],
        tier_model_map=dict(_DEEPSEEK_MODEL_MAP),
    )
    client = LLMClient(config=cfg, providers=[entry], pricing=_full_pricing())
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    assert resp.cost_usd == pinned_cost
    assert resp.message_id == "msg-replay-001"


@pytest.mark.asyncio
async def test_telemetry_payload_includes_message_id_and_cost(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Spec §7 + INN-193: structured ``llm.call`` event must carry the
    new audit fields so observability stack can ship them to Q8 metrics
    + SD2 acceptance can grep the log for evidence.
    """
    cfg = _make_config()

    async def _fake_call(
        *,
        system: str,
        user: str,
        model: str,
        timeout_seconds: int,
        prompt_cache: bool,
    ) -> LLMResponse:
        return LLMResponse(
            text="ok",
            model=model,
            provider="deepseek",
            input_tokens=1_000,
            output_tokens=2_000,
            message_id="chatcmpl-INN193",
        )

    entry = _ProviderEntry(
        name="deepseek",
        call=_fake_call,
        api_key="present",
        default_model=_DEEPSEEK_MODEL_MAP["sonnet"],
        tier_model_map=dict(_DEEPSEEK_MODEL_MAP),
    )
    client = LLMClient(config=cfg, providers=[entry], pricing=_full_pricing())
    caplog.set_level(logging.INFO, logger="ict_trader.adapters.llm.client")
    await client.complete(system="s", user="u", model_tier="daily_bias")

    payloads: list[dict[str, Any]] = []
    for rec in caplog.records:
        payload = rec.__dict__.get("llm_event")
        if payload is not None:
            payloads.append(cast(dict[str, Any], payload))
    success = [p for p in payloads if p["event"] == "llm.call"]
    assert len(success) == 1
    payload = success[0]
    assert payload["message_id"] == "chatcmpl-INN193"
    assert payload["cost_usd"] == "0.00247"
    assert payload["tier_short"] == "sonnet"


# ---------------------------------------------------------------------------
# Storage round-trip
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
async def test_llm_call_log_repo_round_trips_audit_fields(
    session: AsyncSession,
) -> None:
    """SD2 acceptance ③: a row written through ``LLMCallLogRepo`` must
    return the same ``message_id`` + ``cost_usd`` on read. SQLite
    ``Numeric(18, 8)`` decodes to ``Decimal`` so the cost stays
    ledger-accurate.
    """
    repo = LLMCallLogRepo(session)
    base = dt.datetime(2026, 5, 7, 12, 0, tzinfo=dt.UTC)
    cost = Decimal("0.02625")
    entry = LLMCallLogEntry(
        event="llm.call",
        provider="anthropic_primary",
        model="claude-opus-4-1",
        model_tier="weekly_bias",
        tier_short="opus",
        input_tokens=500,
        output_tokens=250,
        latency_ms=1234,
        message_id="msg_AUDIT_TRAIL_001",
        cost_usd=cost,
        correlation_id=uuid4(),
        recorded_at=base,
    )
    await repo.append(entry)
    await session.commit()

    fetched = await repo.fetch_by_provider("anthropic_primary", since=base)
    assert len(fetched) == 1
    row = fetched[0]
    assert row.message_id == "msg_AUDIT_TRAIL_001"
    assert row.cost_usd == cost


@pytest.mark.asyncio
async def test_llm_call_log_repo_null_audit_fields_round_trip(
    session: AsyncSession,
) -> None:
    """Backwards-compat: rows written without ``message_id`` /
    ``cost_usd`` (e.g. failed calls or providers that didn't report
    usage) must persist as NULL — not crash the schema, not coerce to
    0 / "".
    """
    repo = LLMCallLogRepo(session)
    base = dt.datetime(2026, 5, 7, 13, 0, tzinfo=dt.UTC)
    entry = LLMCallLogEntry(
        event="llm.call_failed",
        provider="deepseek",
        model="deepseek-chat",
        model_tier="daily_bias",
        tier_short="sonnet",
        recorded_at=base,
    )
    await repo.append(entry)
    await session.commit()
    fetched = await repo.fetch_by_provider("deepseek", since=base)
    assert len(fetched) == 1
    assert fetched[0].message_id is None
    assert fetched[0].cost_usd is None


def test_llm_call_log_entry_accepts_decimal_cost() -> None:
    """``LLMCallLogEntry`` Pydantic schema must accept ``Decimal`` for
    ``cost_usd`` and round-trip through ``model_dump``/``model_validate``
    without losing precision (no float coercion in the validator).
    """
    base = dt.datetime(2026, 5, 7, 14, 0, tzinfo=dt.UTC)
    cost = Decimal("0.123456789")  # > 8 dp — exercise full precision
    entry = LLMCallLogEntry(
        event="llm.call",
        provider="gemini",
        model="gemini-2.5-pro",
        model_tier="daily_bias",
        tier_short="sonnet",
        message_id="gem-resp-7777",
        cost_usd=cost,
        recorded_at=base,
    )
    payload = entry.model_dump()
    assert payload["message_id"] == "gem-resp-7777"
    assert payload["cost_usd"] == cost
    rebuilt = LLMCallLogEntry.model_validate(payload)
    assert rebuilt.cost_usd == cost
    assert rebuilt.message_id == "gem-resp-7777"
