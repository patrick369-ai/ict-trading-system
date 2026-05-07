"""Bias Engine — LLM-backed HTF / Daily / Session / Weekly / Intraday bias inference.

Sprint 1.B v0 (2026-04-29):
    Daily Bias engine wired to ``adapters.llm.LLMClient``.

M2 INN-160 (2026-05-07):
    Weekly Bias engine added (B1 EXEC).

M2 INN-161 (2026-05-07):
    Session Bias engine added (B2 EXEC).

M2 INN-162 (2026-05-07):
    Intraday Profile Bias engine added (B3 EXEC). ``SessionEnum`` /
    ``SessionSummary`` are exported from both ``session`` and
    ``intraday`` modules with structurally-identical Pydantic shape;
    consolidation into a shared module is a follow-up CCR.

M2 INN-163 (2026-05-07):
    NarrativeAggregator added (B4 EXEC) — pure-function aggregator that
    consumes the 4 BiasOutput envelopes and produces a single
    ``MarketNarrative`` per ``docs/m2/bias_layer_contract.md`` §7.
"""

from .aggregator import (
    AGGREGATOR_VERSION,
    AggregatorConfig,
    NarrativeAggregator,
)
from .daily import (
    BiasDirection,
    DailyBiasEngine,
    DailyBiasInput,
    DailyBiasOutput,
    ExpectedDayType,
    FVGSnapshot,
    LiquidityPoolSnapshot,
    OBSnapshot,
)

# Note: ``MIN_M15_CANDLES`` exists in both ``session`` (80) and
# ``intraday`` (24). The package-level export reflects intraday's value
# (24) because ``test_intraday_bias_engine.py`` imports it from the
# package and uses it as the intraday pre-flight gate. Session's
# internal pre-flight uses its module-local constant (80) unaffected.
from .intraday import (
    ALLOWED_ENTRY_MODELS,
    DAILY_BIAS_MISSING_CONF_CAP,
    DAILY_BIAS_STALE_CONF_CAP,
    HTF_DISAGREEMENT_CONF_CAP,
    INTRADAY_BIAS_DEFAULT_PROMPT,
    INTRADAY_BIAS_ENGINE_NAME,
    INTRADAY_BIAS_ENGINE_VERSION,
    INTRADAY_BIAS_MODEL_TIER,
    MIN_M15_CANDLES,
    WEEKLY_BIAS_MISSING_CONF_CAP,
    WEEKLY_PROFILE_MISALIGNMENT_CONF_CAP,
    IntradayBiasEngine,
    IntradayBiasInput,
    IntradayBiasOutput,
    MatchedDailyProfile,
    SessionEnum,
    SessionSummary,
    WeekdayEnum,
    WeekdayProfile,
)
from .session import (
    DAILY_BIAS_MISSING_CONFIDENCE_CAP,
    SESSION_BIAS_DEFAULT_PROMPT,
    SESSION_BIAS_ENGINE_NAME,
    SESSION_BIAS_ENGINE_VERSION,
    SESSION_BIAS_MODEL_TIER,
    PriorSessionCharacter,
    SessionBiasEngine,
    SessionBiasInput,
    SessionBiasOutput,
    SwingSide,
    WickGradientSnapshot,
)
from .weekly import (
    MIN_WEEKLY_CANDLES,
    PROFILE_MATCH_MIN_CONFIDENCE,
    WEEKLY_BIAS_DEFAULT_PROMPT,
    WEEKLY_BIAS_ENGINE_NAME,
    WEEKLY_BIAS_ENGINE_VERSION,
    WEEKLY_BIAS_MODEL_TIER,
    EqualLevel,
    IPDAState,
    MonthlyBiasReference,
    NewsEvent,
    PivotDay,
    WeeklyBiasEngine,
    WeeklyBiasInput,
    WeeklyBiasOutput,
    WeeklyPricePosition,
    WeeklyProfileID,
)

__all__ = [
    "AGGREGATOR_VERSION",
    "ALLOWED_ENTRY_MODELS",
    "DAILY_BIAS_MISSING_CONFIDENCE_CAP",
    "DAILY_BIAS_MISSING_CONF_CAP",
    "DAILY_BIAS_STALE_CONF_CAP",
    "HTF_DISAGREEMENT_CONF_CAP",
    "INTRADAY_BIAS_DEFAULT_PROMPT",
    "INTRADAY_BIAS_ENGINE_NAME",
    "INTRADAY_BIAS_ENGINE_VERSION",
    "INTRADAY_BIAS_MODEL_TIER",
    "MIN_M15_CANDLES",
    "MIN_WEEKLY_CANDLES",
    "PROFILE_MATCH_MIN_CONFIDENCE",
    "SESSION_BIAS_DEFAULT_PROMPT",
    "SESSION_BIAS_ENGINE_NAME",
    "SESSION_BIAS_ENGINE_VERSION",
    "SESSION_BIAS_MODEL_TIER",
    "WEEKLY_BIAS_DEFAULT_PROMPT",
    "WEEKLY_BIAS_ENGINE_NAME",
    "WEEKLY_BIAS_ENGINE_VERSION",
    "WEEKLY_BIAS_MISSING_CONF_CAP",
    "WEEKLY_BIAS_MODEL_TIER",
    "WEEKLY_PROFILE_MISALIGNMENT_CONF_CAP",
    "AggregatorConfig",
    "BiasDirection",
    "DailyBiasEngine",
    "DailyBiasInput",
    "DailyBiasOutput",
    "EqualLevel",
    "ExpectedDayType",
    "FVGSnapshot",
    "IPDAState",
    "IntradayBiasEngine",
    "IntradayBiasInput",
    "IntradayBiasOutput",
    "LiquidityPoolSnapshot",
    "MatchedDailyProfile",
    "MonthlyBiasReference",
    "NarrativeAggregator",
    "NewsEvent",
    "OBSnapshot",
    "PivotDay",
    "PriorSessionCharacter",
    "SessionBiasEngine",
    "SessionBiasInput",
    "SessionBiasOutput",
    "SessionEnum",
    "SessionSummary",
    "SwingSide",
    "WeekdayEnum",
    "WeekdayProfile",
    "WeeklyBiasEngine",
    "WeeklyBiasInput",
    "WeeklyBiasOutput",
    "WeeklyPricePosition",
    "WeeklyProfileID",
    "WickGradientSnapshot",
]
