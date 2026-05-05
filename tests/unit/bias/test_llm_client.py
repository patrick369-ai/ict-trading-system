"""LLM client unit tests — Sprint 1.B Phase 7 v0.

NEVER hits a real API: every test injects fake providers via the
``_ProviderEntry.call`` Protocol slot. Tests cover:
    - model tier routing (yaml routing → short → concrete model id)
    - fallback chain walking (primary fail → backup → gemini)
    - provider key=None skipping
    - per-provider transient retry up to ``max_retries``
    - prompt_cache flag plumbed through to provider
    - exhaustion raises ``LLMClientError``
"""

from __future__ import annotations

from typing import Any

import pytest

from ict_trader.adapters.llm import (
    LLMCachingConfig,
    LLMClient,
    LLMClientError,
    LLMConfig,
    LLMProviderConfig,
    LLMResponse,
)
from ict_trader.adapters.llm.client import (
    _ANTHROPIC_MODEL_MAP,
    _GEMINI_FALLBACK_MODEL,
    _ProviderEntry,
    _TransientLLMError,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_config(*, max_retries: int = 3) -> LLMConfig:
    return LLMConfig(
        providers=LLMProviderConfig(
            primary="anthropic_primary",
            fallback_chain=["anthropic_backup", "gemini"],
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
    is_anthropic: bool = True,
    fail_count: int = 0,
    error: type[Exception] = _TransientLLMError,
    text: str = "ok",
) -> tuple[_ProviderEntry, list[dict[str, Any]]]:
    """Return (provider entry, list-of-call-records).

    The fake provider records every call's kwargs and either:
      - raises ``error`` on the first ``fail_count`` calls, then returns
        a successful ``LLMResponse`` (transient retry simulation), OR
      - returns successfully immediately if ``fail_count == 0``.
    """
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
        return LLMResponse(text=text, model=model, provider=name)

    if is_anthropic:
        entry = _ProviderEntry(
            name=name,
            call=_fake_call,
            api_key=api_key,
            default_model=_ANTHROPIC_MODEL_MAP["sonnet"],
            tier_model_map=dict(_ANTHROPIC_MODEL_MAP),
        )
    else:
        entry = _ProviderEntry(
            name=name,
            call=_fake_call,
            api_key=api_key,
            default_model=_GEMINI_FALLBACK_MODEL,
        )
    return entry, calls


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_routing_daily_bias_maps_to_sonnet() -> None:
    """``model_tier='daily_bias'`` should resolve to claude-sonnet-4-6."""
    cfg = _make_config()
    primary, calls = _spy_provider(name="anthropic_primary")
    client = LLMClient(config=cfg, providers=[primary])
    resp = await client.complete(
        system="sys",
        user="usr",
        model_tier="daily_bias",
    )
    assert resp.model == _ANTHROPIC_MODEL_MAP["sonnet"]
    assert len(calls) == 1
    assert calls[0]["model"] == _ANTHROPIC_MODEL_MAP["sonnet"]
    assert calls[0]["prompt_cache"] is True


@pytest.mark.asyncio
async def test_routing_weekly_bias_maps_to_opus() -> None:
    cfg = _make_config()
    primary, calls = _spy_provider(name="anthropic_primary")
    client = LLMClient(config=cfg, providers=[primary])
    resp = await client.complete(system="s", user="u", model_tier="weekly_bias")
    assert resp.model == _ANTHROPIC_MODEL_MAP["opus"]
    assert calls[0]["model"] == _ANTHROPIC_MODEL_MAP["opus"]


@pytest.mark.asyncio
async def test_unknown_tier_falls_back_to_sonnet() -> None:
    cfg = _make_config()
    primary, calls = _spy_provider(name="anthropic_primary")
    client = LLMClient(config=cfg, providers=[primary])
    resp = await client.complete(system="s", user="u", model_tier="not_in_routing")
    assert resp.model == _ANTHROPIC_MODEL_MAP["sonnet"]
    assert calls[0]["model"] == _ANTHROPIC_MODEL_MAP["sonnet"]


@pytest.mark.asyncio
async def test_prompt_cache_flag_propagates() -> None:
    cfg = _make_config()
    primary, calls = _spy_provider(name="anthropic_primary")
    client = LLMClient(config=cfg, providers=[primary])
    await client.complete(system="s", user="u", model_tier="daily_bias", prompt_cache=False)
    assert calls[0]["prompt_cache"] is False


@pytest.mark.asyncio
async def test_provider_with_none_api_key_is_skipped() -> None:
    """Missing API key on provider → walk past it without raising."""
    cfg = _make_config()
    skipped, skipped_calls = _spy_provider(name="anthropic_primary", api_key=None)
    backup, backup_calls = _spy_provider(name="anthropic_backup")
    client = LLMClient(config=cfg, providers=[skipped, backup])
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    assert resp.provider == "anthropic_backup"
    assert skipped_calls == []
    assert len(backup_calls) == 1


@pytest.mark.asyncio
async def test_transient_retries_then_succeeds_on_same_provider() -> None:
    """Provider transient errors retry up to ``max_retries`` before escalating."""
    cfg = _make_config(max_retries=3)
    # primary fails 2x then succeeds on attempt 3 -> no escalation
    primary, calls = _spy_provider(name="anthropic_primary", fail_count=2)
    client = LLMClient(config=cfg, providers=[primary])
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    assert resp.provider == "anthropic_primary"
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_retries_exhausted_then_walks_to_next_provider() -> None:
    """All retries fail on primary → escalate to backup."""
    cfg = _make_config(max_retries=2)
    primary, primary_calls = _spy_provider(
        name="anthropic_primary",
        fail_count=10,  # always transient-fails
    )
    backup, backup_calls = _spy_provider(name="anthropic_backup")
    gemini, gemini_calls = _spy_provider(name="gemini", is_anthropic=False)
    client = LLMClient(config=cfg, providers=[primary, backup, gemini])
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    # primary attempted max_retries times
    assert len(primary_calls) == 2
    # backup served the request
    assert resp.provider == "anthropic_backup"
    assert len(backup_calls) == 1
    # gemini never reached
    assert gemini_calls == []


@pytest.mark.asyncio
async def test_non_transient_failure_escalates_immediately() -> None:
    """Non-_TransientLLMError on primary → no retry, jump to backup."""
    cfg = _make_config(max_retries=5)
    primary, primary_calls = _spy_provider(
        name="anthropic_primary",
        fail_count=10,
        error=RuntimeError,  # non-transient
    )
    backup, backup_calls = _spy_provider(name="anthropic_backup")
    client = LLMClient(config=cfg, providers=[primary, backup])
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    # only 1 attempt on primary (no retries on non-transient)
    assert len(primary_calls) == 1
    assert resp.provider == "anthropic_backup"
    assert len(backup_calls) == 1


@pytest.mark.asyncio
async def test_gemini_uses_gemini_model() -> None:
    """When Gemini serves the request, its model is the gemini fallback id."""
    cfg = _make_config(max_retries=1)
    primary, _ = _spy_provider(name="anthropic_primary", fail_count=1)
    backup, _ = _spy_provider(name="anthropic_backup", fail_count=1)
    gemini, gemini_calls = _spy_provider(name="gemini", is_anthropic=False)
    client = LLMClient(config=cfg, providers=[primary, backup, gemini])
    resp = await client.complete(system="s", user="u", model_tier="daily_bias")
    assert resp.provider == "gemini"
    assert resp.model == _GEMINI_FALLBACK_MODEL
    assert gemini_calls[0]["model"] == _GEMINI_FALLBACK_MODEL


@pytest.mark.asyncio
async def test_all_providers_exhausted_raises() -> None:
    """Every provider fails → ``LLMClientError`` with chained cause."""
    cfg = _make_config(max_retries=2)
    p1, _ = _spy_provider(name="anthropic_primary", fail_count=10)
    p2, _ = _spy_provider(name="anthropic_backup", fail_count=10)
    p3, _ = _spy_provider(name="gemini", is_anthropic=False, fail_count=10)
    client = LLMClient(config=cfg, providers=[p1, p2, p3])
    with pytest.raises(LLMClientError):
        await client.complete(system="s", user="u", model_tier="daily_bias")


@pytest.mark.asyncio
async def test_no_providers_with_keys_raises() -> None:
    """All providers have api_key=None → exhaustion error."""
    cfg = _make_config()
    p1, _ = _spy_provider(name="anthropic_primary", api_key=None)
    p2, _ = _spy_provider(name="anthropic_backup", api_key=None)
    client = LLMClient(config=cfg, providers=[p1, p2])
    with pytest.raises(LLMClientError):
        await client.complete(system="s", user="u", model_tier="daily_bias")


def test_llm_config_load_from_yaml(tmp_path: Any) -> None:
    """``LLMConfig.from_yaml`` round-trips ``config/llm.yaml`` shape."""
    yaml_path = tmp_path / "llm.yaml"
    yaml_path.write_text(
        """
providers:
  primary: deepseek
  fallback_chain: [anthropic_primary, anthropic_backup, gemini]

routing:
  weekly_bias: opus
  daily_bias: sonnet

caching:
  enabled: true
  keep_alive_interval_seconds: 240

timeout_seconds: 30
max_retries: 3
""",
        encoding="utf-8",
    )
    cfg = LLMConfig.from_yaml(yaml_path)
    assert cfg.providers.primary == "deepseek"
    assert cfg.providers.fallback_chain == [
        "anthropic_primary",
        "anthropic_backup",
        "gemini",
    ]
    assert cfg.routing["daily_bias"] == "sonnet"
    assert cfg.timeout_seconds == 30
    assert cfg.max_retries == 3


def test_real_project_llm_yaml_loads() -> None:
    """The actual ``config/llm.yaml`` shipped in repo must validate.

    Per spec §4.3 the M2 chain is DeepSeek primary + Anthropic
    primary/backup + Gemini fallback.
    """
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[3]
    cfg_path = repo_root / "config" / "llm.yaml"
    cfg = LLMConfig.from_yaml(cfg_path)
    # daily_bias routing must be present & map to sonnet (per CLAUDE.md guidance)
    assert cfg.routing["daily_bias"] == "sonnet"
    # M2 spec §4.3: DeepSeek primary, Anthropic + Gemini in fallback chain.
    assert cfg.providers.primary == "deepseek"
    assert "anthropic_primary" in cfg.providers.fallback_chain
    assert "anthropic_backup" in cfg.providers.fallback_chain
    assert "gemini" in cfg.providers.fallback_chain
