"""Daily Bias Engine (LLM-backed) — Sprint 1.B Phase 7 v0.

Pipeline (per ``knowledge/sops/bias/daily_bias.yaml``):

    1. Caller (scheduler @ 06:00 ET) builds a ``DailyBiasInput`` from
       data_pipeline + pda_engine state + economic calendar feed.
    2. ``DailyBiasEngine.run(input)`` loads the cached prompt template,
       serializes the input as JSON into the user block, dispatches to
       ``LLMClient.complete(...)`` with ``model_tier="daily_bias"``.
    3. The LLM returns strict JSON matching ``DailyBiasOutput`` schema;
       we parse via ``model_validate_json`` and surface any parse failure
       as a structured warning rather than a crash.

Decision #21 separation:
    - Input candles + pool snapshots + structural facts = "trigger" data
      (geometry / structure / session-break).
    - Killzone / DXY / SMT / NWOG-NDOG position / economic-calendar flags
      = quality modifiers (passed in as separate fields, surfaced in
      ``narrative_reason`` not in trigger gating).

Atom minimalism:
    Output keeps only fields downstream Confluence / Risk Manager / TG
    notifier need to make a paper-trade decision. Fields that "would be
    nice for backtest analytics" but are not required for entry gating
    are deferred to v1 (see HANDOFF.md open-loop note for v1 scope).
"""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..adapters.llm import LLMClient, LLMClientError, LLMResponse
from ..data_pipeline.models import Candle
from ..planning.models import DailyProfile

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Output enums
# ---------------------------------------------------------------------------


class BiasDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"

    @classmethod
    def _missing_(cls, value: object) -> BiasDirection | None:
        # Case-insensitive lookup — the LLM occasionally emits lower-case
        # bias directions even though the system prompt pins upper-case.
        # Without this fallback a stylistic difference would crash parsing
        # and force the Decision #21 NEUTRAL fail-safe even when the
        # provider clearly returned a directional read.
        if not isinstance(value, str):
            return None
        target = value.strip().casefold()
        for member in cls:
            if member.value.casefold() == target:
                return member
        return None


# ---------------------------------------------------------------------------
# Input model
# ---------------------------------------------------------------------------


class LiquidityPoolSnapshot(BaseModel):
    """Compact view of an active BSL/SSL pool used as LLM context.

    The full ``LiquidityPool`` model in ``pda_engine.models`` carries
    state-machine + audit fields that LLM does not need; this snapshot
    is the projection actually serialized into the prompt.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    pool_type: str = Field(description="BSL or SSL")
    price: Decimal
    formed_ts: datetime
    swept: bool


class FVGSnapshot(BaseModel):
    """Compact view of an active FVG used as LLM context."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    direction: str = Field(description="bullish or bearish")
    high: Decimal
    low: Decimal
    formed_ts: datetime
    state: str
    timeframe: str = Field(description="D1 / H4 / H1 / etc.")


class OBSnapshot(BaseModel):
    """Compact view of an active Order Block."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    direction: str
    high: Decimal
    low: Decimal
    formed_ts: datetime
    state: str
    timeframe: str


class DailyBiasInput(BaseModel):
    """Inputs for one Daily Bias inference run.

    Field grouping mirrors Decision #21:
        - HTF candles + pools + PDAs = trigger / structural data
        - kill-zone / DXY / SMT / NWOG / news flags = quality modifiers
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    # --- Identification (current ts + instrument) ---
    current_ts: datetime
    instrument: str = Field(description="e.g. NQ, ES, MNQ — informational only")

    # --- Trigger / structural data ---
    d1_candles: list[Candle] = Field(default_factory=list)
    h4_candles: list[Candle] = Field(default_factory=list)
    h1_candles: list[Candle] = Field(default_factory=list)

    bsl_pools: list[LiquidityPoolSnapshot] = Field(default_factory=list)
    ssl_pools: list[LiquidityPoolSnapshot] = Field(default_factory=list)

    active_fvgs: list[FVGSnapshot] = Field(default_factory=list)
    active_obs: list[OBSnapshot] = Field(default_factory=list)

    pdh: Decimal | None = None
    pdl: Decimal | None = None
    pwh: Decimal | None = None
    pwl: Decimal | None = None

    # --- Quality modifiers (do NOT gate emit) ---
    has_high_impact_news_today: bool | None = None
    is_holiday_week: bool | None = None
    weekly_bias_direction: BiasDirection | None = None
    weekly_bias_confidence: float | None = None


# ---------------------------------------------------------------------------
# Output model
# ---------------------------------------------------------------------------


class DailyBiasOutput(BaseModel):
    """Structured output of one Daily Bias inference.

    The LLM is required to return JSON matching this schema verbatim.
    Parse failures (malformed JSON / missing required fields) are caught
    by the engine and surfaced as warnings — direction defaults to
    ``NEUTRAL`` so downstream consumers fail safe (no trade today).
    """

    model_config = ConfigDict(extra="forbid", frozen=True, validate_assignment=True)

    bias_direction: BiasDirection
    confidence: float = Field(ge=0.0, le=1.0)
    narrative_reason: str = Field(min_length=1, max_length=2000)
    draw_on_liquidity_target: Decimal | None = None
    pdh_level: Decimal | None = None
    pdl_level: Decimal | None = None
    expected_day_type: DailyProfile = DailyProfile.UNKNOWN
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------


_DEFAULT_PROMPT_FILENAME = "daily_bias_v0.md"


class DailyBiasEngine:
    """LLM-backed Daily Bias inference engine.

    Construction:
        ``DailyBiasEngine(llm_client=..., prompt_path=...)``
        ``prompt_path`` defaults to ``bias_engine/prompts/daily_bias_v0.md``.

    Public surface:
        ``await engine.run(input)`` returns ``DailyBiasOutput``.

    The engine never raises on LLM failure — it returns a NEUTRAL
    output with the failure recorded in ``warnings`` so the scheduler /
    paper-trade loop can degrade gracefully (per SOP fallback rule
    "use prev day daily_bias + alert").
    """

    def __init__(
        self,
        *,
        llm_client: LLMClient,
        prompt_path: Path | str | None = None,
    ) -> None:
        self._llm = llm_client
        self._prompt_path = Path(prompt_path) if prompt_path else _default_prompt_path()
        self._cached_template: str | None = None

    async def run(
        self,
        input_data: DailyBiasInput,
        *,
        correlation_id: UUID | None = None,
    ) -> DailyBiasOutput:
        """Run one Daily Bias inference.

        Args:
            input_data: structured inputs (HTF candles + pool snapshots +
                quality modifiers).
            correlation_id: optional uuid to thread through the LLM call log
                so the resulting ``llm_call_log`` row joins the corresponding
                ``audit_log`` row from the bar pipeline (INN-197 deeper-fix).

        Returns:
            ``DailyBiasOutput``. Always returns — LLM / parse failures
            are captured into ``warnings`` and ``bias_direction`` defaults
            to ``NEUTRAL`` (fail-safe; SOP "stillness is king").
        """
        system_block, user_block = self._build_prompt(input_data)
        try:
            response: LLMResponse = await self._llm.complete(
                system=system_block,
                user=user_block,
                model_tier="daily_bias",
                prompt_cache=True,
                correlation_id=correlation_id,
            )
        except LLMClientError as exc:
            logger.error("LLM provider chain exhausted: %s", exc)
            return DailyBiasOutput(
                bias_direction=BiasDirection.NEUTRAL,
                confidence=0.0,
                narrative_reason="LLM provider chain exhausted; fallback to NEUTRAL.",
                warnings=[f"llm_error: {exc!s}"],
            )

        return self._parse_response(response)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _build_prompt(self, input_data: DailyBiasInput) -> tuple[str, str]:
        """Split the prompt into (system, user) blocks.

        The system block is the whole template (cacheable); the user
        block is the per-call serialized input JSON.
        """
        template = self._load_template()
        user_json = input_data.model_dump_json(indent=2)
        user_block = (
            "## Today's Daily Bias inputs (JSON)\n\n"
            "```json\n"
            f"{user_json}\n"
            "```\n\n"
            "Return ONLY a JSON object matching the DailyBiasOutput schema "
            "described in the system prompt. No prose outside the JSON."
        )
        return template, user_block

    def _load_template(self) -> str:
        """Read the prompt markdown file; cache once per engine instance."""
        if self._cached_template is None:
            self._cached_template = self._prompt_path.read_text(encoding="utf-8")
        return self._cached_template

    @staticmethod
    def _parse_response(response: LLMResponse) -> DailyBiasOutput:
        """Parse LLM raw text into ``DailyBiasOutput``; fail-safe to NEUTRAL.

        The LLM occasionally wraps JSON in ```json ... ``` fences or
        prepends prose despite instructions — we strip leading prose by
        slicing from the first ``{`` to the last ``}`` before
        ``model_validate_json``.
        """
        raw = response.text.strip()
        json_blob = _extract_json_blob(raw)
        try:
            return DailyBiasOutput.model_validate_json(json_blob)
        except ValidationError as exc:
            logger.error("DailyBiasOutput parse failed: %s", exc)
            return DailyBiasOutput(
                bias_direction=BiasDirection.NEUTRAL,
                confidence=0.0,
                narrative_reason=(
                    "LLM returned malformed output; fallback to NEUTRAL. "
                    f"Raw text head: {raw[:200]!r}"
                ),
                warnings=[f"parse_error: {exc.errors()[:3]}"],
            )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _default_prompt_path() -> Path:
    return Path(__file__).resolve().parent / "prompts" / _DEFAULT_PROMPT_FILENAME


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
        # take content inside the first ```json ... ``` fence
        start = raw.find("```json") + len("```json")
        end = raw.find("```", start)
        if end > start:
            return raw[start:end].strip()
    first = raw.find("{")
    last = raw.rfind("}")
    if first >= 0 and last > first:
        return raw[first : last + 1]
    return raw
