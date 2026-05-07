"""IntradayBiasEngine unit tests — M2 INN-162 v0.1.

NEVER hits a real API. The ``LLMClient`` dependency is replaced with a
fake ``_FakeLLM`` whose ``complete()`` returns scripted responses, so
the engine's prompt assembly + response parsing + post-process rules +
fail-safe fallbacks are exercised in isolation.

Coverage matrix (per INN-162 DoD ≥ 25 cases):

    Bullish path:        4 cases (well-formed LR-NYC, fence-wrapped, prose-wrapped, manipulation profile)
    Bearish path:        3 cases (well-formed LR-NYC bearish, NY reversal bearish, secondary entry-model)
    Neutral path:        4 cases (NO_MATCH NEUTRAL preserved, weekday-misaligned cap, htf-disagreement cap,
                                  cold-start no daily/weekly)
    Fail-safe:           5 cases (LLM exhaustion, malformed JSON, schema violation, empty body,
                                  enum hallucination)
    Pre-flight:          3 cases (insufficient m15, london session mismatch, exact-24-candles passes)
    Post-process:        7 cases (NO_MATCH bias forced NEUTRAL, entry-model whitelist filter,
                                  weekday corrected, daily-bias missing cap, weekly-bias missing cap,
                                  daily-bias-stale cap, htf-disagreement cap)
    Cache / wiring:      3 cases (cache_key date format, model_tier wired, system+user blocks)
    Prompt / template:   3 cases (file exists with required sections, template cached, user block
                                  contains serialized JSON)
    Output / validation: 4 cases (engine_name/version stamped, generated_at echoes current_ts,
                                  Pydantic invariants confidence + unified_invalidation,
                                  duplicate entry models de-duped)

Total: 36 cases (DoD: ≥ 25).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast

import pytest
from pydantic import ValidationError

from ict_trader.adapters.llm import LLMClient, LLMClientError, LLMResponse
from ict_trader.bias_engine import (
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
    BiasDirection,
    DailyBiasOutput,
    IntradayBiasEngine,
    IntradayBiasInput,
    IntradayBiasOutput,
    IPDAState,
    MatchedDailyProfile,
    PivotDay,
    SessionEnum,
    SessionSummary,
    WeekdayEnum,
    WeekdayProfile,
    WeeklyBiasOutput,
    WeeklyPricePosition,
    WeeklyProfileID,
)
from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.planning.models import DailyProfile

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
            model="deepseek-chat",
            provider="deepseek",
        )


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------


_DEFAULT_TS = datetime(2026, 5, 6, 11, 0, tzinfo=UTC)  # 2026-05-06 Tue 07:00 ET


def _m15_candle(idx: int) -> Candle:
    base_ts = datetime(2026, 5, 6, 0, 0, tzinfo=UTC)
    minutes = idx * 15
    ts = base_ts.replace(hour=minutes // 60, minute=minutes % 60)
    open_p = Decimal("18100") + Decimal(idx)
    return Candle(
        symbol="NQ",
        timeframe=Timeframe.M15,
        ts_utc=ts,
        open=open_p,
        high=open_p + Decimal("5"),
        low=open_p - Decimal("3"),
        close=open_p + Decimal("2"),
        volume=Decimal("100"),
    )


def _london_summary(session: SessionEnum = SessionEnum.LONDON) -> SessionSummary:
    return SessionSummary(
        session=session,
        high=Decimal("18180.00"),
        low=Decimal("18080.00"),
        open=Decimal("18100.00"),
        close=Decimal("18175.00"),
        closed_at=datetime(2026, 5, 6, 11, 0, tzinfo=UTC),
        swept_liquidity=["EQH"],
        notable_structure=["MSS_bullish", "DISPLACEMENT_bullish"],
    )


def _daily_bias_bull() -> DailyBiasOutput:
    return DailyBiasOutput(
        bias_direction=BiasDirection.BULLISH,
        confidence=0.72,
        narrative_reason=(
            "TRIGGER: PDH 18120 swept Mon NY PM; H4 BSL 18250 untapped. "
            "QUALITY: weekly bullish + DXY no flag."
        ),
        draw_on_liquidity_target=Decimal("18250.00"),
        pdh_level=Decimal("18120.00"),
        pdl_level=Decimal("17980.00"),
        expected_day_type=DailyProfile.T1_TREND_BULLISH_OLHC,
        warnings=[],
    )


def _daily_bias_bear() -> DailyBiasOutput:
    return DailyBiasOutput(
        bias_direction=BiasDirection.BEARISH,
        confidence=0.7,
        narrative_reason="TRIGGER: structure bearish. QUALITY: weekly bearish.",
        draw_on_liquidity_target=Decimal("17820.00"),
        pdh_level=Decimal("18120.00"),
        pdl_level=Decimal("17980.00"),
        expected_day_type=DailyProfile.T2_TREND_BEARISH_OHLC,
        warnings=[],
    )


def _weekly_bias_bull() -> WeeklyBiasOutput:
    ipda = IPDAState(
        range_high=Decimal("18250.00"),
        range_low=Decimal("17680.00"),
        eq=Decimal("17965.00"),
        quartile_25=Decimal("17822.50"),
        quartile_75=Decimal("18107.50"),
        current_price=Decimal("18120.00"),
        position=WeeklyPricePosition.PREMIUM,
    )
    return WeeklyBiasOutput(
        generated_at=datetime(2026, 5, 3, 22, 0, tzinfo=UTC),
        bias_direction=BiasDirection.BULLISH,
        confidence=0.68,
        narrative_reason=(
            "TRIGGER: weekly HH/HL premium quartile. "
            "QUALITY: monthly_bias_unavailable_v0 cap 0.7."
        ),
        warnings=["monthly_bias_unavailable_v0"],
        ipda_20d_range_high=ipda.range_high,
        ipda_20d_range_low=ipda.range_low,
        current_price_position=WeeklyPricePosition.PREMIUM,
        primary_dol=Decimal("18250.00"),
        secondary_dol=Decimal("18450.00"),
        matched_weekly_profile=WeeklyProfileID.VII_CONSOLIDATION_MIDWEEK_RALLY,
        expected_pivot_day=PivotDay.WED,
        key_levels=[Decimal("18250.00"), Decimal("17965.00"), Decimal("17680.00")],
        caution_days=[],
    )


def _weekly_bias_bear() -> WeeklyBiasOutput:
    return WeeklyBiasOutput(
        generated_at=datetime(2026, 5, 3, 22, 0, tzinfo=UTC),
        bias_direction=BiasDirection.BEARISH,
        confidence=0.7,
        narrative_reason="TRIGGER: weekly LH/LL. QUALITY: bearish week.",
        warnings=[],
        ipda_20d_range_high=Decimal("18250.00"),
        ipda_20d_range_low=Decimal("17680.00"),
        current_price_position=WeeklyPricePosition.DISCOUNT,
        primary_dol=Decimal("17680.00"),
        secondary_dol=None,
        matched_weekly_profile=WeeklyProfileID.IV_WEDNESDAY_HIGH,
        expected_pivot_day=PivotDay.WED,
        key_levels=[Decimal("17680.00"), Decimal("17965.00")],
        caution_days=[],
    )


_UNSET = object()


def _make_input(
    *,
    candle_count: int = MIN_M15_CANDLES,
    daily_bias: DailyBiasOutput | None | object = _UNSET,
    weekly_bias: WeeklyBiasOutput | None | object = _UNSET,
    london_summary: SessionSummary | None = None,
    day_of_week: WeekdayEnum = WeekdayEnum.TUE,
    current_ts: datetime | None = None,
) -> IntradayBiasInput:
    """Build an IntradayBiasInput.

    ``daily_bias`` / ``weekly_bias`` accept three states:
        - ``_UNSET`` (default): populated with the bullish fixture.
        - ``None``: explicitly None — engine sees a missing HTF reference.
        - a concrete ``DailyBiasOutput`` / ``WeeklyBiasOutput``: used verbatim.
    """
    resolved_daily = _daily_bias_bull() if daily_bias is _UNSET else daily_bias
    resolved_weekly = _weekly_bias_bull() if weekly_bias is _UNSET else weekly_bias
    return IntradayBiasInput(
        current_ts=current_ts or _DEFAULT_TS,
        instrument="NQ",
        daily_bias=cast(DailyBiasOutput | None, resolved_daily),
        weekly_bias=cast(WeeklyBiasOutput | None, resolved_weekly),
        london_session_summary=london_summary or _london_summary(),
        m15_candles_current_day=[_m15_candle(i) for i in range(candle_count)],
        pdh=Decimal("18120.00"),
        pdl=Decimal("17980.00"),
        daily_open=Decimal("18105.00"),
        day_of_week=day_of_week,
    )


def _good_output_json(
    *,
    bias_direction: str = "BULLISH",
    confidence: float = 0.69,
    matched_profile: str = "LONDON_REV_NY_CONT",
    profile_confidence: float = 0.72,
    weekday_profile: str = "Tue_digest",
    weekly_profile_alignment: bool | None = True,
    expected_ny_am: str = (
        "NY AM 09:30-10:00 ET killzone 上行扫 BSL 18250;09:00-09:30 retracement OTE/Unicorn 入场窗口。"
    ),
    expected_ny_pm: str = (
        "NY PM 13:30-15:00 ET 若 NY AM 已达 18250 → consolidation;若未达 → second push."
    ),
    recommended_models: list[str] | None = None,
    unified_invalidation: str = (
        "London 已朝 daily bias 方向扩张 → 今日低概率;当前 London 收 18175 < daily DOL 18250 → 仍未扩张。"
    ),
    warnings: list[str] | None = None,
    extra: dict[str, Any] | None = None,
) -> str:
    payload: dict[str, Any] = {
        "bias_direction": bias_direction,
        "confidence": confidence,
        "narrative_reason": (
            "TRIGGER: London 收 18175 + sweep EQH + MSS_bullish 表明 London 已完成日内低 + reversal;"
            "NY 顺 daily bias 延续概率高 → LR > NY Cont profile (Profile #1)。"
            "QUALITY: daily 0.72 + weekly 0.68 强 alignment;Tue digest weekday profile."
        ),
        "matched_daily_profile": matched_profile,
        "profile_confidence": profile_confidence,
        "weekday_profile": weekday_profile,
        "weekly_profile_alignment": weekly_profile_alignment,
        "expected_ny_am_behavior": expected_ny_am,
        "expected_ny_pm_behavior": expected_ny_pm,
        "recommended_entry_models": recommended_models
        if recommended_models is not None
        else ["UNICORN", "OTE"],
        "unified_invalidation": unified_invalidation,
        "warnings": warnings if warnings is not None else [],
    }
    if extra:
        payload.update(extra)
    return json.dumps(payload)


def _engine(
    text: str = "", raise_exc: Exception | None = None
) -> tuple[IntradayBiasEngine, _FakeLLM]:
    fake = _FakeLLM(text=text, raise_exc=raise_exc)
    eng = IntradayBiasEngine(llm_client=cast(LLMClient, fake))
    return eng, fake


# ---------------------------------------------------------------------------
# Bullish path (4)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bullish_lr_nyc_well_formed_round_trip() -> None:
    eng, _ = _engine(text=_good_output_json())
    out = await eng.run(_make_input())
    assert isinstance(out, IntradayBiasOutput)
    assert out.bias_direction == BiasDirection.BULLISH
    assert out.confidence == pytest.approx(0.69)
    assert out.matched_daily_profile == MatchedDailyProfile.LONDON_REV_NY_CONT
    assert out.profile_confidence == pytest.approx(0.72)
    assert out.weekday_profile == WeekdayProfile.TUE_DIGEST
    assert out.weekly_profile_alignment is True
    assert out.recommended_entry_models == ["UNICORN", "OTE"]
    assert "London" in out.unified_invalidation


@pytest.mark.asyncio
async def test_bullish_extracts_json_from_code_fence() -> None:
    fenced = "Here is my analysis:\n```json\n" + _good_output_json() + "\n```\nDone."
    eng, _ = _engine(text=fenced)
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.BULLISH
    assert out.matched_daily_profile == MatchedDailyProfile.LONDON_REV_NY_CONT


@pytest.mark.asyncio
async def test_bullish_extracts_json_from_leading_prose() -> None:
    raw = "I think the bias is bullish. " + _good_output_json() + " Done."
    eng, _ = _engine(text=raw)
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.BULLISH


@pytest.mark.asyncio
async def test_bullish_ny_manipulation_profile_with_ote_only() -> None:
    eng, _ = _engine(
        text=_good_output_json(
            matched_profile="NY_MANIPULATION_PROFILE",
            profile_confidence=0.62,
            recommended_models=["OTE"],
        )
    )
    out = await eng.run(_make_input())
    assert out.matched_daily_profile == MatchedDailyProfile.NY_MANIPULATION_PROFILE
    assert out.recommended_entry_models == ["OTE"]


# ---------------------------------------------------------------------------
# Bearish path (3)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bearish_lr_nyc_with_unicorn_only() -> None:
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="BEARISH",
            confidence=0.7,
            matched_profile="LONDON_REV_NY_CONT",
            profile_confidence=0.7,
            recommended_models=["UNICORN"],
        )
    )
    out = await eng.run(
        _make_input(daily_bias=_daily_bias_bear(), weekly_bias=_weekly_bias_bear())
    )
    assert out.bias_direction == BiasDirection.BEARISH
    assert out.matched_daily_profile == MatchedDailyProfile.LONDON_REV_NY_CONT
    assert out.recommended_entry_models == ["UNICORN"]


@pytest.mark.asyncio
async def test_bearish_ny_reversal_profile() -> None:
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="BEARISH",
            confidence=0.65,
            matched_profile="NY_REVERSAL_PROFILE",
            profile_confidence=0.6,
        )
    )
    out = await eng.run(
        _make_input(daily_bias=_daily_bias_bear(), weekly_bias=_weekly_bias_bear())
    )
    assert out.bias_direction == BiasDirection.BEARISH
    assert out.matched_daily_profile == MatchedDailyProfile.NY_REVERSAL_PROFILE


@pytest.mark.asyncio
async def test_bearish_weekday_label_corrected_when_lying() -> None:
    """LLM emits Mon_reset on a Tue input — post-process rewrites + warns."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="BEARISH",
            confidence=0.6,
            matched_profile="LONDON_REV_NY_CONT",
            weekday_profile="Mon_reset",
        )
    )
    out = await eng.run(
        _make_input(
            daily_bias=_daily_bias_bear(),
            weekly_bias=_weekly_bias_bear(),
            day_of_week=WeekdayEnum.TUE,
        )
    )
    assert out.weekday_profile == WeekdayProfile.TUE_DIGEST
    assert any("weekday_profile_corrected" in w for w in out.warnings)


# ---------------------------------------------------------------------------
# Neutral path (4)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_neutral_no_match_preserved_when_llm_consistent() -> None:
    """NO_MATCH + NEUTRAL is the LLM-honest path — passes through unchanged."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="NEUTRAL",
            confidence=0.3,
            matched_profile="NO_MATCH",
            profile_confidence=0.3,
            recommended_models=[],
            weekly_profile_alignment=None,
        )
    )
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert out.matched_daily_profile == MatchedDailyProfile.NO_MATCH
    assert out.recommended_entry_models == []
    assert out.weekly_profile_alignment is None
    assert not any("bias_forced_neutral_no_match" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_neutral_weekday_misaligned_caps_confidence() -> None:
    """weekly_profile_alignment=False → confidence cap 0.6."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="BULLISH",
            confidence=0.85,  # well above the cap
            matched_profile="LONDON_REV_NY_CONT",
            weekly_profile_alignment=False,
        )
    )
    out = await eng.run(_make_input())
    assert out.confidence == pytest.approx(WEEKLY_PROFILE_MISALIGNMENT_CONF_CAP)
    assert out.weekly_profile_alignment is False


@pytest.mark.asyncio
async def test_neutral_htf_disagreement_caps_confidence() -> None:
    """daily BULLISH + weekly BEARISH → htf_disagreement warning + cap 0.65."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="BULLISH",
            confidence=0.85,
            matched_profile="LONDON_REV_NY_CONT",
        )
    )
    out = await eng.run(
        _make_input(daily_bias=_daily_bias_bull(), weekly_bias=_weekly_bias_bear())
    )
    assert out.confidence == pytest.approx(HTF_DISAGREEMENT_CONF_CAP)
    assert "htf_disagreement" in out.warnings


@pytest.mark.asyncio
async def test_neutral_cold_start_no_daily_no_weekly() -> None:
    """daily_bias=None and weekly_bias=None → both caps applied (min)."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="NEUTRAL",
            confidence=0.7,
            matched_profile="NO_MATCH",
            recommended_models=[],
            weekly_profile_alignment=None,
        )
    )
    out = await eng.run(_make_input(daily_bias=None, weekly_bias=None))
    assert "daily_bias_unavailable_v0" in out.warnings
    assert "weekly_bias_unavailable" in out.warnings
    # The lower of the two caps wins (daily cap 0.4 < weekly cap 0.55)
    assert out.confidence == pytest.approx(DAILY_BIAS_MISSING_CONF_CAP)


# ---------------------------------------------------------------------------
# Fail-safe (5)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fail_safe_llm_chain_exhausted() -> None:
    eng, _ = _engine(raise_exc=LLMClientError("all providers dead"))
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert out.confidence == 0.0
    assert out.matched_daily_profile == MatchedDailyProfile.NO_MATCH
    assert out.recommended_entry_models == []
    assert any("llm_chain_exhausted" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_fail_safe_malformed_json_returns_neutral() -> None:
    eng, _ = _engine(text="this is not json at all")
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
    """LLM hallucinates a profile not in the contract → fail-safe."""
    eng, _ = _engine(text=_good_output_json(matched_profile="LONDON_FANTASY_PROFILE"))
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert any("parse_error" in w for w in out.warnings)


# ---------------------------------------------------------------------------
# Pre-flight (3)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pre_flight_insufficient_m15_history_short_circuits_no_llm() -> None:
    """< 24 m15 candles → engine refuses to call LLM (cost guard)."""
    eng, fake = _engine(text=_good_output_json())
    out = await eng.run(_make_input(candle_count=20))
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert "insufficient_intraday_history" in out.warnings
    assert fake.calls == []  # no LLM call happened
    assert out.matched_daily_profile == MatchedDailyProfile.NO_MATCH


@pytest.mark.asyncio
async def test_pre_flight_london_session_mismatch_short_circuits_no_llm() -> None:
    """Caller mis-routes a non-London session summary → fail-safe."""
    eng, fake = _engine(text=_good_output_json())
    out = await eng.run(_make_input(london_summary=_london_summary(SessionEnum.NY_AM)))
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert "london_session_mismatched" in out.warnings
    assert fake.calls == []


@pytest.mark.asyncio
async def test_pre_flight_exact_24_candles_passes_to_llm() -> None:
    """Boundary: exactly MIN_M15_CANDLES candles is ENOUGH (>=, not >)."""
    eng, fake = _engine(text=_good_output_json())
    out = await eng.run(_make_input(candle_count=MIN_M15_CANDLES))
    assert out.bias_direction == BiasDirection.BULLISH
    assert len(fake.calls) == 1


# ---------------------------------------------------------------------------
# Post-process (7)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_process_no_match_forces_neutral() -> None:
    """matched_daily_profile=NO_MATCH but bias=BULLISH → bias rewritten to NEUTRAL."""
    eng, _ = _engine(
        text=_good_output_json(
            bias_direction="BULLISH",
            confidence=0.5,
            matched_profile="NO_MATCH",
            profile_confidence=0.3,
        )
    )
    out = await eng.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert out.matched_daily_profile == MatchedDailyProfile.NO_MATCH
    assert any("bias_forced_neutral_no_match" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_post_process_entry_models_whitelist_filter() -> None:
    """Unknown entry models dropped + warned; whitelist preserved in order."""
    eng, _ = _engine(
        text=_good_output_json(
            recommended_models=["UNICORN", "FANTASY_MODEL", "OTE", "ANOTHER_FAKE"]
        )
    )
    out = await eng.run(_make_input())
    assert out.recommended_entry_models == ["UNICORN", "OTE"]
    drop_warnings = [w for w in out.warnings if "entry_model_dropped_unknown" in w]
    assert len(drop_warnings) == 2


@pytest.mark.asyncio
async def test_post_process_weekday_corrected_warning() -> None:
    """Already covered in bearish — but confirm warning text format."""
    eng, _ = _engine(
        text=_good_output_json(weekday_profile="Wed_manipulation")
    )
    out = await eng.run(_make_input(day_of_week=WeekdayEnum.TUE))
    assert out.weekday_profile == WeekdayProfile.TUE_DIGEST
    assert any(
        "Wed_manipulation -> Tue_digest" in w for w in out.warnings
    )


@pytest.mark.asyncio
async def test_post_process_daily_bias_missing_caps_confidence() -> None:
    """daily_bias=None caps confidence to 0.4."""
    eng, _ = _engine(text=_good_output_json(confidence=0.85))
    out = await eng.run(_make_input(daily_bias=None))
    assert out.confidence == pytest.approx(DAILY_BIAS_MISSING_CONF_CAP)
    assert "daily_bias_unavailable_v0" in out.warnings


@pytest.mark.asyncio
async def test_post_process_weekly_bias_missing_caps_confidence() -> None:
    """weekly_bias=None caps confidence to 0.55."""
    eng, _ = _engine(text=_good_output_json(confidence=0.85))
    out = await eng.run(_make_input(weekly_bias=None))
    assert out.confidence == pytest.approx(WEEKLY_BIAS_MISSING_CONF_CAP)
    assert "weekly_bias_unavailable" in out.warnings


class _DailyBiasOutputWithGeneratedAt(DailyBiasOutput):
    """Forward-state subclass — B4 EXEC will add ``generated_at`` to
    ``DailyBiasOutput`` per spec §3.3. Pydantic v2 allows a subclass to
    add a required field while preserving ``extra='forbid'``; the
    intraday engine reads via ``getattr(... , 'generated_at', None)``
    so this subclass exercises the staleness branch ahead of B4 landing
    (so B4 cannot silently break the spec §6.7 + prompt-cap rule).
    """

    generated_at: datetime


@pytest.mark.asyncio
async def test_post_process_daily_bias_stale_caps_confidence() -> None:
    """When ``daily_bias.generated_at`` is on a prior calendar date, the
    engine caps confidence to 0.4 + appends ``daily_bias_stale``.
    """
    base = _daily_bias_bull()
    stale = _DailyBiasOutputWithGeneratedAt(
        bias_direction=base.bias_direction,
        confidence=base.confidence,
        narrative_reason=base.narrative_reason,
        draw_on_liquidity_target=base.draw_on_liquidity_target,
        pdh_level=base.pdh_level,
        pdl_level=base.pdl_level,
        expected_day_type=base.expected_day_type,
        warnings=list(base.warnings),
        generated_at=datetime(2026, 5, 5, 22, 0, tzinfo=UTC),  # prior day
    )
    eng, _ = _engine(text=_good_output_json(confidence=0.85))
    out = await eng.run(_make_input(daily_bias=stale))
    assert out.confidence == pytest.approx(DAILY_BIAS_STALE_CONF_CAP)
    assert "daily_bias_stale" in out.warnings


@pytest.mark.asyncio
async def test_post_process_htf_disagreement_with_neutral_daily_no_warning() -> None:
    """daily=NEUTRAL doesn't trigger htf_disagreement (only directional disagreements do)."""
    daily_neutral = DailyBiasOutput(
        bias_direction=BiasDirection.NEUTRAL,
        confidence=0.3,
        narrative_reason="TRIGGER: ranging. QUALITY: low conf.",
        warnings=[],
    )
    eng, _ = _engine(text=_good_output_json(confidence=0.85))
    out = await eng.run(_make_input(daily_bias=daily_neutral, weekly_bias=_weekly_bias_bear()))
    assert "htf_disagreement" not in out.warnings


# ---------------------------------------------------------------------------
# Cache / wiring (3)
# ---------------------------------------------------------------------------


def test_cache_key_calendar_date_format() -> None:
    eng, _ = _engine()
    inp = _make_input(current_ts=datetime(2026, 5, 6, 11, 0, tzinfo=UTC))
    assert eng.cache_key(inp) == "cache:other:bias:intraday:2026-05-06"
    # Sanity: same day different time → same key
    inp2 = _make_input(current_ts=datetime(2026, 5, 6, 19, 30, tzinfo=UTC))
    assert eng.cache_key(inp2) == eng.cache_key(inp)


@pytest.mark.asyncio
async def test_run_calls_llm_with_intraday_tier_and_cache_on() -> None:
    eng, fake = _engine(text=_good_output_json())
    await eng.run(_make_input())
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["model_tier"] == INTRADAY_BIAS_MODEL_TIER == "intraday_bias"
    assert call["prompt_cache"] is True


@pytest.mark.asyncio
async def test_system_block_contains_methodology_anchors_and_user_block_payload() -> None:
    eng, fake = _engine(text=_good_output_json())
    await eng.run(_make_input())
    sys_block = fake.calls[0]["system"]
    user_block = fake.calls[0]["user"]
    # System prompt anchors
    assert "Intraday Profile Bias" in sys_block
    assert "IntradayBiasOutput" in sys_block
    assert "TRIGGER" in sys_block and "QUALITY" in sys_block
    assert "LONDON_REV_NY_CONT" in sys_block
    assert "NY_REVERSAL_PROFILE" in sys_block
    assert "NY_MANIPULATION_PROFILE" in sys_block
    assert "UNICORN" in sys_block and "OTE" in sys_block
    # User block carries serialized payload
    assert "Today's Intraday Profile Bias inputs" in user_block
    assert "NQ" in user_block
    assert '"day_of_week": "Tue"' in user_block


# ---------------------------------------------------------------------------
# Prompt / template (3)
# ---------------------------------------------------------------------------


def test_prompt_template_file_exists_and_has_required_sections() -> None:
    """Prompt must exist and cite the 5 SOP steps + 4 profile labels + caps."""
    from pathlib import Path

    here = Path(__file__).resolve()
    repo_root = here.parents[3]
    prompt_path = (
        repo_root / "src" / "ict_trader" / "bias_engine" / "prompts" / INTRADAY_BIAS_DEFAULT_PROMPT
    )
    assert prompt_path.exists(), f"Prompt template missing at {prompt_path}"
    text = prompt_path.read_text(encoding="utf-8")
    # 5 SOP step headers (numbered)
    for marker in (
        "1. Analyse what London did",
        "2. Match Daily Profile",
        "3. Match Weekday Profile",
        "4. Weekly Profile alignment",
        "5. Unified Intraday Expectation",
    ):
        assert marker in text, f"Prompt missing SOP section: {marker!r}"
    # 4 profile enum names
    for profile in (
        "LONDON_REV_NY_CONT",
        "NY_REVERSAL_PROFILE",
        "NY_MANIPULATION_PROFILE",
        "NO_MATCH",
    ):
        assert profile in text
    # All weekday enums + bias directions
    for weekday in ("Mon_reset", "Tue_digest", "Wed_manipulation", "Thu_distribute", "Fri_tgif"):
        assert weekday in text
    assert "BULLISH" in text and "BEARISH" in text and "NEUTRAL" in text
    # Confidence cap + warnings tags surfaced
    assert "daily_bias_unavailable_v0" in text
    assert "weekly_bias_unavailable" in text
    assert "htf_disagreement" in text
    assert "UNICORN" in text and "OTE" in text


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
async def test_user_block_serialises_critical_input_fields() -> None:
    eng, fake = _engine(text=_good_output_json())
    await eng.run(_make_input())
    user = fake.calls[0]["user"]
    # Decimal serialised as string per Pydantic v2 default
    assert '"pdh": "18120.00"' in user
    assert '"pdl": "17980.00"' in user
    assert '"daily_open": "18105.00"' in user
    assert '"session": "London"' in user
    assert '"swept_liquidity"' in user


# ---------------------------------------------------------------------------
# Output / validation (4)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_output_engine_name_and_version_stamped() -> None:
    eng, _ = _engine(text=_good_output_json())
    out = await eng.run(_make_input())
    assert out.engine_name == INTRADAY_BIAS_ENGINE_NAME == "intraday"
    assert out.engine_version == INTRADAY_BIAS_ENGINE_VERSION == "v0.1"


@pytest.mark.asyncio
async def test_output_generated_at_echoes_input_current_ts() -> None:
    """Wiring fills generated_at from input.current_ts (per spec §2.3)."""
    ts = datetime(2026, 5, 6, 11, 0, tzinfo=UTC)
    eng, _ = _engine(text=_good_output_json())
    out = await eng.run(_make_input(current_ts=ts))
    assert out.generated_at == ts


def test_output_rejects_invalid_confidence_via_pydantic() -> None:
    """confidence must be ``[0, 1]`` (Pydantic invariant)."""
    with pytest.raises(ValidationError):
        IntradayBiasOutput(
            generated_at=datetime(2026, 5, 6, 11, 0, tzinfo=UTC),
            bias_direction=BiasDirection.BULLISH,
            confidence=1.5,
            narrative_reason="x",
            matched_daily_profile=MatchedDailyProfile.LONDON_REV_NY_CONT,
            profile_confidence=0.5,
            weekday_profile=WeekdayProfile.TUE_DIGEST,
            expected_ny_am_behavior="x",
            expected_ny_pm_behavior="x",
            unified_invalidation="x",
        )


def test_output_rejects_empty_unified_invalidation_via_pydantic() -> None:
    """unified_invalidation must be non-empty (Pydantic min_length=1)."""
    with pytest.raises(ValidationError):
        IntradayBiasOutput(
            generated_at=datetime(2026, 5, 6, 11, 0, tzinfo=UTC),
            bias_direction=BiasDirection.NEUTRAL,
            confidence=0.0,
            narrative_reason="x",
            matched_daily_profile=MatchedDailyProfile.NO_MATCH,
            profile_confidence=0.0,
            weekday_profile=WeekdayProfile.TUE_DIGEST,
            expected_ny_am_behavior="x",
            expected_ny_pm_behavior="x",
            unified_invalidation="",
        )


@pytest.mark.asyncio
async def test_post_process_dedupes_repeated_entry_models() -> None:
    """LLM emits ['UNICORN', 'UNICORN', 'OTE'] → de-duped to ['UNICORN', 'OTE']."""
    eng, _ = _engine(
        text=_good_output_json(recommended_models=["UNICORN", "UNICORN", "OTE"])
    )
    out = await eng.run(_make_input())
    assert out.recommended_entry_models == ["UNICORN", "OTE"]
