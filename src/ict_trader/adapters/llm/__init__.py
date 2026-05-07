"""LLM provider adapter and local recorded-response boundaries.

Sprint 1.B (Phase 7 Daily Bias v0, 2026-04-29):
    Thin async client that routes to Anthropic primary + backup key, with
    Gemini as last-resort fallback. Bias engines (`bias_engine/`) consume
    this through ``LLMClient.complete(...)``.

M1 recorded response boundary:
    Fake / recorded local LLM responses must enter planning only through
    structured validation into ``ProfileNarrativeInput``. The recorded
    boundary never calls a provider.
"""

from .client import (
    LLMCachingConfig,
    LLMClient,
    LLMClientError,
    LLMConfig,
    LLMPricingTable,
    LLMProviderConfig,
    LLMResponse,
    compute_cost_usd,
    load_pricing_table,
)
from .offline_orchestration import (
    OfflineLLMNarrativePlanAttempt,
    OfflineLLMNarrativePlanResult,
    orchestrate_offline_llm_narrative_plan,
)
from .provider_preflight import (
    OFFLINE_LLM_PROVIDER_PREFLIGHT_SCHEMA_VERSION,
    OFFLINE_LLM_REDACTION_SENTINEL,
    OfflineLLMProviderPreflight,
    OfflineLLMProviderPreflightLike,
    OfflineLLMProviderPreflightResult,
    preflight_offline_llm_provider_fixture,
)
from .recorded_response import (
    RECORDED_LLM_NARRATIVE_PROMPT_SCHEMA_VERSION,
    RECORDED_LLM_NARRATIVE_SCHEMA_VERSION,
    RecordedLLMNarrativePrompt,
    RecordedLLMNarrativePromptLike,
    RecordedLLMNarrativePayload,
    RecordedLLMNarrativeRejectionCode,
    RecordedLLMNarrativeResponse,
    RecordedLLMNarrativeResponseLike,
    RecordedLLMNarrativeValidationResult,
    RecordedLLMResponseSource,
    build_trading_plan_from_recorded_llm_response,
    validate_recorded_llm_narrative_response,
)

__all__ = [
    "LLMCachingConfig",
    "LLMClient",
    "LLMClientError",
    "LLMConfig",
    "LLMPricingTable",
    "LLMProviderConfig",
    "LLMResponse",
    "compute_cost_usd",
    "load_pricing_table",
    "OFFLINE_LLM_PROVIDER_PREFLIGHT_SCHEMA_VERSION",
    "OFFLINE_LLM_REDACTION_SENTINEL",
    "OfflineLLMProviderPreflight",
    "OfflineLLMProviderPreflightLike",
    "OfflineLLMProviderPreflightResult",
    "OfflineLLMNarrativePlanAttempt",
    "OfflineLLMNarrativePlanResult",
    "RECORDED_LLM_NARRATIVE_PROMPT_SCHEMA_VERSION",
    "RECORDED_LLM_NARRATIVE_SCHEMA_VERSION",
    "RecordedLLMNarrativePrompt",
    "RecordedLLMNarrativePromptLike",
    "RecordedLLMNarrativePayload",
    "RecordedLLMNarrativeRejectionCode",
    "RecordedLLMNarrativeResponse",
    "RecordedLLMNarrativeResponseLike",
    "RecordedLLMNarrativeValidationResult",
    "RecordedLLMResponseSource",
    "build_trading_plan_from_recorded_llm_response",
    "orchestrate_offline_llm_narrative_plan",
    "preflight_offline_llm_provider_fixture",
    "validate_recorded_llm_narrative_response",
]
