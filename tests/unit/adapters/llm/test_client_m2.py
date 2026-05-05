"""LLM client M2 tests — DeepSeek transport + yaml-driven chain + telemetry.

Covers ``docs/m2/llm_provider_contract.md`` §3 / §4.3 / §6 / §7 invariants
introduced by INN-124. Strictly offline:

- DeepSeek transport tests stub ``openai.AsyncOpenAI`` so no real
  network is hit; ``DEEPSEEK_API_KEY`` is set to a sentinel value via
  ``monkeypatch`` so the env-var guard inside ``_call_deepseek`` passes.
- yaml-driven dispatch tests use an inline ``LLMConfig`` and a fake
  ``_PROVIDER_FACTORIES`` registry shim to assert ordering without
  reading the on-disk yaml file.
- Telemetry tests use ``caplog`` to capture the ``llm.call`` /
  ``llm.call_failed`` events and verify the structured ``llm_event``
  payload shape (spec §7).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar, cast

import pytest

from ict_trader.adapters.llm import (
    LLMCachingConfig,
    LLMClient,
    LLMClientError,
    LLMConfig,
    LLMProviderConfig,
    LLMResponse,
)
from ict_trader.adapters.llm import client as client_module
from ict_trader.adapters.llm.client import (
    _ANTHROPIC_MODEL_MAP,
    _DEEPSEEK_MODEL_MAP,
    _GEMINI_FALLBACK_MODEL,
    _call_deepseek,
    _ProviderEntry,
    _TransientLLMError,
)

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _make_config(
    *,
    primary: str = "deepseek",
    fallback_chain: list[str] | None = None,
    max_retries: int = 3,
) -> LLMConfig:
    return LLMConfig(
        providers=LLMProviderConfig(
            primary=primary,
            fallback_chain=fallback_chain
            if fallback_chain is not None
            else ["anthropic_primary", "anthropic_backup", "gemini"],
        ),
        routing={
            "weekly_bias": "opus",
            "daily_bias": "sonnet",
            "session_bias": "sonnet",
            "orderflow": "haiku",
        },
        caching=LLMCachingConfig(enabled=True, keep_alive_interval_seconds=240),
        timeout_seconds=30,
        max_retries=max_retries,
    )


def _spy_provider(
    *,
    name: str,
    api_key: str | None = "k",
    is_anthropic: bool = False,
    is_deepseek: bool = False,
    fail_count: int = 0,
    error: type[Exception] = _TransientLLMError,
    text: str = "ok",
    input_tokens: int | None = 12,
    output_tokens: int | None = 34,
    prompt_cache_hit: bool | None = None,
) -> tuple[_ProviderEntry, list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []
    state = {"remaining_failures": fail_count}

    async def _fake_call(
        *,
        system: str,
        user: str,
        model: str,
        timeout_seconds: int,
        prompt_cache: bool,
    ) -> LLMResponse:
        calls.append(
            {
                "system": system,
                "user": user,
                "model": model,
                "timeout_seconds": timeout_seconds,
                "prompt_cache": prompt_cache,
                "provider_name": name,
            }
        )
        if state["remaining_failures"] > 0:
            state["remaining_failures"] -= 1
            raise error(f"{name} simulated failure")
        return LLMResponse(
            text=text,
            model=model,
            provider=name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            prompt_cache_hit=prompt_cache_hit,
        )

    if is_anthropic:
        tier_map = dict(_ANTHROPIC_MODEL_MAP)
        default_model = _ANTHROPIC_MODEL_MAP["sonnet"]
    elif is_deepseek:
        tier_map = dict(_DEEPSEEK_MODEL_MAP)
        default_model = _DEEPSEEK_MODEL_MAP["sonnet"]
    else:
        tier_map = {}
        default_model = _GEMINI_FALLBACK_MODEL

    return (
        _ProviderEntry(
            name=name,
            call=_fake_call,
            api_key=api_key,
            default_model=default_model,
            tier_model_map=tier_map,
        ),
        calls,
    )


# ---------------------------------------------------------------------------
# Provider name registry — anthropic primary vs backup distinction (spec §3)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_provider_name_distinguishes_primary_from_backup() -> None:
    """Anthropic primary failure → backup serves; ``LLMResponse.provider``
    must report the *exact* registry name (``anthropic_backup``), not the
    legacy generic ``"anthropic"`` literal.
    """
    cfg = _make_config(max_retries=2)
    primary, _ = _spy_provider(
        name="anthropic_primary", is_anthropic=True, fail_count=10
    )
    backup, _ = _spy_provider(name="anthropic_backup", is_anthropic=True)
    client = LLMClient(config=cfg, providers=[primary, backup])
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    assert resp.provider == "anthropic_backup"
    assert resp.provider != "anthropic"


# ---------------------------------------------------------------------------
# DeepSeek tier mapping
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_deepseek_tier_maps_to_chat_for_sonnet() -> None:
    cfg = _make_config()
    deepseek, calls = _spy_provider(name="deepseek", is_deepseek=True)
    client = LLMClient(config=cfg, providers=[deepseek])
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    assert resp.model == "deepseek-chat"
    assert calls[0]["model"] == "deepseek-chat"


@pytest.mark.asyncio
async def test_deepseek_tier_maps_to_reasoner_for_opus() -> None:
    cfg = _make_config()
    deepseek, calls = _spy_provider(name="deepseek", is_deepseek=True)
    client = LLMClient(config=cfg, providers=[deepseek])
    resp = await client.complete(system="s", user="u", model_tier="weekly_bias")
    assert resp.model == "deepseek-reasoner"
    assert calls[0]["model"] == "deepseek-reasoner"


@pytest.mark.asyncio
async def test_deepseek_haiku_reuses_chat() -> None:
    cfg = _make_config()
    deepseek, calls = _spy_provider(name="deepseek", is_deepseek=True)
    client = LLMClient(config=cfg, providers=[deepseek])
    resp = await client.complete(system="s", user="u", model_tier="orderflow")
    # haiku tier reuses deepseek-chat per spec §4.2 — DeepSeek price is
    # already below Anthropic Haiku, so a separate cheap tier is moot.
    assert resp.model == "deepseek-chat"
    assert calls[0]["model"] == "deepseek-chat"


# ---------------------------------------------------------------------------
# yaml-driven from_default_config ordering (spec §4.3 / §1.1 fix)
# ---------------------------------------------------------------------------


@pytest.fixture
def _stub_factories(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[dict[str, Callable[[], _ProviderEntry]]]:
    """Replace ``_PROVIDER_FACTORIES`` with shims that record the order
    they are instantiated. The shim builds a real ``_ProviderEntry`` so
    downstream type checks pass; we only need to inspect names.
    """

    def _shim_factory(name: str) -> _ProviderEntry:
        async def _noop(
            *,
            system: str,
            user: str,
            model: str,
            timeout_seconds: int,
            prompt_cache: bool,
        ) -> LLMResponse:
            return LLMResponse(text="x", model=model, provider=name)

        return _ProviderEntry(
            name=name,
            call=_noop,
            api_key="present",
            default_model="model-x",
            tier_model_map={},
        )

    fake_factories = {
        "deepseek": lambda: _shim_factory("deepseek"),
        "anthropic_primary": lambda: _shim_factory("anthropic_primary"),
        "anthropic_backup": lambda: _shim_factory("anthropic_backup"),
        "gemini": lambda: _shim_factory("gemini"),
    }
    monkeypatch.setattr(client_module, "_PROVIDER_FACTORIES", fake_factories)
    yield fake_factories


def _write_yaml(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "llm.yaml"
    p.write_text(body, encoding="utf-8")
    return p


def test_from_default_config_uses_yaml_chain_order(
    tmp_path: Path, _stub_factories: dict[str, str]
) -> None:
    yaml_path = _write_yaml(
        tmp_path,
        """
providers:
  primary: deepseek
  fallback_chain: [anthropic_primary, anthropic_backup, gemini]
routing:
  daily_bias: sonnet
caching:
  enabled: true
  keep_alive_interval_seconds: 240
timeout_seconds: 30
max_retries: 3
""",
    )
    client = LLMClient.from_default_config(yaml_path)
    names = [p.name for p in client._providers]
    assert names == ["deepseek", "anthropic_primary", "anthropic_backup", "gemini"]


def test_from_default_config_yaml_changes_chain(
    tmp_path: Path, _stub_factories: dict[str, str]
) -> None:
    """Swapping yaml ``primary`` must change runtime chain — proves the
    legacy hardcoded ordering bug (§1.1) is fixed.
    """
    yaml_path = _write_yaml(
        tmp_path,
        """
providers:
  primary: anthropic_primary
  fallback_chain: [deepseek, gemini]
routing:
  daily_bias: sonnet
caching:
  enabled: true
  keep_alive_interval_seconds: 240
timeout_seconds: 30
max_retries: 3
""",
    )
    client = LLMClient.from_default_config(yaml_path)
    names = [p.name for p in client._providers]
    assert names == ["anthropic_primary", "deepseek", "gemini"]


def test_from_default_config_unknown_provider_raises(
    tmp_path: Path, _stub_factories: dict[str, str]
) -> None:
    yaml_path = _write_yaml(
        tmp_path,
        """
providers:
  primary: bogus_provider
  fallback_chain: [gemini]
routing:
  daily_bias: sonnet
caching:
  enabled: true
  keep_alive_interval_seconds: 240
timeout_seconds: 30
max_retries: 3
""",
    )
    with pytest.raises(LLMClientError, match="Unknown provider name"):
        LLMClient.from_default_config(yaml_path)


def test_from_default_config_dedupes_repeated_provider(
    tmp_path: Path, _stub_factories: dict[str, str]
) -> None:
    """yaml that lists the primary again in fallback_chain should not
    produce two entries — first occurrence wins.
    """
    yaml_path = _write_yaml(
        tmp_path,
        """
providers:
  primary: deepseek
  fallback_chain: [deepseek, anthropic_primary]
routing:
  daily_bias: sonnet
caching:
  enabled: true
  keep_alive_interval_seconds: 240
timeout_seconds: 30
max_retries: 3
""",
    )
    client = LLMClient.from_default_config(yaml_path)
    names = [p.name for p in client._providers]
    assert names == ["deepseek", "anthropic_primary"]


# ---------------------------------------------------------------------------
# Telemetry: structured llm.call / llm.call_failed events (spec §7)
# ---------------------------------------------------------------------------


def _collect_llm_events(
    caplog: pytest.LogCaptureFixture,
) -> list[dict[str, Any]]:
    """Pull the structured ``llm_event`` payloads off captured log records.

    The dispatcher attaches the spec §7 dict to ``LogRecord.__dict__``
    via the ``extra={"llm_event": ...}`` channel; ``LogRecord`` itself
    has no such attribute in stubs, hence the ``cast``.
    """
    events: list[dict[str, Any]] = []
    for rec in caplog.records:
        payload = rec.__dict__.get("llm_event")
        if payload is not None:
            events.append(cast(dict[str, Any], payload))
    return events


@pytest.mark.asyncio
async def test_telemetry_emits_llm_call_on_success(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cfg = _make_config()
    deepseek, _ = _spy_provider(
        name="deepseek",
        is_deepseek=True,
        input_tokens=100,
        output_tokens=200,
    )
    client = LLMClient(config=cfg, providers=[deepseek])

    caplog.set_level(logging.INFO, logger="ict_trader.adapters.llm.client")
    await client.complete(system="s", user="u", model_tier="daily_bias")

    events = _collect_llm_events(caplog)
    success_events = [e for e in events if e["event"] == "llm.call"]
    assert len(success_events) == 1
    payload = success_events[0]
    # Spec §7: 9 mandatory fields plus the event name.
    expected_keys = {
        "event",
        "provider",
        "model",
        "model_tier",
        "input_tokens",
        "output_tokens",
        "prompt_cache_hit",
        "latency_ms",
        "attempt",
        "fallback_index",
    }
    assert expected_keys.issubset(payload.keys())
    assert payload["provider"] == "deepseek"
    assert payload["model"] == "deepseek-chat"
    assert payload["model_tier"] == "daily_bias"
    assert payload["input_tokens"] == 100
    assert payload["output_tokens"] == 200
    assert payload["attempt"] == 1
    assert payload["fallback_index"] == 0
    assert payload["latency_ms"] >= 0


@pytest.mark.asyncio
async def test_telemetry_emits_call_failed_on_transient_then_success(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Two transient failures + one success should produce two
    ``llm.call_failed`` events with ascending ``attempt`` and one
    ``llm.call`` success event with ``attempt=3``.
    """
    cfg = _make_config(max_retries=3)
    deepseek, _ = _spy_provider(name="deepseek", is_deepseek=True, fail_count=2)
    client = LLMClient(config=cfg, providers=[deepseek])

    caplog.set_level(logging.INFO, logger="ict_trader.adapters.llm.client")
    await client.complete(system="s", user="u", model_tier="daily_bias")

    events = _collect_llm_events(caplog)
    failed = [e for e in events if e["event"] == "llm.call_failed"]
    success = [e for e in events if e["event"] == "llm.call"]
    assert [e["attempt"] for e in failed] == [1, 2]
    assert all(e["fallback_index"] == 0 for e in failed)
    assert all(e["error_class"] == "_TransientLLMError" for e in failed)
    assert all("error_message" in e for e in failed)
    assert len(success) == 1
    assert success[0]["attempt"] == 3


@pytest.mark.asyncio
async def test_telemetry_emits_call_failed_with_fallback_index(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """When primary exhausts retries and backup serves, the backup
    success event must carry ``fallback_index=1`` (spec §7).
    """
    cfg = _make_config(max_retries=2)
    deepseek, _ = _spy_provider(name="deepseek", is_deepseek=True, fail_count=10)
    backup, _ = _spy_provider(name="anthropic_backup", is_anthropic=True)
    client = LLMClient(config=cfg, providers=[deepseek, backup])

    caplog.set_level(logging.INFO, logger="ict_trader.adapters.llm.client")
    await client.complete(system="s", user="u", model_tier="daily_bias")

    events = _collect_llm_events(caplog)
    success = [e for e in events if e["event"] == "llm.call"]
    assert len(success) == 1
    assert success[0]["provider"] == "anthropic_backup"
    assert success[0]["fallback_index"] == 1


@pytest.mark.asyncio
async def test_all_providers_fail_emits_failures_then_raises(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Spec §5 fallback exhaust path: every provider transient-fails →
    each retry emits ``llm.call_failed``; final exhaustion raises
    ``LLMClientError`` (no synthetic success event).
    """
    cfg = _make_config(max_retries=2)
    a, _ = _spy_provider(name="deepseek", is_deepseek=True, fail_count=10)
    b, _ = _spy_provider(name="anthropic_primary", is_anthropic=True, fail_count=10)
    client = LLMClient(config=cfg, providers=[a, b])

    caplog.set_level(logging.INFO, logger="ict_trader.adapters.llm.client")
    with pytest.raises(LLMClientError):
        await client.complete(system="s", user="u", model_tier="daily_bias")

    events = _collect_llm_events(caplog)
    failed = [e for e in events if e["event"] == "llm.call_failed"]
    success = [e for e in events if e["event"] == "llm.call"]
    # 2 retries on each of 2 providers = 4 failures.
    assert len(failed) == 4
    assert len(success) == 0


# ---------------------------------------------------------------------------
# DeepSeek transport: real _call_deepseek with stubbed AsyncOpenAI
# ---------------------------------------------------------------------------


class _FakeDeepSeekClient:
    """Stub for ``openai.AsyncOpenAI`` capturing constructor + request kwargs."""

    last_init_kwargs: ClassVar[dict[str, Any]] = {}
    last_create_kwargs: ClassVar[dict[str, Any]] = {}

    def __init__(self, **kwargs: Any) -> None:
        type(self).last_init_kwargs = kwargs
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs: Any) -> SimpleNamespace:
        type(self).last_create_kwargs = kwargs
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="hello-from-deepseek"),
                ),
            ],
            usage=SimpleNamespace(prompt_tokens=11, completion_tokens=22),
        )


@pytest.fixture
def _patch_openai(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[_FakeDeepSeekClient]]:
    """Inject a fake ``openai`` module so ``_call_deepseek`` doesn't need
    the real SDK installed at unit-test time. The fake exposes the
    transient error classes used by ``_call_deepseek``'s except block.
    """
    import sys

    fake_openai = SimpleNamespace(
        AsyncOpenAI=_FakeDeepSeekClient,
        APIConnectionError=ConnectionError,
        RateLimitError=ConnectionError,
        InternalServerError=ConnectionError,
    )
    monkeypatch.setitem(sys.modules, "openai", fake_openai)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key-not-real")
    _FakeDeepSeekClient.last_init_kwargs = {}
    _FakeDeepSeekClient.last_create_kwargs = {}
    yield _FakeDeepSeekClient


@pytest.mark.asyncio
async def test_call_deepseek_uses_correct_base_url_and_payload(
    _patch_openai: type[_FakeDeepSeekClient],
) -> None:
    resp = await _call_deepseek(
        system="SYS",
        user="USR",
        model="deepseek-chat",
        timeout_seconds=30,
        prompt_cache=True,
    )
    init = _FakeDeepSeekClient.last_init_kwargs
    create = _FakeDeepSeekClient.last_create_kwargs

    # Spec §3: OpenAI-compatible client must point at DeepSeek base URL.
    assert init["base_url"] == "https://api.deepseek.com/v1"
    assert init["api_key"] == "test-key-not-real"
    assert init["timeout"] == 30

    # Request shape: chat.completions with system + user roles (spec §2).
    assert create["model"] == "deepseek-chat"
    assert create["messages"] == [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "USR"},
    ]
    # Spec §6 v0: client-side cache markers must NOT be added — DeepSeek
    # has no cache_control surface and we explicitly pass-through.
    assert "cache_control" not in create
    assert "extra_body" not in create

    # Response shape matches spec §3 registry name + transport defaults.
    assert resp.text == "hello-from-deepseek"
    assert resp.model == "deepseek-chat"
    assert resp.provider == "deepseek"
    assert resp.input_tokens == 11
    assert resp.output_tokens == 22
    # Spec §6: DeepSeek does not report cache info → None, even though
    # caller passed prompt_cache=True.
    assert resp.prompt_cache_hit is None


@pytest.mark.asyncio
async def test_call_deepseek_ignores_prompt_cache_flag(
    _patch_openai: type[_FakeDeepSeekClient],
) -> None:
    """Caller passing prompt_cache=True must not change the SDK payload
    (spec §6 v0: DeepSeek transport pass-through, no cache_control).
    """
    await _call_deepseek(
        system="s",
        user="u",
        model="deepseek-chat",
        timeout_seconds=30,
        prompt_cache=True,
    )
    create_with = _FakeDeepSeekClient.last_create_kwargs
    await _call_deepseek(
        system="s",
        user="u",
        model="deepseek-chat",
        timeout_seconds=30,
        prompt_cache=False,
    )
    create_without = _FakeDeepSeekClient.last_create_kwargs
    # The two payloads must be byte-equal at the SDK boundary —
    # prompt_cache flag must not leak into request kwargs.
    assert create_with == create_without


@pytest.mark.asyncio
async def test_call_deepseek_empty_text_raises_transient(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec §5 invariant: empty assistant text must raise
    ``_TransientLLMError`` so the dispatcher retries / falls back.
    """
    import sys

    class _EmptyClient:
        def __init__(self, **kwargs: Any) -> None:
            self.chat = SimpleNamespace(completions=self)

        async def create(self, **kwargs: Any) -> SimpleNamespace:
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=""))],
                usage=SimpleNamespace(prompt_tokens=1, completion_tokens=0),
            )

    fake_openai = SimpleNamespace(
        AsyncOpenAI=_EmptyClient,
        APIConnectionError=ConnectionError,
        RateLimitError=ConnectionError,
        InternalServerError=ConnectionError,
    )
    monkeypatch.setitem(sys.modules, "openai", fake_openai)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    with pytest.raises(_TransientLLMError, match="empty text"):
        await _call_deepseek(
            system="s",
            user="u",
            model="deepseek-chat",
            timeout_seconds=30,
            prompt_cache=False,
        )


@pytest.mark.asyncio
async def test_call_deepseek_no_api_key_raises_client_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Belt-and-suspenders: even if dispatcher misroutes a keyless
    DeepSeek entry to ``_call_deepseek``, the transport must refuse to
    send a key-less request rather than silently authenticating as
    anonymous.
    """
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(LLMClientError, match="DEEPSEEK_API_KEY"):
        await _call_deepseek(
            system="s",
            user="u",
            model="deepseek-chat",
            timeout_seconds=30,
            prompt_cache=False,
        )
