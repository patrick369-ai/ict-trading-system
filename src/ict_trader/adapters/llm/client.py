"""LLM provider client — Anthropic primary + backup key + Gemini fallback.

Sprint 1.B Phase 7 v0 (2026-04-29):
    Thin async client used by ``bias_engine.daily.DailyBiasEngine`` to call
    Claude (or Gemini fallback) with a model_tier-based routing scheme.

Routing (per ``config/llm.yaml``):
    daily_bias    → Claude Sonnet (latest current-generation, claude-sonnet-4-6)
    weekly_bias   → Claude Opus
    session_bias  → Claude Sonnet
    orderflow     → Claude Haiku

Fallback chain:
    1. Anthropic primary key  (env: ``ANTHROPIC_API_KEY``)
    2. Anthropic backup key   (env: ``ANTHROPIC_BACKUP_API_KEY``)
    3. Gemini                 (env: ``GEMINI_API_KEY``)

Per-provider retry (transient errors / timeouts) is bounded by
``LLMConfig.max_retries`` (default 3 from yaml). On retry exhaustion we
escalate to the next provider in the fallback chain.

This module deliberately avoids importing ``anthropic`` / ``google.genai``
at the top level so unit tests can monkey-patch the dispatch protocol
without pulling in real SDKs (and so a missing dep on a dev box does not
break import). The real SDK calls are encapsulated in ``_call_anthropic``
and ``_call_gemini`` which are only entered when an actual provider call
happens (production path, not unit tests).

Decision #21 reference:
    The client is a transport — it MUST NOT inject quality modifiers into
    the prompt. The bias engine owns the prompt content; the client only
    routes / retries / parses transport errors.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, cast

import yaml
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


# Map yaml `routing.<tier>` short-names → concrete model IDs.
# Patrick CLAUDE.md guidance:current-generation Claude (4.6/4.7 era).
# Daily/Session bias → Sonnet 4.6;Weekly → Opus 4;Orderflow → Haiku 4.
_ANTHROPIC_MODEL_MAP: dict[str, str] = {
    "opus": "claude-opus-4-1",
    "sonnet": "claude-sonnet-4-6",
    "haiku": "claude-haiku-4",
}

# Gemini fallback model — single tier for v0 (not per-routing).
_GEMINI_FALLBACK_MODEL: str = "gemini-2.5-pro"


class LLMProviderConfig(BaseModel):
    """Pydantic-validated subset of ``config/llm.yaml`` ``providers`` block."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    primary: str = Field(default="anthropic")
    fallback_chain: list[str] = Field(default_factory=lambda: ["anthropic_backup", "gemini"])


class LLMCachingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = Field(default=True)
    keep_alive_interval_seconds: int = Field(default=240)


class LLMConfig(BaseModel):
    """Pydantic-validated full ``config/llm.yaml`` shape."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    providers: LLMProviderConfig = Field(default_factory=LLMProviderConfig)
    routing: dict[str, str] = Field(default_factory=dict)
    caching: LLMCachingConfig = Field(default_factory=LLMCachingConfig)
    timeout_seconds: int = Field(default=30)
    max_retries: int = Field(default=3)

    @classmethod
    def from_yaml(cls, path: Path | str) -> LLMConfig:
        """Load config from yaml file (used by ``LLMClient.from_default_config``)."""
        with Path(path).open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        return cls.model_validate(data)


# ---------------------------------------------------------------------------
# Response model
# ---------------------------------------------------------------------------


class LLMResponse(BaseModel):
    """Structured envelope around raw provider response.

    Attributes:
        text: assistant message text (provider-agnostic).
        model: concrete model id used.
        provider: which fallback-chain entry served the call
            (``anthropic_primary`` / ``anthropic_backup`` / ``gemini``).
        prompt_cache_hit: True iff Anthropic returned a cache_read usage hint;
            None when provider does not report cache info (Gemini v0).
        input_tokens / output_tokens: raw usage counters when available.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    model: str
    provider: str
    prompt_cache_hit: bool | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


# ---------------------------------------------------------------------------
# Provider dispatch protocol
# ---------------------------------------------------------------------------


class _ProviderCallable(Protocol):
    async def __call__(
        self,
        *,
        system: str,
        user: str,
        model: str,
        timeout_seconds: int,
        prompt_cache: bool,
    ) -> LLMResponse: ...


@dataclass(frozen=True)
class _ProviderEntry:
    """One slot in the fallback chain.

    ``call`` is a Protocol-typed coroutine the client awaits; tests inject
    fakes here. ``api_key`` is captured lazily — None means "skip this
    provider during dispatch".
    """

    name: str
    call: _ProviderCallable
    api_key: str | None
    anthropic_model_tier_map: dict[str, str] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Public client
# ---------------------------------------------------------------------------


class LLMClient:
    """Async LLM client with Anthropic primary + backup + Gemini fallback.

    Construction:
        Production: ``LLMClient.from_default_config()`` — reads
            ``config/llm.yaml`` and ``.env``-provided API keys.
        Tests: pass a custom ``providers`` list of ``_ProviderEntry``
            instances with fake ``call`` protocol; this avoids real network.

    Public surface:
        ``await client.complete(system=..., user=..., model_tier=...,
        prompt_cache=True)`` returns ``LLMResponse``.
    """

    def __init__(
        self,
        config: LLMConfig,
        providers: list[_ProviderEntry],
    ) -> None:
        self._config = config
        self._providers = providers

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    @classmethod
    def from_default_config(
        cls,
        config_path: Path | str | None = None,
    ) -> LLMClient:
        """Build a client wired to real Anthropic + Gemini SDKs.

        API keys are read from environment variables — never logged.
        Tests should NOT call this; they should construct ``LLMClient``
        directly with fake providers.
        """
        path = Path(config_path) if config_path else _default_config_path()
        config = LLMConfig.from_yaml(path)

        primary_key = os.environ.get("ANTHROPIC_API_KEY")
        backup_key = os.environ.get("ANTHROPIC_BACKUP_API_KEY")
        gemini_key = os.environ.get("GEMINI_API_KEY")

        providers: list[_ProviderEntry] = [
            _ProviderEntry(
                name="anthropic_primary",
                call=_call_anthropic,
                api_key=primary_key,
                anthropic_model_tier_map=dict(_ANTHROPIC_MODEL_MAP),
            ),
            _ProviderEntry(
                name="anthropic_backup",
                call=_call_anthropic,
                api_key=backup_key,
                anthropic_model_tier_map=dict(_ANTHROPIC_MODEL_MAP),
            ),
            _ProviderEntry(
                name="gemini",
                call=_call_gemini,
                api_key=gemini_key,
            ),
        ]
        return cls(config=config, providers=providers)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def complete(
        self,
        *,
        system: str,
        user: str,
        model_tier: str,
        prompt_cache: bool = True,
    ) -> LLMResponse:
        """Dispatch a completion request honoring fallback chain + retries.

        Args:
            system: full system prompt (cacheable for Anthropic).
            user: per-call user prompt (the bias engine serializes inputs here).
            model_tier: yaml ``routing`` key, e.g. ``"daily_bias"``.
            prompt_cache: when True (and Anthropic provider) add ``cache_control``
                ``ephemeral`` block on system prompt (5-min TTL by default).

        Raises:
            LLMClientError: when all providers in the fallback chain fail.
        """
        tier_short = self._resolve_tier(model_tier)
        last_exc: Exception | None = None
        for provider in self._providers:
            if provider.api_key is None:
                logger.debug("Skipping provider %s — no API key", provider.name)
                continue
            model_id = self._resolve_model_id(provider, tier_short)
            for attempt in range(1, self._config.max_retries + 1):
                try:
                    return await provider.call(
                        system=system,
                        user=user,
                        model=model_id,
                        timeout_seconds=self._config.timeout_seconds,
                        prompt_cache=prompt_cache,
                    )
                except _TransientLLMError as exc:
                    last_exc = exc
                    logger.warning(
                        "Provider %s attempt %d/%d failed: %s",
                        provider.name,
                        attempt,
                        self._config.max_retries,
                        exc,
                    )
                    continue
                except Exception as exc:
                    last_exc = exc
                    logger.warning(
                        "Provider %s non-transient failure (escalating): %s",
                        provider.name,
                        exc,
                    )
                    break
            # provider exhausted → walk fallback chain
        raise LLMClientError(f"All providers exhausted (last error: {last_exc!r})") from last_exc

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _resolve_tier(self, model_tier: str) -> str:
        """Map yaml routing tier (``daily_bias``) → short model name (``sonnet``).

        Unknown tiers default to ``sonnet`` so missing routing entries don't
        crash production at 6:00 ET.
        """
        short = self._config.routing.get(model_tier)
        if short is None:
            logger.warning("Unknown model_tier %r — defaulting to sonnet", model_tier)
            return "sonnet"
        return short

    @staticmethod
    def _resolve_model_id(provider: _ProviderEntry, tier_short: str) -> str:
        """Pick concrete model ID for a provider given the short tier name."""
        if provider.anthropic_model_tier_map:
            mapped = provider.anthropic_model_tier_map.get(tier_short)
            if mapped is None:
                logger.warning(
                    "No anthropic model mapping for tier %r — defaulting to sonnet",
                    tier_short,
                )
                return _ANTHROPIC_MODEL_MAP["sonnet"]
            return mapped
        # Gemini path — single model for v0
        return _GEMINI_FALLBACK_MODEL


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class LLMClientError(RuntimeError):
    """All providers in the fallback chain failed."""


class _TransientLLMError(RuntimeError):
    """Internal — provider call should be retried in-place."""


# ---------------------------------------------------------------------------
# Provider implementations (production path only; tests skip these)
# ---------------------------------------------------------------------------


async def _call_anthropic(
    *,
    system: str,
    user: str,
    model: str,
    timeout_seconds: int,
    prompt_cache: bool,
) -> LLMResponse:
    """Real Anthropic Messages API call. Imports SDK lazily.

    This function is exercised in production only. Unit tests provide a
    fake ``call`` protocol via ``_ProviderEntry`` and never reach here.
    """
    try:
        from anthropic import AsyncAnthropic
    except ImportError as exc:  # pragma: no cover — env issue
        raise LLMClientError("anthropic SDK not installed") from exc

    client = AsyncAnthropic(timeout=timeout_seconds)
    system_block: dict[str, Any] = {"type": "text", "text": system}
    if prompt_cache:
        system_block["cache_control"] = {"type": "ephemeral"}

    try:
        message = await asyncio.wait_for(
            client.messages.create(
                model=model,
                max_tokens=4096,
                system=cast(Any, [system_block]),
                messages=[{"role": "user", "content": user}],
            ),
            timeout=timeout_seconds + 5,
        )
    except TimeoutError as exc:  # asyncio.TimeoutError aliases
        raise _TransientLLMError(f"timeout after {timeout_seconds}s") from exc

    text_parts: list[str] = []
    for block in message.content:
        block_type = getattr(block, "type", None)
        if block_type == "text":
            text_parts.append(getattr(block, "text", ""))
    text = "".join(text_parts)

    usage = getattr(message, "usage", None)
    cache_read = getattr(usage, "cache_read_input_tokens", None) if usage is not None else None
    return LLMResponse(
        text=text,
        model=model,
        provider="anthropic",
        prompt_cache_hit=(cache_read is not None and cache_read > 0)
        if cache_read is not None
        else None,
        input_tokens=getattr(usage, "input_tokens", None) if usage is not None else None,
        output_tokens=getattr(usage, "output_tokens", None) if usage is not None else None,
    )


async def _call_gemini(
    *,
    system: str,
    user: str,
    model: str,
    timeout_seconds: int,
    prompt_cache: bool,
) -> LLMResponse:
    """Real Gemini API call. Imports SDK lazily.

    Gemini explicit prompt caching is not used in v0; the parameter is
    accepted only to match the protocol signature.
    """
    try:
        from google import genai
    except ImportError as exc:  # pragma: no cover
        raise LLMClientError("google-genai SDK not installed") from exc

    client = genai.Client()
    contents = f"{system}\n\n---\n\n{user}"
    try:
        response = await asyncio.wait_for(
            asyncio.to_thread(
                client.models.generate_content,
                model=model,
                contents=contents,
            ),
            timeout=timeout_seconds + 5,
        )
    except TimeoutError as exc:
        raise _TransientLLMError(f"timeout after {timeout_seconds}s") from exc

    text = getattr(response, "text", "") or ""
    return LLMResponse(
        text=text,
        model=model,
        provider="gemini",
        prompt_cache_hit=None,
    )


# ---------------------------------------------------------------------------
# Module helpers
# ---------------------------------------------------------------------------


def _default_config_path() -> Path:
    """Locate ``config/llm.yaml`` from the project root."""
    here = Path(__file__).resolve()
    # src/ict_trader/adapters/llm/client.py → repo root is parent[4]
    repo_root = here.parents[4]
    return repo_root / "config" / "llm.yaml"
