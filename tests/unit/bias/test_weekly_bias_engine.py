"""WeeklyBiasEngine unit tests — M2 INN-160 v0.1.

NEVER hits a real API. The ``LLMClient`` dependency is replaced with a
fake ``_FakeLLM`` whose ``complete()`` returns scripted responses, so
the engine's prompt assembly + response parsing + post-process rules +
fail-safe fallbacks are exercised in isolation.

Coverage matrix (per INN-160 DoD ≥ 25 cases):

    Bullish path:        4 cases (well-formed, fence-wrapped, prose-wrapped, key-levels round-trip)
    Bearish path:        3 cases (well-formed, with secondary_dol, with caution_days)
    Neutral path:        4 cases (consolidation profile preserved, low-conf primary_dol fallback,
                                  incompatible profile demoted, cold start no last week)
    Fail-safe:           5 cases (LLM exhaustion, malformed JSON, schema violation, empty body,
                                  enum hallucination)
    Post-process:        4 cases (low-conf profile demote, NEUTRAL-incompatible demote,
                                  bad ISO caution day dropped, monthly-bias-missing warning preserved)
    Cache / wiring:      3 cases (cache_key ISO week format, model_tier wired, prompt_cache=True)
    Prompt / template:   3 cases (file exists with required sections, template cached on engine,
                                  user block contains serialized JSON)
    Output / validation: 4 cases (engine_name/version stamped, generated_at echoes current_ts,
                                  insufficient weekly candles short-circuits, profile demote
                                  warning surfaces)

Total: 30 cases (DoD: ≥ 25).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast

import pytest

from ict_trader.adapters.llm import LLMClient, LLMClientError, LLMResponse
from ict_trader.bias_engine import (
    MIN_WEEKLY_CANDLES,
    PROFILE_MATCH_MIN_CONFIDENCE,
    WEEKLY_BIAS_DEFAULT_PROMPT,
    WEEKLY_BIAS_ENGINE_NAME,
    WEEKLY_BIAS_ENGINE_VERSION,
    WEEKLY_BIAS_MODEL_TIER,
    BiasDirection,
    FVGSnapshot,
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
from ict_trader.data_pipeline.models import Candle, Timeframe

# ---------------------------------------------------------------------------
# Fake LLM client
# ---------------------------------------------------------------------------


class _FakeLLM:
    """Stand-in for ``LLMClient`` — returns scripted responses or raises."""

    def __init__(
        self,
        *,
        text: str = "",
        raise_exc: Exception | None = None,
    ) -> None:
        self.text = text
        self.raise_exc = raise_exc
        self.calls: list[dict[str, Any]] = []

    async def complete(
        self,
        *,
        system: str,
        user: str,
        model_tier: str,
        prompt_cache: bool = True,
    ) -> LLMResponse:
        self.calls.append(
            {
                "system": system,
                "user": user,
                "model_tier": model_tier,
                "prompt_cache": prompt_cache,
            }
        )
        if self.raise_exc is not None:
            raise self.raise_exc
        return LLMResponse(
            text=self.text,
            model="deepseek-reasoner",
            provider="deepseek",
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _ipda(position: WeeklyPricePosition = WeeklyPricePosition.PREMIUM) -> IPDAState:
    return IPDAState(
        range_high=Decimal("18250.00"),
        range_low=Decimal("17680.00"),
        eq=Decimal("17965.00"),
        quartile_25=Decimal("17822.50"),
        quartile_75=Decimal("18107.50"),
        current_price=Decimal("18120.00"),
        position=position,
    )


def _weekly_candle(week_offset: int) -> Candle:
    # Timeframe enum lacks W1 in v0 (data_pipeline scope, not B1) — engine
    # only counts list length, doesn't validate timeframe, so D1 fixture
    # is functionally equivalent for these tests. CCR may add W1 later.
    base_ts = datetime(2026, 3, 2, tzinfo=UTC)
    ts = base_ts.replace(day=2 + week_offset)
    open_p = Decimal("17900") + Decimal(week_offset * 30)
    return Candle(
        symbol="NQ",
        timeframe=Timeframe.D1,
        ts_utc=ts,
        open=open_p,
        high=open_p + Decimal("60"),
        low=open_p - Decimal("40"),
        close=open_p + Decimal("20"),
        volume=Decimal("1000"),
    )


def _make_input(
    *,
    weekly_candle_count: int = MIN_WEEKLY_CANDLES,
    monthly_bias: MonthlyBiasReference | None = None,
    last_week: WeeklyBiasOutput | None = None,
    news: list[NewsEvent] | None = None,
    current_ts: datetime | None = None,
) -> WeeklyBiasInput:
    return WeeklyBiasInput(
        current_ts=current_ts or datetime(2026, 5, 4, 22, 0, tzinfo=UTC),
        instrument="NQ",
        weekly_candles_10w=[_weekly_candle(i) for i in range(weekly_candle_count)],
        daily_candles_30d=[],
        ipda_20_day_state=_ipda(),
        pmh=Decimal("18450.00"),
        pml=Decimal("17500.00"),
        pwh=Decimal("18250.00"),
        pwl=Decimal("17820.00"),
        current_nwog=FVGSnapshot(
            direction="bullish",
            high=Decimal("18180.00"),
            low=Decimal("18095.00"),
            formed_ts=datetime(2026, 5, 4, 22, 0, tzinfo=UTC),
            state="active",
            timeframe="weekly",
        ),
        monthly_bias=monthly_bias,
        news_events_week=news,
        last_week_weekly_output=last_week,
    )


def _good_output_json(
    *,
    bias_direction: str = "BULLISH",
    confidence: float = 0.68,
    matched_profile: str = "VII_CONSOLIDATION_MIDWEEK_RALLY",
    primary_dol: str = "18250.00",
    secondary_dol: str | None = "18450.00",
    expected_pivot_day: str | None = "Wed",
    caution_days: list[str] | None = None,
    warnings: list[str] | None = None,
    key_levels: list[str] | None = None,
    extra: dict[str, Any] | None = None,
) -> str:
    payload: dict[str, Any] = {
        "bias_direction": bias_direction,
        "confidence": confidence,
        "narrative_reason": (
            "TRIGGER: Price 18120 in IPDA premium quartile; weekly HL/HH "
            "structure intact; current_nwog 18095-18180 unswept active; "
            "PWH 18250 untouched is primary DOL. "
            "QUALITY: monthly_bias 缺失 cap confidence 0.7; "
            "caution day FOMC noted; profile match VII midweek rally."
        ),
        "ipda_20d_range_high": "18250.00",
        "ipda_20d_range_low": "17680.00",
        "current_price_position": "premium",
        "primary_dol": primary_dol,
        "secondary_dol": secondary_dol,
        "matched_weekly_profile": matched_profile,
        "expected_pivot_day": expected_pivot_day,
        "key_levels": key_levels
        if key_levels is not None
        else ["18250.00", "18107.50", "17965.00", "17680.00"],
        "caution_days": caution_days if caution_days is not None else [],
        "warnings": warnings if warnings is not None else ["monthly_bias_unavailable_v0"],
    }
    if extra:
        payload.update(extra)
    return json.dumps(payload)


def _engine(
    text: str = "", raise_exc: Exception | None = None
) -> tuple[WeeklyBiasEngine, _FakeLLM]:
    fake = _FakeLLM(text=text, raise_exc=raise_exc)
    eng = WeeklyBiasEngine(llm_client=cast(LLMClient, fake))
    return eng, fake


# ---------------------------------------------------------------------------
# Bullish path (4)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bullish_well_formed_json_round_trip() -> None:
    eng, _ = _engine(text=_good_output_json())
    out = await eng.run(_make_input())
    assert isinstance(out, WeeklyBiasOutput)
    assert out.bias_direction == BiasDirection.BULLISH
    assert out.confidence == pytest.approx(0.68)
    assert out.matched_weekly_profile == WeeklyProfileID.VII_CONSOLIDATION_MIDWEEK_RALLY
    assert out.expected_pivot_day == PivotDay.WED
    assert out.primary_dol == Decimal("18250.00")
    assert out.secondary_dol == Decimal("18450.00")


@pytest.mark.asyncio
async def test_bullish_extracts_json_from_code_fence() -> None:
    fenced = "Here is the answer:\n```json\n" + _good_output_json() + "\n```\nDone."
    eng, _ = _engine(text=fenced)
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.BULLISH
    assert out.matched_weekly_profile == WeeklyProfileID.VII_CONSOLIDATION_MIDWEEK_RALLY


@pytest.mark.asyncio
async def test_bullish_extracts_json_from_leading_prose() -> None:
    raw = "I think the bias is bullish this week. " + _good_output_json() + " Done."
    eng, _ = _engine(text=raw)
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.BULLISH


@pytest.mark.asyncio
async def test_bullish_key_levels_decimals_preserved() -> None:
    eng, _ = _engine(
        text=_good_output_json(
            key_levels=["18250.00", "18107.50", "17965.00", "17822.50", "17680.00"]
        )
    )
    out = await eng.run(_make_input())
    assert out.key_levels == [
        Decimal("18250.00"),
        Decimal("18107.50"),
        Decimal("17965.00"),
        Decimal("17822.50"),
        Decimal("17680.00"),
    ]


# ---------------------------------------------------------------------------
# Bearish path (3)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bearish_well_formed_with_pivot_thu() -> None:
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="BEARISH",
            confidence=0.72,
            matched_profile="VI_CONSOLIDATION_THU_BEARISH_REVERSAL",
            primary_dol="17680.00",
            secondary_dol="17500.00",
            expected_pivot_day="Thu",
        )
    )
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.BEARISH
    assert out.matched_weekly_profile == WeeklyProfileID.VI_CONSOLIDATION_THU_BEARISH_REVERSAL
    assert out.expected_pivot_day == PivotDay.THU
    assert out.primary_dol == Decimal("17680.00")
    assert out.secondary_dol == Decimal("17500.00")


@pytest.mark.asyncio
async def test_bearish_with_no_secondary_dol() -> None:
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="BEARISH",
            confidence=0.6,
            matched_profile="IV_WEDNESDAY_HIGH",
            primary_dol="17820.00",
            secondary_dol=None,
            expected_pivot_day="Wed",
        )
    )
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.BEARISH
    assert out.secondary_dol is None
    assert out.matched_weekly_profile == WeeklyProfileID.IV_WEDNESDAY_HIGH


@pytest.mark.asyncio
async def test_bearish_caution_days_round_trip() -> None:
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="BEARISH",
            confidence=0.65,
            matched_profile="II_CLASSIC_TUESDAY_HIGH",
            caution_days=["2026-05-07", "2026-05-09"],
        )
    )
    out = await eng.run(_make_input())
    assert out.caution_days == ["2026-05-07", "2026-05-09"]
    # No drop warnings for valid ISO dates
    assert not any("caution_day_dropped" in w for w in out.warnings)


# ---------------------------------------------------------------------------
# Neutral path (4)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_neutral_consolidation_profile_preserved() -> None:
    """NEUTRAL + VII consolidation profile is allowed (NEUTRAL-compatible)."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="NEUTRAL",
            confidence=0.6,  # above PROFILE_MATCH_MIN_CONFIDENCE so profile is preserved
            matched_profile="VII_CONSOLIDATION_MIDWEEK_RALLY",
            expected_pivot_day=None,
        )
    )
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert out.matched_weekly_profile == WeeklyProfileID.VII_CONSOLIDATION_MIDWEEK_RALLY
    assert not any("profile_demoted_neutral_incompatible" in w for w in out.warnings)
    assert not any("profile_demoted_low_confidence" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_neutral_low_confidence_primary_dol_fallback_to_range_mid() -> None:
    """NEUTRAL bias + confidence < 0.3 → primary_dol forced to range mid."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="NEUTRAL",
            confidence=0.1,
            matched_profile="UNKNOWN",
            primary_dol="99999.00",
            expected_pivot_day=None,
        )
    )
    out = await eng.run(_make_input())
    expected_mid = (Decimal("18250.00") + Decimal("17680.00")) / Decimal(2)
    assert out.primary_dol == expected_mid
    assert any("primary_dol_forced_to_range_mid_low_confidence_neutral" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_neutral_incompatible_profile_demoted_to_unknown() -> None:
    """NEUTRAL + I_CLASSIC_TUESDAY_LOW (directional) → demoted to UNKNOWN with warning."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="NEUTRAL",
            confidence=0.6,
            matched_profile="I_CLASSIC_TUESDAY_LOW",
            primary_dol="17965.00",
        )
    )
    out = await eng.run(_make_input())
    assert out.matched_weekly_profile == WeeklyProfileID.UNKNOWN
    assert any("profile_demoted_neutral_incompatible" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_neutral_cold_start_no_last_week_no_crash() -> None:
    """Cold start (last_week_weekly_output=None) does not raise."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="NEUTRAL",
            confidence=0.55,
            matched_profile="UNKNOWN",
        )
    )
    out = await eng.run(_make_input(last_week=None))
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert out.matched_weekly_profile == WeeklyProfileID.UNKNOWN


# ---------------------------------------------------------------------------
# Fail-safe (5)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fail_safe_llm_chain_exhausted() -> None:
    eng, _ = _engine(raise_exc=LLMClientError("all providers dead"))
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert out.confidence == 0.0
    assert out.matched_weekly_profile == WeeklyProfileID.UNKNOWN
    assert any("llm_chain_exhausted" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_fail_safe_malformed_json_returns_neutral() -> None:
    eng, _ = _engine(text="this is not json at all, just prose")
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert any("parse_error" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_fail_safe_schema_violation_returns_neutral() -> None:
    bad = json.dumps({"bias": "UP", "score": 0.9})  # wrong shape
    eng, _ = _engine(text=bad)
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert any("parse_error" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_fail_safe_empty_body_returns_neutral() -> None:
    eng, _ = _engine(text="")
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert any("parse_error" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_fail_safe_unknown_enum_returns_neutral() -> None:
    """LLM hallucinates an enum value not in the contract → fail-safe."""
    eng, _ = _engine(text=_good_output_json(matched_profile="XIII_FANTASY_PROFILE_NOT_REAL"))
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert any("parse_error" in w for w in out.warnings)


# ---------------------------------------------------------------------------
# Post-process (4)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_process_low_confidence_profile_demoted() -> None:
    """confidence < 0.55 → matched_weekly_profile forced to UNKNOWN."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="BULLISH",
            confidence=PROFILE_MATCH_MIN_CONFIDENCE - 0.05,
            matched_profile="I_CLASSIC_TUESDAY_LOW",
            primary_dol="17822.50",
        )
    )
    out = await eng.run(_make_input())
    assert out.matched_weekly_profile == WeeklyProfileID.UNKNOWN
    assert any("profile_demoted_low_confidence" in w for w in out.warnings)
    assert out.bias_direction == BiasDirection.BULLISH  # direction preserved


@pytest.mark.asyncio
async def test_post_process_high_confidence_profile_preserved() -> None:
    """confidence >= 0.55 → matched_weekly_profile preserved as LLM picked it."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="BULLISH",
            confidence=PROFILE_MATCH_MIN_CONFIDENCE + 0.01,
            matched_profile="I_CLASSIC_TUESDAY_LOW",
            primary_dol="17822.50",
        )
    )
    out = await eng.run(_make_input())
    assert out.matched_weekly_profile == WeeklyProfileID.I_CLASSIC_TUESDAY_LOW
    assert not any("profile_demoted_low_confidence" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_post_process_bad_iso_caution_day_dropped() -> None:
    """Caution_day strings that aren't ISO YYYY-MM-DD are dropped + warned."""
    eng, _ = _engine(
        text=_good_output_json(caution_days=["2026-05-07", "next Wednesday", "2026-13-99"])
    )
    out = await eng.run(_make_input())
    assert out.caution_days == ["2026-05-07"]
    drop_warnings = [w for w in out.warnings if "caution_day_dropped_bad_iso" in w]
    assert len(drop_warnings) == 2


@pytest.mark.asyncio
async def test_post_process_llm_warnings_passthrough_combined() -> None:
    """LLM-provided warnings are preserved alongside post-process warnings."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="BULLISH",
            confidence=0.4,
            matched_profile="III_WEDNESDAY_LOW",
            warnings=["monthly_bias_unavailable_v0", "weekly_mss_detected"],
        )
    )
    out = await eng.run(_make_input())
    assert "monthly_bias_unavailable_v0" in out.warnings
    assert "weekly_mss_detected" in out.warnings
    # And post-process added its own demote warning
    assert any("profile_demoted_low_confidence" in w for w in out.warnings)


# ---------------------------------------------------------------------------
# Cache / wiring (3)
# ---------------------------------------------------------------------------


def test_cache_key_iso_week_format() -> None:
    eng, _ = _engine()
    inp = _make_input(current_ts=datetime(2026, 5, 4, 22, 0, tzinfo=UTC))
    iso_year, iso_week, _ = inp.current_ts.isocalendar()
    expected = f"cache:other:bias:weekly:{iso_year}:{iso_week:02d}"
    assert eng.cache_key(inp) == expected
    # Sanity — same week different day yields same key
    inp2 = _make_input(current_ts=datetime(2026, 5, 5, 12, 0, tzinfo=UTC))
    assert eng.cache_key(inp2) == eng.cache_key(inp)


def test_cache_key_year_boundary_isoweek_correct() -> None:
    """ISO calendar boundary (week 1 may belong to prior calendar year)."""
    eng, _ = _engine()
    # 2026-01-01 Thursday is ISO week 1 of 2026
    inp = _make_input(current_ts=datetime(2026, 1, 1, 12, 0, tzinfo=UTC))
    assert eng.cache_key(inp) == "cache:other:bias:weekly:2026:01"


@pytest.mark.asyncio
async def test_run_calls_llm_with_weekly_bias_tier_and_cache_on() -> None:
    eng, fake = _engine(text=_good_output_json())
    await eng.run(_make_input())
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["model_tier"] == WEEKLY_BIAS_MODEL_TIER == "weekly_bias"
    assert call["prompt_cache"] is True
    # System prompt should contain key methodology directives
    assert "Weekly Bias" in call["system"]
    assert "WeeklyBiasOutput" in call["system"]
    assert "TRIGGER" in call["system"] and "QUALITY" in call["system"]
    # User block should contain serialized JSON payload
    assert "This week's Weekly Bias inputs" in call["user"]
    assert "NQ" in call["user"]


# ---------------------------------------------------------------------------
# Prompt / template (3)
# ---------------------------------------------------------------------------


def test_prompt_template_file_exists_and_has_required_sections() -> None:
    """Prompt template must exist and cite the 6 SOP steps + schema."""
    from pathlib import Path

    here = Path(__file__).resolve()
    repo_root = here.parents[3]
    prompt_path = (
        repo_root / "src" / "ict_trader" / "bias_engine" / "prompts" / WEEKLY_BIAS_DEFAULT_PROMPT
    )
    assert prompt_path.exists(), f"Prompt template missing at {prompt_path}"
    text = prompt_path.read_text(encoding="utf-8")
    # 6 SOP step headers
    for step in (
        "1. IPDA 20-Day Range",
        "2. HTF Orderflow",
        "3. Weekly Range Profile",
        "4. Draw on Liquidity",
        "5. Economic-calendar caution_days",
        "6. 综合 Weekly Bias",
    ):
        assert step in text, f"Prompt missing SOP section: {step!r}"
    # 12 profile enum names listed
    for profile in (
        "I_CLASSIC_TUESDAY_LOW",
        "II_CLASSIC_TUESDAY_HIGH",
        "VII_CONSOLIDATION_MIDWEEK_RALLY",
        "X_SEEK_AND_DESTROY_BEARISH_FRIDAY",
        "XII_WEDNESDAY_WEEKLY_BEARISH_REVERSAL",
    ):
        assert profile in text
    # confidence cap rules + monthly missing handling
    assert "monthly_bias_unavailable_v0" in text
    assert "BULLISH" in text and "BEARISH" in text and "NEUTRAL" in text
    assert "WeeklyBiasOutput" in text


@pytest.mark.asyncio
async def test_engine_caches_template_after_first_load() -> None:
    """Template loaded once per engine instance to avoid disk IO every call."""
    eng, fake = _engine(text=_good_output_json())
    await eng.run(_make_input())
    await eng.run(_make_input())
    assert eng._cached_template is not None
    assert len(fake.calls) == 2
    assert fake.calls[0]["system"] == fake.calls[1]["system"]


@pytest.mark.asyncio
async def test_user_block_contains_serialized_input_fields() -> None:
    """User block JSON must include core trigger fields so LLM can read them."""
    eng, fake = _engine(text=_good_output_json())
    monthly = MonthlyBiasReference(
        direction=BiasDirection.BULLISH,
        confidence=0.6,
        primary_monthly_dol=Decimal("18450.00"),
        quarterly_shift_flag=False,
        intermarket_alignment="aligned",
    )
    await eng.run(_make_input(monthly_bias=monthly))
    user = fake.calls[0]["user"]
    # Decimal serialised as string per Pydantic v2 default
    assert '"range_high": "18250.00"' in user
    assert '"intermarket_alignment": "aligned"' in user
    assert '"instrument": "NQ"' in user


# ---------------------------------------------------------------------------
# Output / validation (4)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_output_engine_name_and_version_stamped() -> None:
    eng, _ = _engine(text=_good_output_json())
    out = await eng.run(_make_input())
    assert out.engine_name == WEEKLY_BIAS_ENGINE_NAME == "weekly"
    assert out.engine_version == WEEKLY_BIAS_ENGINE_VERSION == "v0.1"


@pytest.mark.asyncio
async def test_output_generated_at_echoes_input_current_ts() -> None:
    """Wiring fills generated_at from input.current_ts (per spec §2.3)."""
    ts = datetime(2026, 5, 4, 22, 0, tzinfo=UTC)
    eng, _ = _engine(text=_good_output_json())
    out = await eng.run(_make_input(current_ts=ts))
    assert out.generated_at == ts


@pytest.mark.asyncio
async def test_insufficient_weekly_history_short_circuits_no_llm_call() -> None:
    """< 10 weekly candles → engine refuses to call LLM (cost guard)."""
    eng, fake = _engine(text=_good_output_json())
    out = await eng.run(_make_input(weekly_candle_count=5))
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert "insufficient_weekly_history" in out.warnings
    # Critically: no LLM call happened
    assert fake.calls == []
    # primary_dol falls back to range mid in the NEUTRAL envelope
    expected_mid = (Decimal("18250.00") + Decimal("17680.00")) / Decimal(2)
    assert out.primary_dol == expected_mid


def test_output_rejects_invalid_confidence_via_pydantic() -> None:
    """Confidence must be ``[0, 1]`` (Pydantic invariant)."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        WeeklyBiasOutput(
            generated_at=datetime(2026, 5, 4, 22, 0, tzinfo=UTC),
            bias_direction=BiasDirection.BULLISH,
            confidence=1.5,
            narrative_reason="x",
            ipda_20d_range_high=Decimal("1"),
            ipda_20d_range_low=Decimal("0"),
            current_price_position=WeeklyPricePosition.PREMIUM,
            primary_dol=Decimal("0.5"),
        )


def test_output_rejects_empty_narrative_via_pydantic() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        WeeklyBiasOutput(
            generated_at=datetime(2026, 5, 4, 22, 0, tzinfo=UTC),
            bias_direction=BiasDirection.NEUTRAL,
            confidence=0.0,
            narrative_reason="",
            ipda_20d_range_high=Decimal("1"),
            ipda_20d_range_low=Decimal("0"),
            current_price_position=WeeklyPricePosition.EQUILIBRIUM,
            primary_dol=Decimal("0.5"),
        )
