"""LLM provider client — DeepSeek primary + Anthropic primary/backup + Gemini fallback.

M2 INN-124 (2026-05-06):
    Implements ``docs/m2/llm_provider_contract.md`` sections 1-10. DeepSeek is the
    primary transport (OpenAI-compatible SDK against
    ``https://api.deepseek.com/v1``). Anthropic primary + backup keys and
    Gemini stay in the fallback chain. The fallback chain order, the
    `LLMResponse.provider` value, and per-call telemetry are now
    yaml-driven and provider-aware.

Routing (per ``config/llm.yaml``):
    daily_bias    → tier ``sonnet`` → DeepSeek ``deepseek-chat`` (or Anthropic Sonnet on fallback)
    weekly_bias   → tier ``opus``   → DeepSeek ``deepseek-reasoner`` / Anthropic Opus
    session_bias  → tier ``sonnet``
    orderflow     → tier ``haiku``  → DeepSeek ``deepseek-chat`` / Anthropic Haiku

Per-provider retry (transient errors / timeouts) is bounded by
``LLMConfig.max_retries`` (default 3 from yaml). On retry exhaustion we
escalate to the next provider in the fallback chain. Empty-text
responses are treated as transient (spec §5 invariant).

This module deliberately avoids importing ``anthropic`` / ``openai`` /
``google.genai`` at the top level so unit tests can monkey-patch the
dispatch protocol without pulling in real SDKs (and so a missing dep on
a dev box does not break import). The real SDK calls are encapsulated in
``_call_deepseek``, ``_call_anthropic``, ``_call_gemini`` which are only
entered when an actual provider call happens (production path, not unit
tests).

Decision #21 + spec §1 reference:
    The client is a transport — it MUST NOT inject quality modifiers
    into the prompt. The bias engine owns the prompt content; the
    client only routes / retries / parses transport errors / emits
    structured telemetry.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol, cast
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field

from ict_trader.storage.types import LLMCallLogEntry

logger = logging.getLogger(__name__)


# ``LLMCallLogWriter`` persists one ``llm_call_log`` row per provider call.
# The client builds the entry from the response + telemetry and awaits the
# writer; daemon-mode wires it to a real ``LLMCallLogRepo`` while unit
# tests inject a no-op (None) so the in-memory client path stays free of
# storage dependencies.
LLMCallLogWriter = Callable[[LLMCallLogEntry], Awaitable[None]]


# ---------------------------------------------------------------------------
# Per-provider tier → concrete model id maps (spec §4.2)
# ---------------------------------------------------------------------------


# Patrick CLAUDE.md guidance: current-generation Claude (4.6/4.7 era).
# Daily/Session bias → Sonnet 4.6; Weekly → Opus 4; Orderflow → Haiku 4.
_ANTHROPIC_MODEL_MAP: dict[str, str] = {
    "opus": "claude-opus-4-1",
    "sonnet": "claude-sonnet-4-6",
    "haiku": "claude-haiku-4",
}

# DeepSeek v0 only exposes ``deepseek-chat`` and ``deepseek-reasoner``
# on the public OpenAI-compatible endpoint. ``haiku`` reuses
# ``deepseek-chat`` because DeepSeek's per-token price is already well
# below Anthropic Haiku — splitting tier here yields no real savings.
_DEEPSEEK_MODEL_MAP: dict[str, str] = {
    # Patrick 2026-05-07: 全 tier 切到 DeepSeek v4 pro (latest production model).
    "opus": "deepseek-v4-pro",
    "sonnet": "deepseek-v4-pro",
    "haiku": "deepseek-v4-pro",
}

# Gemini fallback model — single tier for v0 (not per-routing).
_GEMINI_FALLBACK_MODEL: str = "gemini-2.5-pro"


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


class LLMProviderConfig(BaseModel):
    """Pydantic-validated subset of ``config/llm.yaml`` ``providers`` block.

    Spec §4.3 locks the legal name set to
    ``{deepseek, anthropic_primary, anthropic_backup, gemini}``; any other
    name is rejected at validation time so a typo in yaml fails fast
    instead of silently producing an empty fallback chain.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    primary: str = Field(default="deepseek")
    fallback_chain: list[str] = Field(
        default_factory=lambda: ["anthropic_primary", "anthropic_backup", "gemini"]
    )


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
# Pricing table (INN-193 — cost_usd audit field)
# ---------------------------------------------------------------------------


_PRICING_PER_MILLION: Decimal = Decimal("1000000")


class _TierPricing(BaseModel):
    """One ``provider × tier_short`` pricing slot.

    ``input_per_million`` / ``output_per_million`` are USD charged per
    1,000,000 tokens. ``Decimal`` (stored as ``str`` for yaml safety) so
    cost arithmetic is reproducible per-cent — float would drift on
    long-running paper sessions and break SD2 acceptance ledger checks.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    input_per_million: Decimal
    output_per_million: Decimal


class LLMPricingTable(BaseModel):
    """``config/llm_pricing.yaml`` shape — provider → tier_short → price slot.

    ``anthropic_primary`` and ``anthropic_backup`` keys mirror the
    provider registry (spec §3) so cost lookup uses
    ``LLMResponse.provider`` directly without aliasing.
    """

    model_config = ConfigDict(extra="allow", frozen=True)

    table: dict[str, dict[str, _TierPricing]] = Field(default_factory=dict)

    @classmethod
    def from_yaml(cls, path: Path | str) -> LLMPricingTable:
        """Load pricing from yaml file. Missing file → empty table.

        Empty table means every cost computation returns ``None`` and a
        warning is logged on first miss; callers (LLMClient) treat that
        as ``cost_usd = NULL`` rather than failing the LLM call.
        """
        p = Path(path)
        if not p.exists():
            logger.warning("Pricing file %s missing — cost_usd will be NULL", p)
            return cls(table={})
        with p.open(encoding="utf-8") as fh:
            raw = yaml.safe_load(fh) or {}
        if not isinstance(raw, dict):
            raise LLMClientError(f"Pricing yaml {p} top-level must be a mapping")
        parsed: dict[str, dict[str, _TierPricing]] = {}
        for provider_name, tiers in raw.items():
            if not isinstance(tiers, dict):
                raise LLMClientError(
                    f"Pricing yaml {p}: provider {provider_name!r} must map tier→price"
                )
            parsed[provider_name] = {
                tier: _TierPricing.model_validate(price)
                for tier, price in tiers.items()
            }
        return cls(table=parsed)

    def lookup(self, provider: str, tier_short: str) -> _TierPricing | None:
        """Return pricing slot or ``None`` when provider/tier missing."""
        provider_table = self.table.get(provider)
        if provider_table is None:
            return None
        return provider_table.get(tier_short)


def compute_cost_usd(
    *,
    pricing: LLMPricingTable,
    provider: str,
    tier_short: str,
    input_tokens: int | None,
    output_tokens: int | None,
) -> Decimal | None:
    """Cost arithmetic per ``llm_provider_contract.md`` §7 cost calc.

    Returns ``None`` when:
        - input_tokens or output_tokens is None (provider didn't report),
        - or the pricing table has no entry for ``(provider, tier_short)``.

    A missing pricing entry logs a warning at most once per process per
    ``(provider, tier_short)`` pair so noisy production doesn't drown
    real LLM call logs in cost-table reminders.
    """
    if input_tokens is None or output_tokens is None:
        return None
    slot = pricing.lookup(provider, tier_short)
    if slot is None:
        _warn_missing_pricing_once(provider, tier_short)
        return None
    return (
        Decimal(input_tokens) * slot.input_per_million
        + Decimal(output_tokens) * slot.output_per_million
    ) / _PRICING_PER_MILLION


_WARNED_MISSING_PRICING: set[tuple[str, str]] = set()


def _warn_missing_pricing_once(provider: str, tier_short: str) -> None:
    """De-duped warning for missing ``provider × tier`` pricing slot."""
    key = (provider, tier_short)
    if key in _WARNED_MISSING_PRICING:
        return
    _WARNED_MISSING_PRICING.add(key)
    logger.warning(
        "No pricing entry for provider=%s tier=%s — cost_usd will be NULL "
        "(patch config/llm_pricing.yaml to enable cost tracking)",
        provider,
        tier_short,
    )


def _default_pricing_path() -> Path:
    """Locate ``config/llm_pricing.yaml`` from the project root."""
    here = Path(__file__).resolve()
    repo_root = here.parents[4]
    return repo_root / "config" / "llm_pricing.yaml"


def load_pricing_table(path: Path | str | None = None) -> LLMPricingTable:
    """Public entry point — resolve path then delegate to ``from_yaml``."""
    return LLMPricingTable.from_yaml(path if path is not None else _default_pricing_path())


# ---------------------------------------------------------------------------
# Response model
# ---------------------------------------------------------------------------


class LLMResponse(BaseModel):
    """Structured envelope around raw provider response (spec §2).

    Attributes:
        text: assistant message text (provider-agnostic).
        model: concrete model id used.
        provider: which fallback-chain entry served the call. Spec §3
            registry: ``deepseek`` / ``anthropic_primary`` /
            ``anthropic_backup`` / ``gemini``.
        prompt_cache_hit: True iff Anthropic returned a cache_read usage
            hint; ``None`` when the provider does not report cache info
            (DeepSeek v0, Gemini v0).
        input_tokens / output_tokens: raw usage counters when available;
            ``None`` (not ``0``) when the provider doesn't report.
        message_id: provider response id verbatim — DeepSeek/Anthropic
            ``response.id``, Gemini ``response.response_id`` — used as
            audit pointer back to the vendor side. ``None`` when the
            provider does not return one (older Gemini SDK versions).
            INN-193: surfaced for ``llm_call_log.message_id`` + SD2 audit.
        cost_usd: input × input_price + output × output_price per
            ``config/llm_pricing.yaml`` (USD). ``None`` when token usage
            is unknown or the provider/tier pair is missing from the
            pricing table. Decimal for ledger-grade precision.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    model: str
    provider: str
    prompt_cache_hit: bool | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    message_id: str | None = None
    cost_usd: Decimal | None = None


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
    fakes here. ``api_key`` is captured lazily — ``None`` means "skip this
    provider during dispatch". ``tier_model_map`` maps the short tier
    (``opus`` / ``sonnet`` / ``haiku``) to a concrete provider model id;
    when the map is empty (e.g. Gemini single-model) ``default_model``
    is used instead.
    """

    name: str
    call: _ProviderCallable
    api_key: str | None
    default_model: str
    tier_model_map: dict[str, str] = field(default_factory=dict)


# Spec §3 provider registry — single source of truth for env var names
# and SDK transport factories. ``LLMClient.from_default_config`` walks
# ``providers.primary`` + ``providers.fallback_chain`` and builds entries
# via this table; an unknown name fails fast at startup rather than
# silently producing an empty chain.
def _build_anthropic_entry(provider_name: str, env_key: str) -> _ProviderEntry:
    api_key = os.environ.get(env_key)
    return _ProviderEntry(
        name=provider_name,
        call=_make_anthropic_callable(provider_name),
        api_key=api_key,
        default_model=_ANTHROPIC_MODEL_MAP["sonnet"],
        tier_model_map=dict(_ANTHROPIC_MODEL_MAP),
    )


def _build_deepseek_entry() -> _ProviderEntry:
    return _ProviderEntry(
        name="deepseek",
        call=_call_deepseek,
        api_key=os.environ.get("DEEPSEEK_API_KEY"),
        default_model=_DEEPSEEK_MODEL_MAP["sonnet"],
        tier_model_map=dict(_DEEPSEEK_MODEL_MAP),
    )


def _build_gemini_entry() -> _ProviderEntry:
    return _ProviderEntry(
        name="gemini",
        call=_call_gemini,
        api_key=os.environ.get("GEMINI_API_KEY"),
        default_model=_GEMINI_FALLBACK_MODEL,
        tier_model_map={},
    )


_PROVIDER_FACTORIES: dict[str, Callable[[], _ProviderEntry]] = {
    "deepseek": _build_deepseek_entry,
    "anthropic_primary": lambda: _build_anthropic_entry(
        "anthropic_primary", "ANTHROPIC_API_KEY"
    ),
    "anthropic_backup": lambda: _build_anthropic_entry(
        "anthropic_backup", "ANTHROPIC_BACKUP_API_KEY"
    ),
    "gemini": _build_gemini_entry,
}


# ---------------------------------------------------------------------------
# Public client
# ---------------------------------------------------------------------------


class LLMClient:
    """Async LLM client with DeepSeek primary + Anthropic + Gemini fallback.

    Construction:
        Production: ``LLMClient.from_default_config()`` — reads
            ``config/llm.yaml`` + ``providers.primary`` /
            ``fallback_chain`` and assembles ``_ProviderEntry`` slots in
            that order from ``_PROVIDER_FACTORIES``.
        Tests: pass a custom ``providers`` list of ``_ProviderEntry``
            instances with fake ``call`` protocol; this avoids real
            network and lets each test pin a deterministic chain.

    Public surface:
        ``await client.complete(system=..., user=..., model_tier=...,
        prompt_cache=True)`` returns ``LLMResponse``.
    """

    def __init__(
        self,
        config: LLMConfig,
        providers: list[_ProviderEntry],
        pricing: LLMPricingTable | None = None,
        call_log_writer: LLMCallLogWriter | None = None,
    ) -> None:
        self._config = config
        self._providers = providers
        # Pricing is lazy: tests construct ``LLMClient(...)`` without a
        # pricing table and get ``cost_usd=None`` for free. Production
        # path (``from_default_config``) populates it from yaml.
        self._pricing = pricing if pricing is not None else LLMPricingTable(table={})
        # ``call_log_writer`` is only set on the daemon path. Unit tests and
        # one-shot CLIs leave it ``None`` so the client stays a pure transport.
        # Daemon wires it to ``LLMCallLogRepo.append`` so every real LLM call
        # produces one ``llm_call_log`` row (M2 INN-196 evidence requirement).
        self._call_log_writer = call_log_writer

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    @classmethod
    def from_default_config(
        cls,
        config_path: Path | str | None = None,
        pricing_path: Path | str | None = None,
        call_log_writer: LLMCallLogWriter | None = None,
    ) -> LLMClient:
        """Build a client wired to real SDKs in yaml-declared order.

        ``config/llm.yaml`` ``providers.primary`` is taken as the first
        chain entry, then each name in ``providers.fallback_chain`` is
        appended in order. Each name must appear in
        ``_PROVIDER_FACTORIES`` (spec §3 registry) — an unknown name
        raises ``LLMClientError`` so a yaml typo fails fast instead of
        silently producing an empty / shorter chain.

        ``pricing_path`` defaults to ``config/llm_pricing.yaml`` (INN-193).
        Missing file is non-fatal — ``cost_usd`` simply stays ``None``.

        API keys are read from environment variables — never logged.
        Tests should NOT call this; they should construct ``LLMClient``
        directly with fake providers.
        """
        path = Path(config_path) if config_path else _default_config_path()
        config = LLMConfig.from_yaml(path)

        ordered_names = [config.providers.primary, *config.providers.fallback_chain]
        seen: set[str] = set()
        providers: list[_ProviderEntry] = []
        for provider_name in ordered_names:
            if provider_name in seen:
                logger.warning(
                    "Duplicate provider %r in chain — keeping first occurrence",
                    provider_name,
                )
                continue
            factory = _PROVIDER_FACTORIES.get(provider_name)
            if factory is None:
                raise LLMClientError(
                    f"Unknown provider name in config: {provider_name!r}. "
                    f"Legal names: {sorted(_PROVIDER_FACTORIES)}"
                )
            providers.append(factory())
            seen.add(provider_name)
        pricing = load_pricing_table(pricing_path)
        return cls(
            config=config,
            providers=providers,
            pricing=pricing,
            call_log_writer=call_log_writer,
        )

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
        correlation_id: UUID | None = None,
    ) -> LLMResponse:
        """Dispatch a completion request honoring fallback chain + retries.

        Args:
            system: full system prompt (cacheable for Anthropic).
            user: per-call user prompt (the bias engine serializes
                inputs here).
            model_tier: yaml ``routing`` key, e.g. ``"daily_bias"``.
            prompt_cache: when True (and Anthropic provider) add
                ``cache_control`` ``ephemeral`` block on system prompt
                (5-min TTL by default). DeepSeek/Gemini transports
                ignore this flag (spec §6 v0 policy).

        Raises:
            LLMClientError: when all providers in the fallback chain fail.

        Per spec §7 every successful call emits a structured ``llm.call``
        log event; every retry / fallback-skip emits ``llm.call_failed``.
        """
        tier_short = self._resolve_tier(model_tier)
        last_exc: Exception | None = None
        for fallback_index, provider in enumerate(self._providers):
            if provider.api_key is None:
                logger.debug("Skipping provider %s — no API key", provider.name)
                continue
            model_id = self._resolve_model_id(provider, tier_short)
            for attempt in range(1, self._config.max_retries + 1):
                start = time.monotonic()
                try:
                    response = await provider.call(
                        system=system,
                        user=user,
                        model=model_id,
                        timeout_seconds=self._config.timeout_seconds,
                        prompt_cache=prompt_cache,
                    )
                except _TransientLLMError as exc:
                    last_exc = exc
                    latency_ms = int((time.monotonic() - start) * 1000)
                    _emit_llm_call_failed(
                        provider=provider.name,
                        model=model_id,
                        model_tier=model_tier,
                        latency_ms=latency_ms,
                        attempt=attempt,
                        fallback_index=fallback_index,
                        error=exc,
                    )
                    await self._persist_call_log_failed(
                        provider=provider.name,
                        model=model_id,
                        model_tier=model_tier,
                        tier_short=tier_short,
                        latency_ms=latency_ms,
                        attempt=attempt,
                        fallback_index=fallback_index,
                        error=exc,
                        correlation_id=correlation_id,
                    )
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
                    latency_ms = int((time.monotonic() - start) * 1000)
                    _emit_llm_call_failed(
                        provider=provider.name,
                        model=model_id,
                        model_tier=model_tier,
                        latency_ms=latency_ms,
                        attempt=attempt,
                        fallback_index=fallback_index,
                        error=exc,
                    )
                    await self._persist_call_log_failed(
                        provider=provider.name,
                        model=model_id,
                        model_tier=model_tier,
                        tier_short=tier_short,
                        latency_ms=latency_ms,
                        attempt=attempt,
                        fallback_index=fallback_index,
                        error=exc,
                        correlation_id=correlation_id,
                    )
                    logger.warning(
                        "Provider %s non-transient failure (escalating): %s",
                        provider.name,
                        exc,
                    )
                    break
                else:
                    latency_ms = int((time.monotonic() - start) * 1000)
                    response = self._enrich_with_cost(
                        response=response, tier_short=tier_short
                    )
                    _emit_llm_call_success(
                        response=response,
                        model_tier=model_tier,
                        tier_short=tier_short,
                        latency_ms=latency_ms,
                        attempt=attempt,
                        fallback_index=fallback_index,
                    )
                    await self._persist_call_log_success(
                        response=response,
                        model_tier=model_tier,
                        tier_short=tier_short,
                        latency_ms=latency_ms,
                        attempt=attempt,
                        fallback_index=fallback_index,
                        correlation_id=correlation_id,
                    )
                    return response
            # provider exhausted → walk fallback chain
        raise LLMClientError(
            f"All providers exhausted (last error: {last_exc!r})"
        ) from last_exc

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _resolve_tier(self, model_tier: str) -> str:
        """Map yaml routing tier (``daily_bias``) → short model name (``sonnet``).

        Unknown tiers default to ``sonnet`` so missing routing entries
        don't crash production at 6:00 ET.
        """
        short = self._config.routing.get(model_tier)
        if short is None:
            logger.warning("Unknown model_tier %r — defaulting to sonnet", model_tier)
            return "sonnet"
        return short

    def _enrich_with_cost(
        self, *, response: LLMResponse, tier_short: str
    ) -> LLMResponse:
        """Stamp ``cost_usd`` onto the response after a successful provider call.

        INN-193: providers transports populate ``message_id`` /
        ``input_tokens`` / ``output_tokens`` from the raw SDK response
        but do **not** know the pricing table — that lookup happens
        once at the client level so swapping pricing yaml is a single
        config change. When ``cost_usd`` is already populated by the
        transport (e.g. cache-hit replays carrying a fixed pre-computed
        cost) we keep the existing value to preserve audit fidelity.
        """
        if response.cost_usd is not None:
            return response
        cost = compute_cost_usd(
            pricing=self._pricing,
            provider=response.provider,
            tier_short=tier_short,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
        )
        if cost is None:
            return response
        return response.model_copy(update={"cost_usd": cost})

    async def _persist_call_log_success(
        self,
        *,
        response: LLMResponse,
        model_tier: str,
        tier_short: str,
        latency_ms: int,
        attempt: int,
        fallback_index: int,
        correlation_id: UUID | None = None,
    ) -> None:
        """Persist a successful provider call to ``llm_call_log`` (best-effort).

        DB / repo failures are logged but never propagate — a transient PG
        hiccup must not turn a successful LLM call into a daemon-side error.
        """

        if self._call_log_writer is None:
            return
        entry = LLMCallLogEntry(
            event="llm.call",
            provider=response.provider,
            model=response.model,
            model_tier=model_tier,
            tier_short=tier_short,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            prompt_cache_hit=response.prompt_cache_hit,
            latency_ms=latency_ms,
            attempt=attempt,
            fallback_index=fallback_index,
            message_id=response.message_id,
            cost_usd=response.cost_usd,
            correlation_id=correlation_id,
            recorded_at=datetime.now(UTC),
        )
        try:
            await self._call_log_writer(entry)
        except Exception:
            logger.exception(
                "llm_call_log_writer_failed event=llm.call provider=%s",
                response.provider,
            )

    async def _persist_call_log_failed(
        self,
        *,
        provider: str,
        model: str,
        model_tier: str,
        tier_short: str,
        latency_ms: int,
        attempt: int,
        fallback_index: int,
        error: BaseException,
        correlation_id: UUID | None = None,
    ) -> None:
        """Persist a failed provider call to ``llm_call_log`` (best-effort).

        ``error_message`` is truncated to 512 chars and stripped of provider
        api keys via the storage layer's ``redact_secret_substrings`` helper
        upstream where the secret list is known; here we record only the
        repr so the row contract stays satisfied.
        """

        if self._call_log_writer is None:
            return
        error_message = repr(error)
        if len(error_message) > 512:
            error_message = error_message[:512]
        entry = LLMCallLogEntry(
            event="llm.call_failed",
            provider=provider,
            model=model,
            model_tier=model_tier,
            tier_short=tier_short,
            latency_ms=latency_ms,
            attempt=attempt,
            fallback_index=fallback_index,
            error_class=type(error).__name__,
            error_message=error_message,
            correlation_id=correlation_id,
            recorded_at=datetime.now(UTC),
        )
        try:
            await self._call_log_writer(entry)
        except Exception:
            logger.exception(
                "llm_call_log_writer_failed event=llm.call_failed provider=%s",
                provider,
            )

    @staticmethod
    def _resolve_model_id(provider: _ProviderEntry, tier_short: str) -> str:
        """Pick concrete model id for a provider given the short tier name.

        Provider with a populated ``tier_model_map`` (DeepSeek, Anthropic)
        looks up ``tier_short``; on miss it falls back to the provider's
        ``default_model`` so an unknown tier doesn't crash but is logged.
        Single-model providers (Gemini v0) always use ``default_model``.
        """
        if provider.tier_model_map:
            mapped = provider.tier_model_map.get(tier_short)
            if mapped is not None:
                return mapped
            logger.warning(
                "No model mapping for tier %r on provider %s — using default %s",
                tier_short,
                provider.name,
                provider.default_model,
            )
        return provider.default_model


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class LLMClientError(RuntimeError):
    """All providers in the fallback chain failed."""


class _TransientLLMError(RuntimeError):
    """Internal — provider call should be retried in-place."""


# ---------------------------------------------------------------------------
# Telemetry (spec §7)
# ---------------------------------------------------------------------------


def _emit_llm_call_success(
    *,
    response: LLMResponse,
    model_tier: str,
    tier_short: str,
    latency_ms: int,
    attempt: int,
    fallback_index: int,
) -> None:
    """Emit a structured ``llm.call`` log event per spec §7.

    The event payload is attached to the log record's ``extra`` field
    under the ``llm_event`` key so structured logging adapters
    (structlog / OTel handler) can lift it without re-parsing the
    message string. ``api_key`` and prompt content are never included.

    INN-193: ``message_id`` (provider response.id verbatim) and
    ``cost_usd`` (Decimal stringified for log JSON safety) join the
    payload so SD2 acceptance has direct query evidence per call.
    """
    payload: dict[str, Any] = {
        "event": "llm.call",
        "provider": response.provider,
        "model": response.model,
        "model_tier": model_tier,
        "tier_short": tier_short,
        "input_tokens": response.input_tokens,
        "output_tokens": response.output_tokens,
        "prompt_cache_hit": response.prompt_cache_hit,
        "latency_ms": latency_ms,
        "attempt": attempt,
        "fallback_index": fallback_index,
        "message_id": response.message_id,
        "cost_usd": str(response.cost_usd) if response.cost_usd is not None else None,
    }
    logger.info("llm.call", extra={"llm_event": payload})


def _emit_llm_call_failed(
    *,
    provider: str,
    model: str,
    model_tier: str,
    latency_ms: int,
    attempt: int,
    fallback_index: int,
    error: BaseException,
) -> None:
    """Emit a structured ``llm.call_failed`` log event per spec §7.1."""
    payload: dict[str, Any] = {
        "event": "llm.call_failed",
        "provider": provider,
        "model": model,
        "model_tier": model_tier,
        "input_tokens": None,
        "output_tokens": None,
        "prompt_cache_hit": None,
        "latency_ms": latency_ms,
        "attempt": attempt,
        "fallback_index": fallback_index,
        "error_class": type(error).__name__,
        "error_message": str(error),
    }
    logger.info("llm.call_failed", extra={"llm_event": payload})


# ---------------------------------------------------------------------------
# Provider implementations (production path only; tests skip these)
# ---------------------------------------------------------------------------


def _make_anthropic_callable(provider_name: str) -> _ProviderCallable:
    """Bind ``provider_name`` (``anthropic_primary`` / ``_backup``) into the
    transport closure so the returned ``LLMResponse.provider`` precisely
    identifies which key served the call (spec §3).
    """

    async def _call(
        *,
        system: str,
        user: str,
        model: str,
        timeout_seconds: int,
        prompt_cache: bool,
    ) -> LLMResponse:
        return await _call_anthropic(
            system=system,
            user=user,
            model=model,
            timeout_seconds=timeout_seconds,
            prompt_cache=prompt_cache,
            provider_name=provider_name,
        )

    return _call


async def _call_anthropic(
    *,
    system: str,
    user: str,
    model: str,
    timeout_seconds: int,
    prompt_cache: bool,
    provider_name: str = "anthropic_primary",
) -> LLMResponse:
    """Real Anthropic Messages API call. Imports SDK lazily.

    ``provider_name`` is supplied by the closure built in
    ``_make_anthropic_callable`` so the response carries the exact
    ``anthropic_primary`` / ``anthropic_backup`` registry name (spec §3).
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
    if not text:
        # spec §5 invariant — empty body must trigger retry / fallback,
        # not be returned as success.
        raise _TransientLLMError(f"{provider_name} returned empty text")

    usage = getattr(message, "usage", None)
    cache_read = getattr(usage, "cache_read_input_tokens", None) if usage is not None else None
    message_id = getattr(message, "id", None)
    return LLMResponse(
        text=text,
        model=model,
        provider=provider_name,
        prompt_cache_hit=(cache_read is not None and cache_read > 0)
        if cache_read is not None
        else None,
        input_tokens=getattr(usage, "input_tokens", None) if usage is not None else None,
        output_tokens=getattr(usage, "output_tokens", None) if usage is not None else None,
        message_id=message_id if isinstance(message_id, str) and message_id else None,
    )


async def _call_deepseek(
    *,
    system: str,
    user: str,
    model: str,
    timeout_seconds: int,
    prompt_cache: bool,
) -> LLMResponse:
    """Real DeepSeek call via OpenAI-compatible SDK. Imports SDK lazily.

    Spec §6 v0 policy: ``prompt_cache`` is accepted to satisfy the
    Protocol but ignored — DeepSeek does not expose a ``cache_control``
    marker and runs server-side prefix caching transparently. The
    returned ``LLMResponse.prompt_cache_hit`` is therefore always
    ``None``.

    Spec §2 invariants honored:
        - ``provider`` field is the literal ``"deepseek"`` (spec §3).
        - ``input_tokens`` / ``output_tokens`` are ``None`` when usage
          is absent (vs ``0`` when the SDK reports zero).
        - Empty assistant text raises ``_TransientLLMError`` so the
          fallback chain takes over.
        - SDK rate-limit / 5xx / connection errors → ``_TransientLLMError``;
          4xx auth / billing / bad request bubble up as non-transient and
          escalate to the next provider without retry.
    """
    try:
        import openai
        from openai import AsyncOpenAI
    except ImportError as exc:  # pragma: no cover — env issue
        raise LLMClientError("openai SDK not installed") from exc

    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        # Belt-and-suspenders: dispatcher already skips entries with
        # ``api_key=None``, but if the env var was unset between
        # construction and call we must fail fast rather than send a
        # plaintext key-less request.
        raise LLMClientError("DEEPSEEK_API_KEY not set")

    _ = prompt_cache  # accepted to satisfy protocol; intentionally unused (spec §6)

    client = AsyncOpenAI(
        api_key=api_key,
        base_url="https://api.deepseek.com/v1",
        timeout=timeout_seconds,
    )

    try:
        response = await asyncio.wait_for(
            client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                max_tokens=4096,
            ),
            timeout=timeout_seconds + 5,
        )
    except TimeoutError as exc:
        raise _TransientLLMError(f"timeout after {timeout_seconds}s") from exc
    except (
        openai.APIConnectionError,
        openai.RateLimitError,
        openai.InternalServerError,
    ) as exc:
        raise _TransientLLMError(f"deepseek transient: {type(exc).__name__}") from exc

    choices = getattr(response, "choices", None) or []
    if not choices:
        raise _TransientLLMError("deepseek returned no choices")
    message = getattr(choices[0], "message", None)
    text = getattr(message, "content", None) or "" if message is not None else ""
    if not text:
        raise _TransientLLMError("deepseek returned empty text")

    usage = getattr(response, "usage", None)
    input_tokens = getattr(usage, "prompt_tokens", None) if usage is not None else None
    output_tokens = getattr(usage, "completion_tokens", None) if usage is not None else None
    message_id = getattr(response, "id", None)

    return LLMResponse(
        text=text,
        model=model,
        provider="deepseek",
        prompt_cache_hit=None,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        message_id=message_id if isinstance(message_id, str) and message_id else None,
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

    _ = prompt_cache  # accepted to satisfy protocol; intentionally unused (spec §6)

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
    if not text:
        raise _TransientLLMError("gemini returned empty text")
    # Gemini SDK names the audit id ``response_id``; older versions
    # expose ``response.id`` instead. Take whichever is a non-empty
    # string so the audit trail captures the vendor-side reference.
    raw_id = getattr(response, "response_id", None) or getattr(response, "id", None)
    message_id = raw_id if isinstance(raw_id, str) and raw_id else None
    usage = getattr(response, "usage_metadata", None)
    input_tokens = (
        getattr(usage, "prompt_token_count", None) if usage is not None else None
    )
    output_tokens = (
        getattr(usage, "candidates_token_count", None) if usage is not None else None
    )
    return LLMResponse(
        text=text,
        model=model,
        provider="gemini",
        prompt_cache_hit=None,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        message_id=message_id,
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
