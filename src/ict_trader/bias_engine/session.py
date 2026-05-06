"""Session Bias Engine (LLM-backed) — M2 INN-161 v0.1.

Pipeline (per ``knowledge/sops/bias/session_bias.yaml`` +
``docs/m2/bias_layer_contract.md`` §5):

    1. Caller (scheduler @ Killzone-minus-5min: London 02:00 ET /
       NY_AM 07:00 ET / NY_PM 13:00 ET, optional Asia path) builds a
       ``SessionBiasInput`` from data_pipeline (96 m15 candles for the
       prior 24h), the active ``DailyBiasOutput`` cached in Redis, the
       just-closed previous session's compact summary, the latest
       ``WickGradient`` snapshot, three derived facts
       (``liquidity_landscape`` / ``swing_quality`` /
       ``prior_session_character`` — yaml step 1-3 are code-side
       hybrid), and an optional 3-hour news event window.
    2. ``SessionBiasEngine.run(input)`` loads the cached prompt
       template, serializes the input as JSON into the user block,
       dispatches to ``LLMClient.complete(...)`` with
       ``model_tier="session_bias"`` (→ tier_short ``sonnet``).
    3. The LLM returns strict JSON matching the LLM-fillable subset
       of ``SessionBiasOutput``. The engine parses via
       ``model_validate_json`` after stripping fences / leading prose,
       then constructs the final ``SessionBiasOutput`` with wiring
       fields (``engine_name`` / ``engine_version`` / ``generated_at``)
       layered on top.
    4. Post-process: enforce ``session == session_to_analyze``,
       low-confidence NEUTRAL ``session_dol`` fallback to prior-session
       midpoint, daily-bias-missing confidence cap, expansion text
       length clamp.

Decision #21 separation:
    - Input m15 candles + previous_session_summary (high/low/structure)
      + liquidity_landscape + swing_quality +
      prior_session_character = "trigger" data (geometry / structure /
      session-break facts).
    - daily_bias direction + current_wick_gradient + news_events_next_3h
      = quality modifiers (passed in as separate fields, surfaced in
      ``narrative_reason`` QUALITY paragraph not in trigger gating).

Atom minimalism:
    Output keeps only the SOP yaml ``output_schema.SessionBiasOutput``
    9 business fields plus the §2.3 common header (engine_name /
    engine_version / generated_at / bias_direction / confidence /
    narrative_reason / warnings). Backtest analytics niceties are
    deferred to v1+ (see ``docs/m2/bias_layer_contract.md`` §1.2).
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

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Engine identity constants (per spec §2.5)
# ---------------------------------------------------------------------------

SESSION_BIAS_ENGINE_NAME = "session"
SESSION_BIAS_ENGINE_VERSION = "v0.1"
SESSION_BIAS_MODEL_TIER = "session_bias"
SESSION_BIAS_DEFAULT_PROMPT = "session_bias_v0.md"

# Spec §5.2 — engine refuses to call the LLM with fewer than 80 m15
# candles. Yaml declares ``m15_candles_24h`` as 24h of m15 (96 normal
# bars); 80 leaves headroom for DST / holiday-shortened sessions.
MIN_M15_CANDLES = 80

# Spec §5.6 — when the active daily bias is missing the session engine
# still runs (degraded), but caps confidence at 0.5 to keep risk /
# planning conservative. Patrick lock; bump only via CCR.
DAILY_BIAS_MISSING_CONFIDENCE_CAP = 0.5


# ---------------------------------------------------------------------------
# Output / input enums
# ---------------------------------------------------------------------------


class SessionEnum(StrEnum):
    """ICT killzone session identifiers (spec §5.2 / yaml inputs)."""

    ASIA = "Asia"
    LONDON = "London"
    NY_AM = "NY_AM"
    NY_PM = "NY_PM"


class PriorSessionCharacter(StrEnum):
    """Yaml step 3 derived label (accumulation / manipulation / etc).

    StrEnum keeps Pydantic JSON round-trip + LLM-output validation
    consistent with the yaml-declared label set.
    """

    ACCUMULATION = "accumulation"
    MANIPULATION = "manipulation"
    DISTRIBUTION = "distribution"
    UNCLEAR = "unclear"


class SwingSide(StrEnum):
    """Smooth/jagged side label for ``swing_quality_*_side`` fields."""

    HIGH = "high"
    LOW = "low"
    UNKNOWN = "unknown"


# ---------------------------------------------------------------------------
# Input sub-models
# ---------------------------------------------------------------------------


class SessionSummary(BaseModel):
    """Compact summary of a previously-closed session (spec §5.2).

    ``swept_liquidity`` enumerates short labels for liquidity types the
    session swept (e.g. ``["BSL", "EQH"]``). ``notable_structure``
    enumerates short labels for structural events observed during the
    session (e.g. ``["MSS_bullish", "DISPLACEMENT_bullish",
    "CISD_bearish"]``). The labels are free-form so caller-side
    detector evolution doesn't trigger schema drift; the LLM treats
    them as opaque tags it can quote in narrative_reason.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    session: SessionEnum
    high: Decimal
    low: Decimal
    open: Decimal
    close: Decimal
    closed_at: datetime
    swept_liquidity: list[str] = Field(default_factory=list)
    notable_structure: list[str] = Field(default_factory=list)


class WickGradientSnapshot(BaseModel):
    """Compact view of the latest WickGradient detector output.

    ``side`` is ``"upper"`` or ``"lower"`` (which side of the candle
    body has the wick). ``gradient_pct`` is the wick-length-to-body
    ratio expressed as ``[0.0, 1.0]``; the engine treats > 0.3 as
    "noteworthy reject" but does not gate on it (Decision #21 quality
    modifier — narrative_reason mentions it, no trigger emit).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    side: str
    gradient_pct: float = Field(ge=0.0, le=1.0)
    formed_ts: datetime


class NewsEvent(BaseModel):
    """Compact view of a near-term economic-calendar event.

    Mirrors the ``NewsEvent`` shape used by the weekly engine so that a
    future shared move (B4 EXEC common-base migration, per spec §3.3)
    does not require schema change here. v0 keeps this duplicate
    structurally identical; consolidation is a follow-up CCR.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    impact: str
    scheduled_at: datetime
    forecast: str | None = None


# ---------------------------------------------------------------------------
# Output + Input models
# ---------------------------------------------------------------------------


class SessionBiasOutput(BaseModel):
    """Structured output of one Session Bias inference (spec §5.3).

    The LLM is responsible for filling the business-content fields
    (bias_direction / confidence / narrative_reason / session_dol /
    prior_session_character / swing_quality_* / expansion_expectation /
    expected_macro_windows / warnings); the engine wiring fills
    ``engine_name`` / ``engine_version`` / ``generated_at`` AFTER
    parse so the LLM cannot hallucinate version metadata
    (per spec §2.3 wiring rule).

    Parse failures (malformed JSON / missing required fields / wrong
    enum strings) are caught by the engine and surfaced as warnings —
    direction defaults to ``NEUTRAL`` so downstream consumers fail
    safe (per yaml ``performance.fallback`` "use prev session bias +
    alert" — alert is the warnings list, prev-session last-known-good
    is the caller's aggregator-side concern).
    """

    model_config = ConfigDict(extra="forbid", frozen=True, validate_assignment=True)

    # --- §2.3 common header (engine wiring fills these post-parse) ---
    engine_name: str = SESSION_BIAS_ENGINE_NAME
    engine_version: str = SESSION_BIAS_ENGINE_VERSION
    generated_at: datetime
    bias_direction: BiasDirection
    confidence: float = Field(ge=0.0, le=1.0)
    narrative_reason: str = Field(min_length=1, max_length=2000)
    warnings: list[str] = Field(default_factory=list)

    # --- session-specific fields per yaml.output_schema.SessionBiasOutput ---
    session: SessionEnum
    session_dol: Decimal
    prior_session_character: PriorSessionCharacter
    swing_quality_smooth_side: SwingSide
    swing_quality_jagged_side: SwingSide
    expansion_expectation: str = Field(min_length=1, max_length=500)
    expected_macro_windows: list[str] = Field(default_factory=list)


class SessionBiasInput(BaseModel):
    """Inputs for one Session Bias inference run (spec §5.2).

    Field grouping mirrors Decision #21 (trigger vs quality):
        - Trigger / structural: m15_candles_24h, previous_session_summary,
          liquidity_landscape, swing_quality, prior_session_character.
        - Quality modifiers: daily_bias, current_wick_gradient,
          news_events_next_3h.

    ``previous_session_summary`` is yaml-required; the engine accepts
    ``None`` only as a defensive fail-safe path so first-session boot
    (system start before any session has closed) returns a NEUTRAL
    envelope without invoking the LLM (spec §5.6 ``prior_session_missing``).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    # --- §2.2 common header ---
    current_ts: datetime
    instrument: str
    correlation_id: UUID | None = None

    # --- Required trigger / structural data ---
    session_to_analyze: SessionEnum
    m15_candles_24h: list[Candle] = Field(default_factory=list)
    previous_session_summary: SessionSummary | None = None

    # --- Derived facts (yaml hybrid step 1-3 output) ---
    liquidity_landscape: dict[str, list[Decimal]] = Field(default_factory=dict)
    swing_quality: dict[str, str] = Field(default_factory=dict)
    prior_session_character: PriorSessionCharacter | None = None

    # --- Quality modifiers ---
    daily_bias: DailyBiasOutput | None = None
    current_wick_gradient: WickGradientSnapshot | None = None
    news_events_next_3h: list[NewsEvent] | None = None


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------


class SessionBiasEngine:
    """LLM-backed Session Bias inference engine.

    Construction:
        ``SessionBiasEngine(llm_client=..., prompt_path=...)``
        ``prompt_path`` defaults to
        ``bias_engine/prompts/session_bias_v0.md``.

    Public surface:
        - ``await engine.run(input)`` → ``SessionBiasOutput`` (always
          returns; LLM / parse failures are captured as warnings on a
          NEUTRAL fail-safe envelope).
        - ``engine.cache_key(input)`` → ``str`` (caller-side high-level
          Redis cache key, ``YYYY-MM-DD:<session>`` scoped per yaml
          ``cache.key`` template).

    The engine never raises on LLM failure — it returns a NEUTRAL
    output with the failure recorded in ``warnings`` so the scheduler /
    aggregator can degrade gracefully. The aggregator's last-known-good
    fallback (read prior session cache from Redis) is the caller's
    concern, not the engine's (spec §1.3.7 — engine never reads Redis
    directly).
    """

    engine_name: str = SESSION_BIAS_ENGINE_NAME
    engine_version: str = SESSION_BIAS_ENGINE_VERSION
    model_tier: str = SESSION_BIAS_MODEL_TIER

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

    async def run(self, input_data: SessionBiasInput) -> SessionBiasOutput:
        """Run one Session Bias inference.

        Args:
            input_data: structured session inputs.

        Returns:
            ``SessionBiasOutput``. Always returns — LLM / parse
            failures become a NEUTRAL fail-safe envelope with
            structured ``warnings``.
        """
        if input_data.previous_session_summary is None:
            return self._neutral_output(
                input_data=input_data,
                reason=(
                    "previous_session_summary missing (first-session boot or "
                    "caller-side detector gap); refused to invoke LLM."
                ),
                warnings=["prior_session_missing"],
            )

        if len(input_data.m15_candles_24h) < MIN_M15_CANDLES:
            return self._neutral_output(
                input_data=input_data,
                reason=(
                    "Insufficient m15 history "
                    f"({len(input_data.m15_candles_24h)} of "
                    f"{MIN_M15_CANDLES} required) — refused to invoke LLM."
                ),
                warnings=["insufficient_m15_history"],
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
            logger.error("Session bias LLM provider chain exhausted: %s", exc)
            return self._neutral_output(
                input_data=input_data,
                reason="LLM provider chain exhausted; fallback to NEUTRAL.",
                warnings=[f"llm_chain_exhausted: {exc!s}"],
            )

        return self._parse_response(response, input_data)

    def cache_key(self, input_data: SessionBiasInput) -> str:
        """Caller-side high-level Redis cache key (spec §5.7).

        Stable per UTC-date + session so reruns within the same
        session window share a key. Caller (scheduler / cli)
        namespaces under ``cache:other:`` and writes with TTL 8h
        (yaml ``cache.ttl_seconds: 28800``). The engine itself never
        reads / writes Redis (spec §1.3.7).
        """
        date_str = input_data.current_ts.date().isoformat()
        return (
            f"cache:other:bias:session:{date_str}:"
            f"{input_data.session_to_analyze.value}"
        )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _build_prompt(self, input_data: SessionBiasInput) -> tuple[str, str]:
        """Split the prompt into (system, user) blocks.

        The system block is the full template (cacheable for Anthropic
        ephemeral + DeepSeek prefix cache); the user block is the
        per-call serialized input JSON.
        """
        template = self._load_template()
        user_json = input_data.model_dump_json(indent=2)
        user_block = (
            "## This session's Session Bias inputs (JSON)\n\n"
            "```json\n"
            f"{user_json}\n"
            "```\n\n"
            "Return ONLY a JSON object matching the LLM-fillable subset of "
            "the SessionBiasOutput schema described in the system prompt. "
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
        input_data: SessionBiasInput,
    ) -> SessionBiasOutput:
        """Parse LLM raw text into ``SessionBiasOutput``; fail-safe NEUTRAL.

        The LLM occasionally wraps JSON in ```json ... ``` fences or
        prepends prose despite instructions — we strip leading prose
        by slicing from the first ``{`` to the last ``}`` before
        ``model_validate_json``. After validation we apply post-process
        rules from spec §5.3:

        - ``session`` is forced to equal ``input.session_to_analyze``
          (defend against LLM hallucinating a different session label)
        - on NEUTRAL bias, ``session_dol`` falls back to the
          previous-session midpoint (last-known anchor) +
          ``session_dol_forced_to_prev_mid`` warning
        - when ``daily_bias`` was None on input, confidence is capped
          at ``DAILY_BIAS_MISSING_CONFIDENCE_CAP`` and
          ``daily_bias_unavailable`` is appended to warnings
        """
        raw = response.text.strip()
        json_blob = _extract_json_blob(raw)

        try:
            llm_payload = _LLMPayload.model_validate_json(json_blob)
        except ValidationError as exc:
            logger.error("SessionBiasOutput parse failed: %s", exc)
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
        input_data: SessionBiasInput,
    ) -> SessionBiasOutput:
        """Layer wiring fields + post-process rules onto the parsed payload."""
        warnings: list[str] = list(payload.warnings)

        # --- session label sync (defend against LLM mismatch) ---
        session = payload.session
        if session != input_data.session_to_analyze:
            warnings.append(
                f"session_label_corrected: llm={payload.session.value} "
                f"input={input_data.session_to_analyze.value}"
            )
            session = input_data.session_to_analyze

        # --- daily-bias-missing confidence cap ---
        confidence = payload.confidence
        if input_data.daily_bias is None:
            warnings.append("daily_bias_unavailable")
            if confidence > DAILY_BIAS_MISSING_CONFIDENCE_CAP:
                warnings.append(
                    "confidence_capped_daily_bias_unavailable: "
                    f"{confidence:.2f}->{DAILY_BIAS_MISSING_CONFIDENCE_CAP:.2f}"
                )
                confidence = DAILY_BIAS_MISSING_CONFIDENCE_CAP

        # --- session_dol fallback for NEUTRAL bias ---
        session_dol = payload.session_dol
        if (
            payload.bias_direction == BiasDirection.NEUTRAL
            and input_data.previous_session_summary is not None
        ):
            prev_mid = (
                input_data.previous_session_summary.high
                + input_data.previous_session_summary.low
            ) / Decimal(2)
            if session_dol != prev_mid:
                warnings.append("session_dol_forced_to_prev_mid")
                session_dol = prev_mid

        return SessionBiasOutput(
            engine_name=self.engine_name,
            engine_version=self.engine_version,
            generated_at=input_data.current_ts,
            bias_direction=payload.bias_direction,
            confidence=confidence,
            narrative_reason=payload.narrative_reason,
            warnings=warnings,
            session=session,
            session_dol=session_dol,
            prior_session_character=payload.prior_session_character,
            swing_quality_smooth_side=payload.swing_quality_smooth_side,
            swing_quality_jagged_side=payload.swing_quality_jagged_side,
            expansion_expectation=payload.expansion_expectation,
            expected_macro_windows=list(payload.expected_macro_windows),
        )

    def _neutral_output(
        self,
        *,
        input_data: SessionBiasInput,
        reason: str,
        warnings: list[str],
    ) -> SessionBiasOutput:
        """Build a fail-safe NEUTRAL envelope.

        Used by short-circuit paths (insufficient m15 history,
        prior_session_missing) and by the LLM-chain-exhausted fallback.
        ``session_dol`` falls back to the previous-session midpoint
        when available, otherwise to the median of available m15
        candle close (so downstream code always receives a numeric
        DOL). When neither is available we anchor to ``Decimal(0)`` —
        callers must treat NEUTRAL + confidence 0 as "ignore" anyway.
        """
        prior = input_data.previous_session_summary
        if prior is not None:
            session_dol = (prior.high + prior.low) / Decimal(2)
            prior_char = (
                input_data.prior_session_character or PriorSessionCharacter.UNCLEAR
            )
        elif input_data.m15_candles_24h:
            closes = sorted(c.close for c in input_data.m15_candles_24h)
            session_dol = closes[len(closes) // 2]
            prior_char = PriorSessionCharacter.UNCLEAR
        else:
            session_dol = Decimal(0)
            prior_char = PriorSessionCharacter.UNCLEAR

        smooth_side, jagged_side = _swing_sides_from_input(input_data.swing_quality)

        generated_at = input_data.current_ts
        if generated_at.tzinfo is None:
            generated_at = generated_at.replace(tzinfo=UTC)

        return SessionBiasOutput(
            engine_name=self.engine_name,
            engine_version=self.engine_version,
            generated_at=generated_at,
            bias_direction=BiasDirection.NEUTRAL,
            confidence=0.0,
            narrative_reason=reason,
            warnings=warnings,
            session=input_data.session_to_analyze,
            session_dol=session_dol,
            prior_session_character=prior_char,
            swing_quality_smooth_side=smooth_side,
            swing_quality_jagged_side=jagged_side,
            expansion_expectation="No expansion expectation (NEUTRAL fail-safe).",
            expected_macro_windows=[],
        )


# ---------------------------------------------------------------------------
# LLM payload (LLM-fillable subset of SessionBiasOutput)
# ---------------------------------------------------------------------------


class _LLMPayload(BaseModel):
    """LLM-fillable subset of SessionBiasOutput.

    The engine wiring (``SessionBiasEngine._build_output_from_payload``)
    layers ``engine_name`` / ``engine_version`` / ``generated_at`` on
    top after parse. ``extra="forbid"`` rejects any extra keys the LLM
    invents (per spec §5.6 — falls through to NEUTRAL fail-safe).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    bias_direction: BiasDirection
    confidence: float = Field(ge=0.0, le=1.0)
    narrative_reason: str = Field(min_length=1, max_length=2000)
    warnings: list[str] = Field(default_factory=list)

    session: SessionEnum
    session_dol: Decimal
    prior_session_character: PriorSessionCharacter
    swing_quality_smooth_side: SwingSide
    swing_quality_jagged_side: SwingSide
    expansion_expectation: str = Field(min_length=1, max_length=500)
    expected_macro_windows: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _default_prompt_path() -> Path:
    return Path(__file__).resolve().parent / "prompts" / SESSION_BIAS_DEFAULT_PROMPT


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


def _swing_sides_from_input(
    swing_quality: dict[str, str],
) -> tuple[SwingSide, SwingSide]:
    """Best-effort derive smooth/jagged sides from caller-provided dict.

    Yaml step 2 derived facts arrive as ``{"smooth_side": "high",
    "jagged_side": "low"}``. The fail-safe envelope uses these as
    structural placeholders when the LLM is not invoked. Unknown /
    missing values fall back to ``SwingSide.UNKNOWN``.
    """
    smooth_raw = swing_quality.get("smooth_side", "").lower()
    jagged_raw = swing_quality.get("jagged_side", "").lower()
    smooth = (
        SwingSide(smooth_raw) if smooth_raw in {s.value for s in SwingSide} else SwingSide.UNKNOWN
    )
    jagged = (
        SwingSide(jagged_raw) if jagged_raw in {s.value for s in SwingSide} else SwingSide.UNKNOWN
    )
    return smooth, jagged


__all__ = [
    "DAILY_BIAS_MISSING_CONFIDENCE_CAP",
    "MIN_M15_CANDLES",
    "SESSION_BIAS_DEFAULT_PROMPT",
    "SESSION_BIAS_ENGINE_NAME",
    "SESSION_BIAS_ENGINE_VERSION",
    "SESSION_BIAS_MODEL_TIER",
    "NewsEvent",
    "PriorSessionCharacter",
    "SessionBiasEngine",
    "SessionBiasInput",
    "SessionBiasOutput",
    "SessionEnum",
    "SessionSummary",
    "SwingSide",
    "WickGradientSnapshot",
]
