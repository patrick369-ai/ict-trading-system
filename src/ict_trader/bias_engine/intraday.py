"""Intraday Profile Bias Engine (LLM-backed) — M2 INN-162 v0.1.

Pipeline (per ``knowledge/sops/bias/intraday_profile_bias.yaml`` +
``docs/m2/bias_layer_contract.md`` §6):

    1. Caller (scheduler @ NY 07:00 ET) builds an
       ``IntradayBiasInput`` from data_pipeline (m15 candles since
       00:00 UTC), today's London session summary, PDH / PDL / today's
       daily open + weekday + previously-computed daily and weekly
       bias outputs (read by caller from Redis cache).
    2. ``IntradayBiasEngine.run(input)`` short-circuits to a NEUTRAL
       fail-safe envelope when the m15 history is too short to be
       meaningful (saves LLM cost). Otherwise it loads the cached
       prompt template, serialises the input as JSON into the user
       block, dispatches to ``LLMClient.complete(...)`` with
       ``model_tier="intraday_bias"`` (per spec §6.4 — caller-intent
       defaults to sonnet via ``LLMClient._resolve_tier`` until the
       llm_provider_contract owner adds a routing entry; cross-flag
       per spec §18.4).
    3. The LLM returns strict JSON matching the LLM-fillable subset
       of ``IntradayBiasOutput``. The engine parses via
       ``model_validate_json`` after stripping fences / leading prose,
       then constructs the final ``IntradayBiasOutput`` with wiring
       fields (``engine_name``, ``engine_version``, ``generated_at``)
       layered on top.
    4. Post-process enforces the spec §6.3 invariants:
        - ``matched_daily_profile == NO_MATCH`` ⇒ bias rewritten to
          NEUTRAL.
        - ``recommended_entry_models`` filtered to the v0 setup-engine
          whitelist (``{"UNICORN", "OTE"}``).
        - ``daily_bias`` calendar-date staleness ⇒ confidence cap 0.4
          + ``daily_bias_stale`` warning.
        - ``daily_bias`` / ``weekly_bias`` missing degrades from spec
          §6.7 (caps 0.4 / 0.55).
        - ``weekday_profile`` forced to match ``day_of_week`` literal.

Decision #21 separation:
    - Trigger / structural: m15 candles + London session summary +
      PDH / PDL / daily_open + day_of_week.
    - Quality modifiers: daily_bias + weekly_bias references (passed
      as separate fields, surfaced in ``narrative_reason`` QUALITY
      paragraph and capped via the post-processor).

Atom minimalism:
    Output keeps only the 8 yaml ``output_schema`` fields plus the
    spec §2.3 common header. Backtest analytics niceties (per-step
    profile-confidence breakdown, raw London structure tag echo, etc.)
    are deferred to v1+ (see ``docs/m2/bias_layer_contract.md`` §1.2
    out-of-range list).

SessionSummary co-location note:
    Spec §6.1 declares the engine reuses ``SessionSummary`` /
    ``SessionEnum`` from §5.2 (Session Bias engine). At the time INN-162
    lands, the Session Bias engine module
    (``bias_engine/session.py``) is still pending (B2 EXEC). To avoid
    blocking INN-162 + an empty placeholder module, the canonical
    Pydantic shape is defined HERE and re-exported via
    ``bias_engine/__init__.py``. When B2 EXEC lands, it must import
    ``SessionEnum`` / ``SessionSummary`` from this module (or factor
    them into a shared ``bias_engine/_session_models.py`` — both keep
    the contract-level ``§5.2`` signature unchanged).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..adapters.llm import LLMClient, LLMClientError, LLMResponse
from ..data_pipeline.models import Candle
from .daily import BiasDirection, DailyBiasOutput
from .weekly import WeeklyBiasOutput

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Engine identity constants (per spec §2.5)
# ---------------------------------------------------------------------------

INTRADAY_BIAS_ENGINE_NAME = "intraday"
INTRADAY_BIAS_ENGINE_VERSION = "v0.1"
INTRADAY_BIAS_MODEL_TIER = "intraday_bias"
INTRADAY_BIAS_DEFAULT_PROMPT = "intraday_bias_v0.md"

# Spec §6.7 — engine refuses to call LLM when fewer than 24 m15 candles
# (≈ 6 trading hours) have printed. SOP cache key is daily so an
# unconditional re-attempt with insufficient history would burn cost.
MIN_M15_CANDLES = 24

# Spec §6.7 — confidence caps per missing-input degrade level. These
# are floats (matching the float ``confidence`` field) so post-process
# can compare directly without Decimal coercion drift.
DAILY_BIAS_MISSING_CONF_CAP = 0.4
DAILY_BIAS_STALE_CONF_CAP = 0.4
WEEKLY_BIAS_MISSING_CONF_CAP = 0.55
HTF_DISAGREEMENT_CONF_CAP = 0.65
WEEKLY_PROFILE_MISALIGNMENT_CONF_CAP = 0.6

# Spec §6.3 — v0 setup engine knows only these entry models. LLM-emitted
# strings outside this whitelist are dropped + warned (no enum bump
# without a CCR + setup_engine PR).
ALLOWED_ENTRY_MODELS: frozenset[str] = frozenset({"UNICORN", "OTE"})


# ---------------------------------------------------------------------------
# Output enums
# ---------------------------------------------------------------------------


class MatchedDailyProfile(StrEnum):
    """3 SOP business labels + NO_MATCH (per spec §6.3).

    Aggregator (separate ticket) maps these to ``DailyProfile`` T1..T8
    via spec §6.5; engine emits SOP-native enum so the mapping is
    independently testable.
    """

    LONDON_REV_NY_CONT = "LONDON_REV_NY_CONT"
    NY_REVERSAL_PROFILE = "NY_REVERSAL_PROFILE"
    NY_MANIPULATION_PROFILE = "NY_MANIPULATION_PROFILE"
    NO_MATCH = "NO_MATCH"


class WeekdayProfile(StrEnum):
    """5-element weekday tag per yaml.output_schema.weekday_profile."""

    MON_RESET = "Mon_reset"
    TUE_DIGEST = "Tue_digest"
    WED_MANIPULATION = "Wed_manipulation"
    THU_DISTRIBUTE = "Thu_distribute"
    FRI_TGIF = "Fri_tgif"


class WeekdayEnum(StrEnum):
    """Input ``day_of_week`` literal per spec §6.2."""

    MON = "Mon"
    TUE = "Tue"
    WED = "Wed"
    THU = "Thu"
    FRI = "Fri"


# Mapping ``WeekdayEnum`` ⇒ ``WeekdayProfile`` enforced post-parse so
# the LLM cannot emit a label that disagrees with the calendar weekday.
_WEEKDAY_PROFILE_BY_WEEKDAY: dict[WeekdayEnum, WeekdayProfile] = {
    WeekdayEnum.MON: WeekdayProfile.MON_RESET,
    WeekdayEnum.TUE: WeekdayProfile.TUE_DIGEST,
    WeekdayEnum.WED: WeekdayProfile.WED_MANIPULATION,
    WeekdayEnum.THU: WeekdayProfile.THU_DISTRIBUTE,
    WeekdayEnum.FRI: WeekdayProfile.FRI_TGIF,
}


class SessionEnum(StrEnum):
    """Session label (spec §5.2 / §6.1).

    Co-located in this module until B2 EXEC implements
    ``bias_engine/session.py`` — see module docstring "SessionSummary
    co-location note" for the cross-module contract.
    """

    ASIA = "Asia"
    LONDON = "London"
    NY_AM = "NY_AM"
    NY_PM = "NY_PM"


# ---------------------------------------------------------------------------
# Input sub-models
# ---------------------------------------------------------------------------


class SessionSummary(BaseModel):
    """Compact summary of a previous session (spec §5.2).

    Co-located here per the module docstring — see "SessionSummary
    co-location note". The Pydantic shape is the canonical one B2
    (Session Bias engine) and B3 (this engine) both consume.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    session: SessionEnum
    high: Decimal
    low: Decimal
    open: Decimal
    close: Decimal
    closed_at: datetime
    swept_liquidity: list[str] = Field(default_factory=list)
    """Tags such as ``["BSL", "EQH"]`` — pre-detected by
    ``liquidity_engine``; trust them, do not re-derive from candles."""
    notable_structure: list[str] = Field(default_factory=list)
    """Tags such as ``["MSS_bullish", "DISPLACEMENT_bullish",
    "CISD_bearish"]`` — pre-detected by structure_engine /
    pda_engine; trust them, do not re-derive from candles."""


# ---------------------------------------------------------------------------
# Output model
# ---------------------------------------------------------------------------


class IntradayBiasOutput(BaseModel):
    """Structured output of one Intraday Profile Bias inference (spec §6.3).

    LLM is responsible for filling the business-content fields; the
    engine wiring fills ``engine_name`` / ``engine_version`` /
    ``generated_at`` AFTER parse so the LLM cannot hallucinate version
    metadata (per spec §2.3 wiring rule).

    Parse failures (malformed JSON / missing required fields / wrong
    enum strings) are caught by the engine and surfaced as warnings —
    direction defaults to ``NEUTRAL`` so downstream consumers fail-safe
    (per yaml `performance.fallback` "low-probability flag" — the
    NEUTRAL output is the engine-side surfacing of that flag).
    """

    model_config = ConfigDict(extra="forbid", frozen=True, validate_assignment=True)

    # --- §2.3 共同 header (engine wiring fills these post-parse) ---
    engine_name: str = INTRADAY_BIAS_ENGINE_NAME
    engine_version: str = INTRADAY_BIAS_ENGINE_VERSION
    generated_at: datetime
    bias_direction: BiasDirection
    confidence: float = Field(ge=0.0, le=1.0)
    narrative_reason: str = Field(min_length=1, max_length=2000)
    warnings: list[str] = Field(default_factory=list)

    # --- intraday-specific per yaml.output_schema.IntradayProfileBiasOutput ---
    matched_daily_profile: MatchedDailyProfile
    profile_confidence: float = Field(ge=0.0, le=1.0)
    weekday_profile: WeekdayProfile
    weekly_profile_alignment: bool | None = None
    expected_ny_am_behavior: str = Field(min_length=1, max_length=500)
    expected_ny_pm_behavior: str = Field(min_length=1, max_length=500)
    recommended_entry_models: list[str] = Field(default_factory=list)
    """e.g. ``['UNICORN', 'OTE']``; spec §6.3 whitelist enforced
    post-parse against ``ALLOWED_ENTRY_MODELS``."""
    unified_invalidation: str = Field(min_length=1, max_length=300)


class IntradayBiasInput(BaseModel):
    """Inputs for one Intraday Profile Bias inference run (spec §6.2).

    Field grouping mirrors Decision #21 (trigger vs quality):
        - Trigger / structural: m15_candles_current_day,
          london_session_summary, pdh / pdl / daily_open, day_of_week.
        - Quality modifiers: daily_bias, weekly_bias references.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    # --- §2.2 common header ---
    current_ts: datetime
    instrument: str
    correlation_id: UUID | None = None

    # --- Quality modifiers (HTF references) ---
    daily_bias: DailyBiasOutput | None = None
    weekly_bias: WeeklyBiasOutput | None = None

    # --- Trigger / structural (per yaml.inputs.required) ---
    london_session_summary: SessionSummary
    m15_candles_current_day: list[Candle] = Field(default_factory=list)
    pdh: Decimal
    pdl: Decimal
    daily_open: Decimal
    day_of_week: WeekdayEnum


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------


class IntradayBiasEngine:
    """LLM-backed Intraday Profile Bias inference engine.

    Construction:
        ``IntradayBiasEngine(llm_client=..., prompt_path=...)``
        ``prompt_path`` defaults to
        ``bias_engine/prompts/intraday_bias_v0.md``.

    Public surface:
        - ``await engine.run(input)`` → ``IntradayBiasOutput`` (always
          returns; LLM / parse failures and pre-flight short-circuits
          land as warnings on a NEUTRAL fail-safe envelope).
        - ``engine.cache_key(input)`` → ``str`` (caller-side high-level
          Redis key, calendar-date scoped per yaml ``cache.key`` template).

    The engine never raises on LLM failure — it returns a NEUTRAL
    output with the failure recorded in ``warnings`` so the scheduler /
    aggregator can degrade gracefully. The aggregator's last-known-good
    fallback (read prior intraday cache from Redis) is the caller's
    concern, not the engine's (spec §1.3.7 — engine never reads Redis
    directly).
    """

    engine_name: str = INTRADAY_BIAS_ENGINE_NAME
    engine_version: str = INTRADAY_BIAS_ENGINE_VERSION
    model_tier: str = INTRADAY_BIAS_MODEL_TIER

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

    async def run(self, input_data: IntradayBiasInput) -> IntradayBiasOutput:
        """Run one Intraday Profile Bias inference.

        Args:
            input_data: structured intraday inputs (today's London
                session summary + m15 candles + PDH/PDL/daily_open +
                day-of-week + optional HTF bias references).

        Returns:
            ``IntradayBiasOutput``. Always returns — LLM / parse
            failures and pre-flight short-circuits become a NEUTRAL
            fail-safe envelope with structured ``warnings``.
        """
        # ----- Pre-flight 1: London session sanity (spec §6.2) -----
        # Engine never touches the LLM if the caller mis-routed a non-London
        # session summary into the intraday pipeline (defensive — the SOP
        # is fired @ NY 07:00 ET when London is at/near close).
        if input_data.london_session_summary.session != SessionEnum.LONDON:
            return self._neutral_output(
                input_data=input_data,
                reason=(
                    "Pre-flight: london_session_summary.session is "
                    f"{input_data.london_session_summary.session.value!r}, "
                    "expected 'London' — refused to invoke LLM."
                ),
                warnings=["london_session_mismatched"],
            )

        # ----- Pre-flight 2: minimum m15 history (spec §6.7) -----
        if len(input_data.m15_candles_current_day) < MIN_M15_CANDLES:
            return self._neutral_output(
                input_data=input_data,
                reason=(
                    "Insufficient intraday history "
                    f"({len(input_data.m15_candles_current_day)} of "
                    f"{MIN_M15_CANDLES} required m15 candles) — refused "
                    "to invoke LLM."
                ),
                warnings=["insufficient_intraday_history"],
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
            logger.error("Intraday bias LLM provider chain exhausted: %s", exc)
            return self._neutral_output(
                input_data=input_data,
                reason="LLM provider chain exhausted; fallback to NEUTRAL.",
                warnings=[f"llm_chain_exhausted: {exc!s}"],
            )

        return self._parse_response(response, input_data)

    def cache_key(self, input_data: IntradayBiasInput) -> str:
        """Caller-side high-level Redis cache key (spec §6.8).

        Stable per calendar date so multiple intraday triggers within
        the same trading day share a key. Caller (scheduler / cli)
        namespaces under ``cache:other:`` and writes with TTL 86400
        (yaml ``cache.ttl_seconds: 86400``). The engine itself never
        reads / writes Redis (spec §1.3.7).
        """
        return f"cache:other:bias:intraday:{input_data.current_ts.date().isoformat()}"

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _build_prompt(self, input_data: IntradayBiasInput) -> tuple[str, str]:
        """Split the prompt into (system, user) blocks.

        The system block is the full template (cacheable for Anthropic
        ephemeral + DeepSeek prefix cache); the user block is the
        per-call serialized input JSON.
        """
        template = self._load_template()
        user_json = input_data.model_dump_json(indent=2)
        user_block = (
            "## Today's Intraday Profile Bias inputs (JSON)\n\n"
            "```json\n"
            f"{user_json}\n"
            "```\n\n"
            "Return ONLY a JSON object matching the LLM-fillable subset of "
            "the IntradayBiasOutput schema described in the system prompt. "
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
        input_data: IntradayBiasInput,
    ) -> IntradayBiasOutput:
        """Parse LLM raw text into ``IntradayBiasOutput``; fail-safe to NEUTRAL.

        The LLM occasionally wraps JSON in ```json ... ``` fences or
        prepends prose despite instructions — we strip leading prose by
        slicing from the first ``{`` to the last ``}`` before
        ``model_validate_json``. After validation we apply the spec
        §6.3 / §6.7 post-process invariants in
        ``_build_output_from_payload``.
        """
        raw = response.text.strip()
        json_blob = _extract_json_blob(raw)

        try:
            llm_payload = _LLMPayload.model_validate_json(json_blob)
        except ValidationError as exc:
            logger.error("IntradayBiasOutput parse failed: %s", exc)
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
        input_data: IntradayBiasInput,
    ) -> IntradayBiasOutput:
        """Layer wiring + spec §6.3 / §6.7 post-process onto the parsed payload."""
        warnings: list[str] = list(payload.warnings)
        bias_direction = payload.bias_direction
        confidence = payload.confidence

        # --- Filter recommended_entry_models against v0 whitelist ---
        kept_models: list[str] = []
        seen: set[str] = set()
        for model_name in payload.recommended_entry_models:
            if model_name in ALLOWED_ENTRY_MODELS and model_name not in seen:
                kept_models.append(model_name)
                seen.add(model_name)
            elif model_name not in ALLOWED_ENTRY_MODELS:
                warnings.append(f"entry_model_dropped_unknown: {model_name!r}")

        # --- NO_MATCH ⇒ NEUTRAL invariant (spec §6.3) ---
        if (
            payload.matched_daily_profile == MatchedDailyProfile.NO_MATCH
            and bias_direction != BiasDirection.NEUTRAL
        ):
            warnings.append(
                f"bias_forced_neutral_no_match: was {bias_direction.value}"
            )
            bias_direction = BiasDirection.NEUTRAL

        # --- weekday_profile must match day_of_week literal (prompt rule) ---
        expected_weekday_profile = _WEEKDAY_PROFILE_BY_WEEKDAY[input_data.day_of_week]
        weekday_profile = payload.weekday_profile
        if weekday_profile != expected_weekday_profile:
            warnings.append(
                "weekday_profile_corrected: "
                f"{weekday_profile.value} -> {expected_weekday_profile.value}"
            )
            weekday_profile = expected_weekday_profile

        # --- daily_bias missing / stale degrade (spec §6.7) ---
        if input_data.daily_bias is None:
            warnings.append("daily_bias_unavailable_v0")
            confidence = min(confidence, DAILY_BIAS_MISSING_CONF_CAP)
        else:
            daily_generated_at = _generated_at(input_data.daily_bias)
            if (
                daily_generated_at is not None
                and daily_generated_at.date() != input_data.current_ts.date()
            ):
                warnings.append("daily_bias_stale")
                confidence = min(confidence, DAILY_BIAS_STALE_CONF_CAP)

        # --- weekly_bias missing degrade (spec §6.7) ---
        if input_data.weekly_bias is None:
            warnings.append("weekly_bias_unavailable")
            confidence = min(confidence, WEEKLY_BIAS_MISSING_CONF_CAP)

        # --- HTF disagreement cap (spec prompt cap rule #3) ---
        if (
            input_data.daily_bias is not None
            and input_data.weekly_bias is not None
            and _is_directional(input_data.daily_bias.bias_direction)
            and _is_directional(input_data.weekly_bias.bias_direction)
            and input_data.daily_bias.bias_direction
            != input_data.weekly_bias.bias_direction
        ):
            warnings.append("htf_disagreement")
            confidence = min(confidence, HTF_DISAGREEMENT_CONF_CAP)

        # --- weekly_profile alignment cap (spec prompt cap rule #4) ---
        if payload.weekly_profile_alignment is False:
            confidence = min(confidence, WEEKLY_PROFILE_MISALIGNMENT_CONF_CAP)

        return IntradayBiasOutput(
            engine_name=self.engine_name,
            engine_version=self.engine_version,
            generated_at=input_data.current_ts,
            bias_direction=bias_direction,
            confidence=confidence,
            narrative_reason=payload.narrative_reason,
            warnings=warnings,
            matched_daily_profile=payload.matched_daily_profile,
            profile_confidence=payload.profile_confidence,
            weekday_profile=weekday_profile,
            weekly_profile_alignment=payload.weekly_profile_alignment,
            expected_ny_am_behavior=payload.expected_ny_am_behavior,
            expected_ny_pm_behavior=payload.expected_ny_pm_behavior,
            recommended_entry_models=kept_models,
            unified_invalidation=payload.unified_invalidation,
        )

    def _neutral_output(
        self,
        *,
        input_data: IntradayBiasInput,
        reason: str,
        warnings: list[str],
    ) -> IntradayBiasOutput:
        """Build a fail-safe NEUTRAL envelope from the input's PDH/PDL anchors.

        Used for every short-circuit path: London session mismatch,
        insufficient m15 history, LLM chain exhaustion, and parse
        failures. ``unified_invalidation`` falls back to a generic
        statement of the SOP rule so the field always satisfies its
        ``min_length=1`` invariant.

        ``recommended_entry_models`` is empty (NEUTRAL implies "no
        recommendation"). ``profile_confidence`` is 0.0 (no match was
        attempted).
        """
        generated_at = input_data.current_ts
        if generated_at.tzinfo is None:
            generated_at = generated_at.replace(tzinfo=UTC)
        weekday_profile = _WEEKDAY_PROFILE_BY_WEEKDAY[input_data.day_of_week]
        return IntradayBiasOutput(
            engine_name=self.engine_name,
            engine_version=self.engine_version,
            generated_at=generated_at,
            bias_direction=BiasDirection.NEUTRAL,
            confidence=0.0,
            narrative_reason=reason,
            warnings=warnings,
            matched_daily_profile=MatchedDailyProfile.NO_MATCH,
            profile_confidence=0.0,
            weekday_profile=weekday_profile,
            weekly_profile_alignment=None,
            expected_ny_am_behavior=(
                "NEUTRAL fail-safe — caller should defer to last-known-good "
                "intraday narrative or skip intraday tier in aggregator."
            ),
            expected_ny_pm_behavior=(
                "NEUTRAL fail-safe — no NY PM expectation derived; downstream "
                "setup engine should not consume this output for entry gating."
            ),
            recommended_entry_models=[],
            unified_invalidation=(
                "London-already-expanded rule cannot be evaluated in NEUTRAL "
                "fail-safe; treat today as low-probability."
            ),
        )


# ---------------------------------------------------------------------------
# LLM payload (LLM-fillable subset of IntradayBiasOutput)
# ---------------------------------------------------------------------------


class _LLMPayload(BaseModel):
    """LLM-fillable subset of ``IntradayBiasOutput``.

    The engine wiring (``IntradayBiasEngine._build_output_from_payload``)
    layers ``engine_name`` / ``engine_version`` / ``generated_at`` on
    top after parse + applies post-process invariants. ``extra="forbid"``
    rejects any extra keys the LLM invents (per spec §6.7 — falls
    through to NEUTRAL fail-safe).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    bias_direction: BiasDirection
    confidence: float = Field(ge=0.0, le=1.0)
    narrative_reason: str = Field(min_length=1, max_length=2000)
    warnings: list[str] = Field(default_factory=list)

    matched_daily_profile: MatchedDailyProfile
    profile_confidence: float = Field(ge=0.0, le=1.0)
    weekday_profile: WeekdayProfile
    weekly_profile_alignment: bool | None = None
    expected_ny_am_behavior: str = Field(min_length=1, max_length=500)
    expected_ny_pm_behavior: str = Field(min_length=1, max_length=500)
    recommended_entry_models: list[str] = Field(default_factory=list)
    unified_invalidation: str = Field(min_length=1, max_length=300)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _default_prompt_path() -> Path:
    return Path(__file__).resolve().parent / "prompts" / INTRADAY_BIAS_DEFAULT_PROMPT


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


def _is_directional(direction: BiasDirection) -> bool:
    return direction in (BiasDirection.BULLISH, BiasDirection.BEARISH)


def _generated_at(daily_bias: DailyBiasOutput) -> datetime | None:
    """Return ``daily_bias.generated_at`` if the field exists.

    The Daily Bias engine is at v0 schema (per spec §3.3) and does not
    yet expose ``generated_at``; the B4 EXEC migration will add it. We
    accept either shape here to avoid coupling INN-162 merge to B4
    landing first.
    """
    return getattr(daily_bias, "generated_at", None)


__all__ = [
    "ALLOWED_ENTRY_MODELS",
    "DAILY_BIAS_MISSING_CONF_CAP",
    "DAILY_BIAS_STALE_CONF_CAP",
    "HTF_DISAGREEMENT_CONF_CAP",
    "INTRADAY_BIAS_DEFAULT_PROMPT",
    "INTRADAY_BIAS_ENGINE_NAME",
    "INTRADAY_BIAS_ENGINE_VERSION",
    "INTRADAY_BIAS_MODEL_TIER",
    "MIN_M15_CANDLES",
    "WEEKLY_BIAS_MISSING_CONF_CAP",
    "WEEKLY_PROFILE_MISALIGNMENT_CONF_CAP",
    "IntradayBiasEngine",
    "IntradayBiasInput",
    "IntradayBiasOutput",
    "MatchedDailyProfile",
    "SessionEnum",
    "SessionSummary",
    "WeekdayEnum",
    "WeekdayProfile",
]
