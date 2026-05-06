"""Weekly Bias Engine (LLM-backed) — M2 INN-160 v0.1.

Pipeline (per ``knowledge/sops/bias/weekly_bias.yaml`` +
``docs/m2/bias_layer_contract.md`` §4):

    1. Caller (scheduler @ Sun 18:00 ET) builds a ``WeeklyBiasInput``
       from data_pipeline (10 weekly + 30 daily candles), computed
       IPDA 20-day state, PMH/PML/PWH/PWL, current/recent NWOG list,
       equal-levels list, optional monthly_bias reference, optional
       economic-calendar feed, and optional last week's
       ``WeeklyBiasOutput`` (read by caller from Redis cache).
    2. ``WeeklyBiasEngine.run(input)`` loads the cached prompt
       template, serializes the input as JSON into the user block,
       dispatches to ``LLMClient.complete(...)`` with
       ``model_tier="weekly_bias"`` (→ tier_short ``opus``).
    3. The LLM returns strict JSON matching the LLM-fillable subset
       of ``WeeklyBiasOutput``. The engine parses via
       ``model_validate_json`` after stripping fences / leading prose,
       then constructs the final ``WeeklyBiasOutput`` with wiring
       fields (``engine_name``, ``engine_version``, ``generated_at``)
       layered on top.
    4. Post-process: enforce profile_match_min_confidence,
       NEUTRAL-compatible profile rule, primary_dol fallback on low
       confidence, ISO date sanitisation for caution_days.

Decision #21 separation:
    - Input candles + IPDA state + PMH/PML/PWH/PWL + NWOG snapshots +
      equal-levels = "trigger" data (geometry / structure / liquidity).
    - News events + monthly_bias reference + last_week_weekly_output =
      quality modifiers (passed in as separate fields, surfaced in
      ``narrative_reason`` QUALITY paragraph not in trigger gating).

Atom minimalism:
    Output keeps only fields downstream Narrative Aggregator / Daily
    Bias / Session Bias / TG notifier need to reproduce a weekly
    decision. Backtest analytics niceties beyond the SOP yaml's 13
    output_schema fields are deferred to v1+ (see
    ``docs/m2/bias_layer_contract.md`` §1.2 out-of-range list).
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..adapters.llm import LLMClient, LLMClientError, LLMResponse
from ..data_pipeline.models import Candle
from .daily import BiasDirection, FVGSnapshot

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Engine identity constants (per spec §2.5)
# ---------------------------------------------------------------------------

WEEKLY_BIAS_ENGINE_NAME = "weekly"
WEEKLY_BIAS_ENGINE_VERSION = "v0.1"
WEEKLY_BIAS_MODEL_TIER = "weekly_bias"
WEEKLY_BIAS_DEFAULT_PROMPT = "weekly_bias_v0.md"

# Spec §4.3 — when LLM-reported confidence is below this threshold the
# matched_weekly_profile is forced to UNKNOWN as a fail-safe against
# hallucinated profile matches. Patrick lock; bump only via CCR.
PROFILE_MATCH_MIN_CONFIDENCE = 0.55

# Spec §4.7 — engine refuses to call LLM with fewer than 10 weekly
# candles (yaml input declares weekly_candles_10w required). Saves cost.
MIN_WEEKLY_CANDLES = 10


# ---------------------------------------------------------------------------
# Output enums
# ---------------------------------------------------------------------------


class WeeklyProfileID(StrEnum):
    """12 ICT weekly profile variants + UNKNOWN.

    Mirrors ``planning.models.WeeklyProfile`` enum values verbatim
    (per spec §4.3) so aggregator can map directly without translation.
    """

    UNKNOWN = "UNKNOWN"
    I_CLASSIC_TUESDAY_LOW = "I_CLASSIC_TUESDAY_LOW"
    II_CLASSIC_TUESDAY_HIGH = "II_CLASSIC_TUESDAY_HIGH"
    III_WEDNESDAY_LOW = "III_WEDNESDAY_LOW"
    IV_WEDNESDAY_HIGH = "IV_WEDNESDAY_HIGH"
    V_CONSOLIDATION_THU_BULLISH_REVERSAL = "V_CONSOLIDATION_THU_BULLISH_REVERSAL"
    VI_CONSOLIDATION_THU_BEARISH_REVERSAL = "VI_CONSOLIDATION_THU_BEARISH_REVERSAL"
    VII_CONSOLIDATION_MIDWEEK_RALLY = "VII_CONSOLIDATION_MIDWEEK_RALLY"
    VIII_CONSOLIDATION_MIDWEEK_DECLINE = "VIII_CONSOLIDATION_MIDWEEK_DECLINE"
    IX_SEEK_AND_DESTROY_BULLISH_FRIDAY = "IX_SEEK_AND_DESTROY_BULLISH_FRIDAY"
    X_SEEK_AND_DESTROY_BEARISH_FRIDAY = "X_SEEK_AND_DESTROY_BEARISH_FRIDAY"
    XI_WEDNESDAY_WEEKLY_BULLISH_REVERSAL = "XI_WEDNESDAY_WEEKLY_BULLISH_REVERSAL"
    XII_WEDNESDAY_WEEKLY_BEARISH_REVERSAL = "XII_WEDNESDAY_WEEKLY_BEARISH_REVERSAL"


# Spec §4.3 — profiles compatible with NEUTRAL bias (the two
# consolidation variants describe drift / range, which is what NEUTRAL
# means). All other profile choices on a NEUTRAL output get rewritten.
_NEUTRAL_COMPATIBLE_PROFILES: frozenset[WeeklyProfileID] = frozenset(
    {
        WeeklyProfileID.UNKNOWN,
        WeeklyProfileID.VII_CONSOLIDATION_MIDWEEK_RALLY,
        WeeklyProfileID.VIII_CONSOLIDATION_MIDWEEK_DECLINE,
    }
)


class WeeklyPricePosition(StrEnum):
    PREMIUM = "premium"
    DISCOUNT = "discount"
    EQUILIBRIUM = "equilibrium"
    HEART_OF_DELIVERY = "heart_of_delivery"
    OUTER_EXTREME = "outer_extreme"


class PivotDay(StrEnum):
    MON = "Mon"
    TUE = "Tue"
    WED = "Wed"
    THU = "Thu"
    FRI = "Fri"


# ---------------------------------------------------------------------------
# Input sub-models
# ---------------------------------------------------------------------------


class IPDAState(BaseModel):
    """20-day IPDA range derived facts.

    Computed by the caller (scheduler / cli ``ict-trader bias --engine weekly``)
    from the latest 20 trading-day candles BEFORE engine.run is invoked.
    The engine never recomputes geometry — it consumes derived facts so
    the LLM can focus on profile-match / narrative synthesis (spec §4.1
    `executor: hybrid` mapping).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    range_high: Decimal
    range_low: Decimal
    eq: Decimal
    quartile_25: Decimal
    quartile_75: Decimal
    current_price: Decimal
    position: WeeklyPricePosition


class MonthlyBiasReference(BaseModel):
    """Compact reference into MonthlyBias when available; v0 always None.

    Field set is the projection the LLM needs to reason about monthly
    alignment — never the full MonthlyBiasOutput (which doesn't exist
    in v0 yet because the monthly engine is deferred per spec §0).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    direction: BiasDirection
    confidence: float = Field(ge=0.0, le=1.0)
    primary_monthly_dol: Decimal
    quarterly_shift_flag: bool
    intermarket_alignment: str  # "aligned" / "divergent" / "mixed"


class NewsEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    impact: str  # "high" / "medium" / "low"
    scheduled_at: datetime  # UTC-aware
    forecast: str | None = None


class EqualLevel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    side: str  # "EQH" / "EQL"
    price: Decimal
    formed_ts: datetime


# ---------------------------------------------------------------------------
# Input + Output models
# ---------------------------------------------------------------------------


class WeeklyBiasOutput(BaseModel):
    """Structured output of one Weekly Bias inference (spec §4.3).

    LLM is responsible for filling the business-content fields; the
    engine wiring fills ``engine_name`` / ``engine_version`` /
    ``generated_at`` AFTER parse so the LLM cannot hallucinate version
    metadata (per spec §2.3 wiring rule).

    Parse failures (malformed JSON / missing required fields / wrong
    enum strings) are caught by the engine and surfaced as warnings —
    direction defaults to ``NEUTRAL`` so downstream consumers fail safe
    (per yaml `performance.fallback` "use prev week + alert" — alert is
    the warnings list, prev-week last-known-good is the caller's
    aggregator-side concern, not the engine's).
    """

    model_config = ConfigDict(extra="forbid", frozen=True, validate_assignment=True)

    # --- §2.3 共同 header (engine wiring fills these post-parse) ---
    engine_name: str = WEEKLY_BIAS_ENGINE_NAME
    engine_version: str = WEEKLY_BIAS_ENGINE_VERSION
    generated_at: datetime
    bias_direction: BiasDirection
    confidence: float = Field(ge=0.0, le=1.0)
    narrative_reason: str = Field(min_length=1, max_length=2000)
    warnings: list[str] = Field(default_factory=list)

    # --- weekly-specific fields per yaml.output_schema.WeeklyBiasOutput ---
    ipda_20d_range_high: Decimal
    ipda_20d_range_low: Decimal
    current_price_position: WeeklyPricePosition
    primary_dol: Decimal
    secondary_dol: Decimal | None = None
    matched_weekly_profile: WeeklyProfileID = WeeklyProfileID.UNKNOWN
    expected_pivot_day: PivotDay | None = None
    key_levels: list[Decimal] = Field(default_factory=list)
    caution_days: list[str] = Field(default_factory=list)


class WeeklyBiasInput(BaseModel):
    """Inputs for one Weekly Bias inference run (spec §4.2).

    Field grouping mirrors Decision #21 (trigger vs quality):
        - Trigger / structural: weekly_candles_10w, daily_candles_30d,
          ipda_20_day_state, PMH/PML/PWH/PWL, NWOG snapshots, EQ levels.
        - Quality modifiers: monthly_bias, news_events_week,
          last_week_weekly_output.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    # --- §2.2 common header ---
    current_ts: datetime
    instrument: str
    correlation_id: UUID | None = None

    # --- Trigger / structural (per yaml.inputs.required) ---
    weekly_candles_10w: list[Candle] = Field(default_factory=list)
    daily_candles_30d: list[Candle] = Field(default_factory=list)
    ipda_20_day_state: IPDAState
    pmh: Decimal | None = None
    pml: Decimal | None = None
    pwh: Decimal | None = None
    pwl: Decimal | None = None
    current_nwog: FVGSnapshot | None = None
    recent_nwog_list: list[FVGSnapshot] = Field(default_factory=list)
    equal_levels: list[EqualLevel] = Field(default_factory=list)

    # --- Optional ---
    monthly_bias: MonthlyBiasReference | None = None
    news_events_week: list[NewsEvent] | None = None

    # --- Quality modifiers / context ---
    last_week_weekly_output: WeeklyBiasOutput | None = None


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------


class WeeklyBiasEngine:
    """LLM-backed Weekly Bias inference engine.

    Construction:
        ``WeeklyBiasEngine(llm_client=..., prompt_path=...)``
        ``prompt_path`` defaults to
        ``bias_engine/prompts/weekly_bias_v0.md``.

    Public surface:
        - ``await engine.run(input)`` → ``WeeklyBiasOutput`` (always
          returns; LLM / parse failures are captured as warnings on a
          NEUTRAL fail-safe envelope).
        - ``engine.cache_key(input)`` → ``str`` (caller-side high-level
          Redis key, ISO-week scoped per yaml ``cache.key`` template).

    The engine never raises on LLM failure — it returns a NEUTRAL
    output with the failure recorded in ``warnings`` so the scheduler /
    aggregator can degrade gracefully. The aggregator's last-known-good
    fallback (read prior weekly cache from Redis) is the caller's
    concern, not the engine's (spec §1.3.7 — engine never reads Redis
    directly).
    """

    engine_name: str = WEEKLY_BIAS_ENGINE_NAME
    engine_version: str = WEEKLY_BIAS_ENGINE_VERSION
    model_tier: str = WEEKLY_BIAS_MODEL_TIER

    def __init__(
        self,
        *,
        llm_client: LLMClient,
        prompt_path: Path | str | None = None,
    ) -> None:
        self._llm = llm_client
        self._prompt_path = Path(prompt_path) if prompt_path else _default_prompt_path()
        self._cached_template: str | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def run(self, input_data: WeeklyBiasInput) -> WeeklyBiasOutput:
        """Run one Weekly Bias inference.

        Args:
            input_data: structured weekly inputs.

        Returns:
            ``WeeklyBiasOutput``. Always returns — LLM / parse failures
            become a NEUTRAL fail-safe envelope with structured
            ``warnings``.
        """
        if len(input_data.weekly_candles_10w) < MIN_WEEKLY_CANDLES:
            return self._neutral_output(
                input_data=input_data,
                reason=(
                    "Insufficient weekly history "
                    f"({len(input_data.weekly_candles_10w)} of "
                    f"{MIN_WEEKLY_CANDLES} required) — refused to invoke LLM."
                ),
                warnings=["insufficient_weekly_history"],
            )

        system_block, user_block = self._build_prompt(input_data)
        try:
            response: LLMResponse = await self._llm.complete(
                system=system_block,
                user=user_block,
                model_tier=self.model_tier,
                prompt_cache=True,
            )
        except LLMClientError as exc:
            logger.error("Weekly bias LLM provider chain exhausted: %s", exc)
            return self._neutral_output(
                input_data=input_data,
                reason="LLM provider chain exhausted; fallback to NEUTRAL.",
                warnings=[f"llm_chain_exhausted: {exc!s}"],
            )

        return self._parse_response(response, input_data)

    def cache_key(self, input_data: WeeklyBiasInput) -> str:
        """Caller-side high-level Redis cache key (spec §4.8).

        Stable per ISO year + ISO week so reruns within the same week
        share a key. Caller (scheduler / cli) namespaces under
        ``cache:other:`` and writes with TTL 7d (yaml
        ``cache.ttl_seconds: 604800``). The engine itself never reads
        / writes Redis (spec §1.3.7).
        """
        iso_year, iso_week, _ = input_data.current_ts.isocalendar()
        return f"cache:other:bias:weekly:{iso_year}:{iso_week:02d}"

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _build_prompt(self, input_data: WeeklyBiasInput) -> tuple[str, str]:
        """Split the prompt into (system, user) blocks.

        The system block is the full template (cacheable for Anthropic
        ephemeral + DeepSeek prefix cache); the user block is the
        per-call serialized input JSON.
        """
        template = self._load_template()
        user_json = input_data.model_dump_json(indent=2)
        user_block = (
            "## This week's Weekly Bias inputs (JSON)\n\n"
            "```json\n"
            f"{user_json}\n"
            "```\n\n"
            "Return ONLY a JSON object matching the LLM-fillable subset of "
            "the WeeklyBiasOutput schema described in the system prompt. "
            "No prose outside the JSON."
        )
        return template, user_block

    def _load_template(self) -> str:
        """Read the prompt markdown file; cache once per engine instance."""
        if self._cached_template is None:
            self._cached_template = self._prompt_path.read_text(encoding="utf-8")
        return self._cached_template

    def _parse_response(
        self,
        response: LLMResponse,
        input_data: WeeklyBiasInput,
    ) -> WeeklyBiasOutput:
        """Parse LLM raw text into ``WeeklyBiasOutput``; fail-safe to NEUTRAL.

        The LLM occasionally wraps JSON in ```json ... ``` fences or
        prepends prose despite instructions — we strip leading prose by
        slicing from the first ``{`` to the last ``}`` before
        ``model_validate_json``. After validation we apply post-process
        rules from spec §4.3:
        - profile_match_min_confidence guard (force UNKNOWN below 0.55)
        - NEUTRAL-compatible profile rule
        - primary_dol fallback to range mid on low-confidence NEUTRAL
        - caution_days ISO date sanitisation
        """
        raw = response.text.strip()
        json_blob = _extract_json_blob(raw)

        try:
            llm_payload = _LLMPayload.model_validate_json(json_blob)
        except ValidationError as exc:
            logger.error("WeeklyBiasOutput parse failed: %s", exc)
            return self._neutral_output(
                input_data=input_data,
                reason=(
                    "LLM returned malformed output; fallback to NEUTRAL. "
                    f"Raw text head: {raw[:200]!r}"
                ),
                warnings=[f"parse_error: {exc.errors()[:3]}"],
            )

        return self._build_output_from_payload(llm_payload, input_data)

    def _build_output_from_payload(
        self,
        payload: _LLMPayload,
        input_data: WeeklyBiasInput,
    ) -> WeeklyBiasOutput:
        """Layer wiring fields + post-process rules onto the parsed payload."""
        warnings: list[str] = list(payload.warnings)

        # --- profile_match_min_confidence + NEUTRAL-compat rule ---
        matched_profile = payload.matched_weekly_profile
        if (
            matched_profile != WeeklyProfileID.UNKNOWN
            and payload.confidence < PROFILE_MATCH_MIN_CONFIDENCE
        ):
            warnings.append(
                f"profile_demoted_low_confidence: {matched_profile.value} "
                f"<{PROFILE_MATCH_MIN_CONFIDENCE}"
            )
            matched_profile = WeeklyProfileID.UNKNOWN

        if (
            payload.bias_direction == BiasDirection.NEUTRAL
            and matched_profile not in _NEUTRAL_COMPATIBLE_PROFILES
        ):
            warnings.append(f"profile_demoted_neutral_incompatible: {matched_profile.value}")
            matched_profile = WeeklyProfileID.UNKNOWN

        # --- primary_dol fallback for low-confidence NEUTRAL ---
        primary_dol = payload.primary_dol
        if payload.bias_direction == BiasDirection.NEUTRAL and payload.confidence < Decimal("0.3"):
            range_mid = (
                input_data.ipda_20_day_state.range_high + input_data.ipda_20_day_state.range_low
            ) / Decimal(2)
            if primary_dol != range_mid:
                warnings.append("primary_dol_forced_to_range_mid_low_confidence_neutral")
                primary_dol = range_mid

        # --- ISO date sanitisation for caution_days ---
        sanitised_caution: list[str] = []
        for raw_date in payload.caution_days:
            try:
                date.fromisoformat(raw_date)
            except ValueError:
                warnings.append(f"caution_day_dropped_bad_iso: {raw_date!r}")
                continue
            sanitised_caution.append(raw_date)

        return WeeklyBiasOutput(
            engine_name=self.engine_name,
            engine_version=self.engine_version,
            generated_at=input_data.current_ts,
            bias_direction=payload.bias_direction,
            confidence=payload.confidence,
            narrative_reason=payload.narrative_reason,
            warnings=warnings,
            ipda_20d_range_high=payload.ipda_20d_range_high,
            ipda_20d_range_low=payload.ipda_20d_range_low,
            current_price_position=payload.current_price_position,
            primary_dol=primary_dol,
            secondary_dol=payload.secondary_dol,
            matched_weekly_profile=matched_profile,
            expected_pivot_day=payload.expected_pivot_day,
            key_levels=list(payload.key_levels),
            caution_days=sanitised_caution,
        )

    def _neutral_output(
        self,
        *,
        input_data: WeeklyBiasInput,
        reason: str,
        warnings: list[str],
    ) -> WeeklyBiasOutput:
        """Build a fail-safe NEUTRAL envelope from the input's IPDA state.

        Used both for the ``insufficient_weekly_history`` cost-saving
        short-circuit and for the LLM-chain-exhausted fallback path.
        primary_dol falls back to the IPDA 20-day range mid so
        downstream code always receives a numeric DOL (NEUTRAL +
        confidence 0 means ignore it, but the Decimal still needs to
        validate).
        """
        ipda = input_data.ipda_20_day_state
        range_mid = (ipda.range_high + ipda.range_low) / Decimal(2)
        generated_at = input_data.current_ts
        if generated_at.tzinfo is None:
            generated_at = generated_at.replace(tzinfo=UTC)
        return WeeklyBiasOutput(
            engine_name=self.engine_name,
            engine_version=self.engine_version,
            generated_at=generated_at,
            bias_direction=BiasDirection.NEUTRAL,
            confidence=0.0,
            narrative_reason=reason,
            warnings=warnings,
            ipda_20d_range_high=ipda.range_high,
            ipda_20d_range_low=ipda.range_low,
            current_price_position=ipda.position,
            primary_dol=range_mid,
            secondary_dol=None,
            matched_weekly_profile=WeeklyProfileID.UNKNOWN,
            expected_pivot_day=None,
            key_levels=[ipda.range_high, ipda.eq, ipda.range_low],
            caution_days=[],
        )


# ---------------------------------------------------------------------------
# LLM payload (LLM-fillable subset of WeeklyBiasOutput)
# ---------------------------------------------------------------------------


class _LLMPayload(BaseModel):
    """LLM-fillable subset of WeeklyBiasOutput.

    The engine wiring (``WeeklyBiasEngine._build_output_from_payload``)
    layers ``engine_name`` / ``engine_version`` / ``generated_at`` on
    top after parse. ``extra="forbid"`` rejects any extra keys the LLM
    invents (per spec §4.7 — falls through to NEUTRAL fail-safe).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    bias_direction: BiasDirection
    confidence: float = Field(ge=0.0, le=1.0)
    narrative_reason: str = Field(min_length=1, max_length=2000)
    warnings: list[str] = Field(default_factory=list)

    ipda_20d_range_high: Decimal
    ipda_20d_range_low: Decimal
    current_price_position: WeeklyPricePosition
    primary_dol: Decimal
    secondary_dol: Decimal | None = None
    matched_weekly_profile: WeeklyProfileID = WeeklyProfileID.UNKNOWN
    expected_pivot_day: PivotDay | None = None
    key_levels: list[Decimal] = Field(default_factory=list)
    caution_days: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _default_prompt_path() -> Path:
    return Path(__file__).resolve().parent / "prompts" / WEEKLY_BIAS_DEFAULT_PROMPT


def _extract_json_blob(raw: str) -> str:
    """Best-effort extract a JSON object from raw LLM text.

    Tolerates:
        - ```json ... ``` fences
        - Leading prose before ``{`` / trailing prose after ``}``

    Returns the substring between the first ``{`` and last ``}``
    (inclusive). If no ``{`` exists, returns ``raw`` unchanged so the
    caller's ``model_validate_json`` raises with the original payload.
    """
    if "```json" in raw:
        start = raw.find("```json") + len("```json")
        end = raw.find("```", start)
        if end > start:
            return raw[start:end].strip()
    first = raw.find("{")
    last = raw.rfind("}")
    if first >= 0 and last > first:
        return raw[first : last + 1]
    return raw


__all__ = [
    "MIN_WEEKLY_CANDLES",
    "PROFILE_MATCH_MIN_CONFIDENCE",
    "WEEKLY_BIAS_DEFAULT_PROMPT",
    "WEEKLY_BIAS_ENGINE_NAME",
    "WEEKLY_BIAS_ENGINE_VERSION",
    "WEEKLY_BIAS_MODEL_TIER",
    "EqualLevel",
    "IPDAState",
    "MonthlyBiasReference",
    "NewsEvent",
    "PivotDay",
    "WeeklyBiasEngine",
    "WeeklyBiasInput",
    "WeeklyBiasOutput",
    "WeeklyPricePosition",
    "WeeklyProfileID",
]
