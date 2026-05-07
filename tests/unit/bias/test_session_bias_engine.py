"""SessionBiasEngine unit tests — M2 INN-161 v0.1.

NEVER hits a real API. The ``LLMClient`` dependency is replaced with a
fake ``_FakeLLM`` whose ``complete()`` returns scripted responses, so
the engine's prompt assembly + response parsing + post-process rules +
fail-safe fallbacks are exercised in isolation.

Coverage matrix (per INN-161 DoD ≥ 25 cases):

    London path:         3 cases (bullish, bearish, neutral)
    NY_AM path:          3 cases (bullish, bearish, neutral with DOL fallback)
    NY_PM path:          3 cases (bullish, bearish, neutral)
    Asia path:           2 cases (bullish, neutral)
    Robust JSON parse:   2 cases (fence-wrapped, prose-wrapped)
    Fail-safe:           5 cases (LLM exhaustion, malformed JSON, schema violation,
                                  insufficient m15 history, prior_session_missing)
    Post-process:        4 cases (daily_bias_unavailable cap, session label corrected,
                                  session_dol prev_mid fallback warning surfaces,
                                  daily_bias_unavailable warning preserved when
                                  confidence already low)
    Cache / wiring:      4 cases (cache_key date+session format, cache_key per-session
                                  uniqueness, model_tier wired, prompt_cache=True)
    Prompt / template:   3 cases (file exists with required sections, template cached
                                  on engine, user block contains serialized JSON)
    Output / validation: 4 cases (engine_name/version stamped, generated_at echoes
                                  current_ts, invalid confidence rejected, empty
                                  narrative rejected)

Total: 33 cases (DoD: ≥ 25).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, cast

import pytest

from ict_trader.adapters.llm import LLMClient, LLMClientError, LLMResponse
from ict_trader.bias_engine import (
    DAILY_BIAS_MISSING_CONFIDENCE_CAP,
    MIN_M15_CANDLES,
    SESSION_BIAS_DEFAULT_PROMPT,
    SESSION_BIAS_ENGINE_NAME,
    SESSION_BIAS_ENGINE_VERSION,
    SESSION_BIAS_MODEL_TIER,
    BiasDirection,
    DailyBiasOutput,
    NewsEvent,
    PriorSessionCharacter,
    SessionBiasEngine,
    SessionBiasInput,
    SessionBiasOutput,
    SessionEnum,
    SessionSummary,
    SwingSide,
    WickGradientSnapshot,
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
# Fixture helpers
# ---------------------------------------------------------------------------


_BASE_TS = datetime(2026, 5, 6, 12, 0, tzinfo=UTC)
_PRIOR_OPEN_TS = datetime(2026, 5, 6, 7, 0, tzinfo=UTC)
_PRIOR_CLOSE_TS = datetime(2026, 5, 6, 12, 0, tzinfo=UTC)


def _m15_candles(count: int = 96) -> list[Candle]:
    """Build ``count`` synthetic m15 candles ending at ``_BASE_TS``.

    Index 0 is the oldest bar (24h before _BASE_TS); index ``count-1``
    is the most recent. Used as filler to satisfy the ``MIN_M15_CANDLES``
    sanity check; price geometry is intentionally synthetic — the LLM
    is mocked, so candle shape doesn't influence the assertion.
    """
    candles: list[Candle] = []
    start = _BASE_TS - timedelta(minutes=15 * count)
    base_close = Decimal("18100.00")
    for i in range(count):
        ts = start + timedelta(minutes=15 * i)
        price = base_close + Decimal(i) * Decimal("0.25")
        candles.append(
            Candle(
                symbol="NQ",
                timeframe=Timeframe.M15,
                ts_utc=ts,
                open=price,
                high=price + Decimal("3.00"),
                low=price - Decimal("3.00"),
                close=price + Decimal("1.00"),
                volume=Decimal("1000"),
                source="tv_mcp",
                is_closed=True,
            )
        )
    return candles


def _prior_session_summary(
    session: SessionEnum = SessionEnum.LONDON,
) -> SessionSummary:
    return SessionSummary(
        session=session,
        high=Decimal("18180.00"),
        low=Decimal("18080.00"),
        open=Decimal("18100.00"),
        close=Decimal("18175.00"),
        closed_at=_PRIOR_CLOSE_TS,
        swept_liquidity=["EQH"],
        notable_structure=["MSS_bullish", "DISPLACEMENT_bullish"],
    )


def _daily_bias_bullish() -> DailyBiasOutput:
    return DailyBiasOutput(
        bias_direction=BiasDirection.BULLISH,
        confidence=0.72,
        narrative_reason=(
            "TRIGGER: PDL swept Mon NY AM, draw shifts to PDH 18120 → BSL "
            "18250 stack. QUALITY: weekly bullish + DXY no flag → cap 0.75."
        ),
        draw_on_liquidity_target=Decimal("18250.00"),
        pdh_level=Decimal("18120.00"),
        pdl_level=Decimal("17980.00"),
        expected_day_type=DailyProfile.T1_TREND_BULLISH_OLHC,
        warnings=[],
    )


_UNSET: Any = object()


def _make_input(
    *,
    session_to_analyze: SessionEnum = SessionEnum.NY_AM,
    daily_bias: DailyBiasOutput | None | Any = _UNSET,
    previous_session_summary: SessionSummary | None = None,
    m15_count: int = 96,
    prior_char: PriorSessionCharacter | None = PriorSessionCharacter.MANIPULATION,
    swing_quality_dict: dict[str, str] | None = None,
    news_events: list[NewsEvent] | None = None,
) -> SessionBiasInput:
    return SessionBiasInput(
        current_ts=_BASE_TS,
        instrument="NQ",
        session_to_analyze=session_to_analyze,
        m15_candles_24h=_m15_candles(m15_count),
        previous_session_summary=(
            previous_session_summary
            if previous_session_summary is not None
            else _prior_session_summary()
        ),
        liquidity_landscape={
            "BSL": [Decimal("18250.00"), Decimal("18450.00")],
            "SSL": [Decimal("18000.00"), Decimal("17820.00")],
            "EQH": [],
            "EQL": [Decimal("17820.00")],
        },
        swing_quality=(
            swing_quality_dict
            if swing_quality_dict is not None
            else {"smooth_side": "high", "jagged_side": "low"}
        ),
        prior_session_character=prior_char,
        daily_bias=(daily_bias if daily_bias is not _UNSET else _daily_bias_bullish()),
        current_wick_gradient=WickGradientSnapshot(
            side="upper", gradient_pct=0.18, formed_ts=_BASE_TS
        ),
        news_events_next_3h=news_events,
    )


def _payload_dict(
    *,
    bias_direction: str = "BULLISH",
    confidence: float = 0.71,
    session: str = "NY_AM",
    session_dol: str = "18250.00",
    prior_session_character: str = "manipulation",
    smooth_side: str = "high",
    jagged_side: str = "low",
    narrative: str = (
        "TRIGGER: London close 18175 swept EQH; smooth side high; prior "
        "session manipulation arc complete. QUALITY: daily bullish 0.72 "
        "alignment; upper wick 0.18 small. NY AM expansion expected to BSL 18250."
    ),
    expansion: str = (
        "NY AM 09:30-10:00 ET 上行扫 BSL 18250; 09:00-09:30 retracement "
        "形成 OTE 入场; 如 BSL 已达 then reversal 进入 retrace 入场窗口."
    ),
    macro: list[str] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "bias_direction": bias_direction,
        "confidence": confidence,
        "narrative_reason": narrative,
        "warnings": warnings if warnings is not None else [],
        "session": session,
        "session_dol": session_dol,
        "prior_session_character": prior_session_character,
        "swing_quality_smooth_side": smooth_side,
        "swing_quality_jagged_side": jagged_side,
        "expansion_expectation": expansion,
        "expected_macro_windows": (
            macro if macro is not None else ["NY_AM_OPEN_KILLZONE", "NY_LUNCH_MACRO_12_00_ET"]
        ),
    }


# ---------------------------------------------------------------------------
# Per-session happy-path tests (London / NY_AM / NY_PM / Asia x directions)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_london_bullish_happy_path() -> None:
    payload = _payload_dict(
        session="London",
        bias_direction="BULLISH",
        session_dol="18250.00",
        confidence=0.66,
        macro=["LONDON_OPEN_KILLZONE"],
    )
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input(session_to_analyze=SessionEnum.LONDON))
    assert isinstance(out, SessionBiasOutput)
    assert out.bias_direction == BiasDirection.BULLISH
    assert out.session == SessionEnum.LONDON
    assert out.confidence == pytest.approx(0.66)
    assert out.session_dol == Decimal("18250.00")
    assert out.swing_quality_smooth_side == SwingSide.HIGH
    assert "LONDON_OPEN_KILLZONE" in out.expected_macro_windows
    assert out.warnings == []


@pytest.mark.asyncio
async def test_london_bearish_happy_path() -> None:
    payload = _payload_dict(
        session="London",
        bias_direction="BEARISH",
        confidence=0.62,
        session_dol="17820.00",
        smooth_side="low",
        jagged_side="high",
        prior_session_character="distribution",
        narrative=(
            "TRIGGER: Asia distributed range 18080-18175; smooth side low "
            "→ SSL 17820 candidate DOL. QUALITY: daily bearish 0.65, no news."
        ),
        expansion="London 04:00-05:00 ET expansion 朝 SSL 17820;OTE 入场窗口。",
    )
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(
        _make_input(
            session_to_analyze=SessionEnum.LONDON,
            swing_quality_dict={"smooth_side": "low", "jagged_side": "high"},
            prior_char=PriorSessionCharacter.DISTRIBUTION,
        )
    )
    assert out.bias_direction == BiasDirection.BEARISH
    assert out.session == SessionEnum.LONDON
    assert out.session_dol == Decimal("17820.00")
    assert out.prior_session_character == PriorSessionCharacter.DISTRIBUTION


@pytest.mark.asyncio
async def test_london_neutral_with_session_dol_forced_to_prev_mid() -> None:
    """NEUTRAL bias → session_dol forced to previous-session midpoint."""
    payload = _payload_dict(
        session="London",
        bias_direction="NEUTRAL",
        confidence=0.25,
        session_dol="99999.99",  # LLM gave nonsense; engine must overwrite
        prior_session_character="unclear",
        smooth_side="unknown",
        jagged_side="unknown",
        narrative=(
            "TRIGGER: Asia inside-day no smooth side. QUALITY: daily NEUTRAL — "
            "stillness."
        ),
        expansion="London 等待 NY 区间扩展;不预期方向交易。",
        macro=[],
    )
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(
        _make_input(
            session_to_analyze=SessionEnum.LONDON,
            swing_quality_dict={"smooth_side": "unknown", "jagged_side": "unknown"},
            prior_char=PriorSessionCharacter.UNCLEAR,
        )
    )
    expected_mid = (Decimal("18180.00") + Decimal("18080.00")) / Decimal(2)
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert out.session_dol == expected_mid
    assert "session_dol_forced_to_prev_mid" in out.warnings


@pytest.mark.asyncio
async def test_ny_am_bullish_happy_path() -> None:
    payload = _payload_dict(session="NY_AM", bias_direction="BULLISH", confidence=0.71)
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input(session_to_analyze=SessionEnum.NY_AM))
    assert out.bias_direction == BiasDirection.BULLISH
    assert out.session == SessionEnum.NY_AM
    assert out.confidence == pytest.approx(0.71)


@pytest.mark.asyncio
async def test_ny_am_bearish_happy_path() -> None:
    payload = _payload_dict(
        session="NY_AM",
        bias_direction="BEARISH",
        confidence=0.58,
        session_dol="17980.00",
        smooth_side="low",
        jagged_side="high",
        prior_session_character="manipulation",
    )
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(
        _make_input(
            session_to_analyze=SessionEnum.NY_AM,
            swing_quality_dict={"smooth_side": "low", "jagged_side": "high"},
        )
    )
    assert out.bias_direction == BiasDirection.BEARISH
    assert out.swing_quality_smooth_side == SwingSide.LOW


@pytest.mark.asyncio
async def test_ny_am_neutral_warning_emitted() -> None:
    payload = _payload_dict(
        session="NY_AM",
        bias_direction="NEUTRAL",
        confidence=0.20,
        session_dol="18250.00",  # llm picks BSL; engine forces to prior mid
        prior_session_character="unclear",
        smooth_side="unknown",
        jagged_side="unknown",
        warnings=["holiday_session"],
    )
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input(session_to_analyze=SessionEnum.NY_AM))
    expected_mid = (Decimal("18180.00") + Decimal("18080.00")) / Decimal(2)
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert out.session_dol == expected_mid
    # llm-provided warning preserved
    assert "holiday_session" in out.warnings
    # engine-added warning surfaces
    assert "session_dol_forced_to_prev_mid" in out.warnings


@pytest.mark.asyncio
async def test_ny_pm_bullish_happy_path() -> None:
    payload = _payload_dict(
        session="NY_PM",
        bias_direction="BULLISH",
        confidence=0.55,
        session_dol="18450.00",
        macro=["NY_PM_KILLZONE"],
    )
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input(session_to_analyze=SessionEnum.NY_PM))
    assert out.bias_direction == BiasDirection.BULLISH
    assert out.session == SessionEnum.NY_PM
    assert "NY_PM_KILLZONE" in out.expected_macro_windows


@pytest.mark.asyncio
async def test_ny_pm_bearish_happy_path() -> None:
    payload = _payload_dict(
        session="NY_PM",
        bias_direction="BEARISH",
        confidence=0.6,
        session_dol="17820.00",
        smooth_side="low",
        jagged_side="high",
    )
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(
        _make_input(
            session_to_analyze=SessionEnum.NY_PM,
            swing_quality_dict={"smooth_side": "low", "jagged_side": "high"},
        )
    )
    assert out.bias_direction == BiasDirection.BEARISH


@pytest.mark.asyncio
async def test_ny_pm_neutral_happy_path() -> None:
    payload = _payload_dict(
        session="NY_PM",
        bias_direction="NEUTRAL",
        confidence=0.3,
        session_dol="18130.00",
        prior_session_character="distribution",
        smooth_side="unknown",
        jagged_side="unknown",
    )
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input(session_to_analyze=SessionEnum.NY_PM))
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert out.session == SessionEnum.NY_PM


@pytest.mark.asyncio
async def test_asia_bullish_happy_path() -> None:
    payload = _payload_dict(
        session="Asia",
        bias_direction="BULLISH",
        confidence=0.5,
        session_dol="18180.00",
        macro=[],
    )
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(
        _make_input(
            session_to_analyze=SessionEnum.ASIA,
            previous_session_summary=_prior_session_summary(SessionEnum.NY_PM),
        )
    )
    assert out.bias_direction == BiasDirection.BULLISH
    assert out.session == SessionEnum.ASIA


@pytest.mark.asyncio
async def test_asia_neutral_happy_path() -> None:
    payload = _payload_dict(
        session="Asia",
        bias_direction="NEUTRAL",
        confidence=0.2,
        session_dol="18130.00",
        prior_session_character="unclear",
        smooth_side="unknown",
        jagged_side="unknown",
        macro=[],
    )
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(
        _make_input(
            session_to_analyze=SessionEnum.ASIA,
            previous_session_summary=_prior_session_summary(SessionEnum.NY_PM),
        )
    )
    assert out.bias_direction == BiasDirection.NEUTRAL


# ---------------------------------------------------------------------------
# Robust JSON-blob extraction
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_extracts_json_from_code_fence() -> None:
    """LLM occasionally wraps in ```json fences; engine must tolerate it."""
    fenced = "Here is the answer:\n```json\n" + json.dumps(_payload_dict()) + "\n```\n"
    fake = _FakeLLM(text=fenced)
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.bias_direction == BiasDirection.BULLISH


@pytest.mark.asyncio
async def test_run_extracts_json_from_leading_prose() -> None:
    """LLM occasionally prepends a sentence; engine must slice on first ``{``."""
    raw = "I think the bias is bullish today. " + json.dumps(_payload_dict()) + " Done."
    fake = _FakeLLM(text=raw)
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.bias_direction == BiasDirection.BULLISH


# ---------------------------------------------------------------------------
# Fail-safe paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_returns_neutral_on_llm_provider_exhaustion() -> None:
    """LLMClientError → fail-safe NEUTRAL with llm_chain_exhausted in warnings."""
    fake = _FakeLLM(raise_exc=LLMClientError("all providers dead"))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert out.confidence == 0.0
    assert any("llm_chain_exhausted" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_run_returns_neutral_on_malformed_json() -> None:
    """Bad JSON → fail-safe NEUTRAL, parse_error in warnings."""
    fake = _FakeLLM(text="this is not json at all")
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert any("parse_error" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_run_returns_neutral_on_schema_violation() -> None:
    """Valid JSON but wrong fields → fail-safe NEUTRAL."""
    bad = json.dumps({"bias": "UP", "score": 0.9})
    fake = _FakeLLM(text=bad)
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert any("parse_error" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_run_short_circuits_on_insufficient_m15_history() -> None:
    """< 80 m15 candles → engine returns NEUTRAL without invoking the LLM."""
    fake = _FakeLLM(text=json.dumps(_payload_dict()))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input(m15_count=MIN_M15_CANDLES - 1))
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert "insufficient_m15_history" in out.warnings
    assert fake.calls == []  # LLM was never called → cost saved


@pytest.mark.asyncio
async def test_run_short_circuits_on_prior_session_missing() -> None:
    """previous_session_summary None → engine returns NEUTRAL without LLM call."""
    fake = _FakeLLM(text=json.dumps(_payload_dict()))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    inp = SessionBiasInput(
        current_ts=_BASE_TS,
        instrument="NQ",
        session_to_analyze=SessionEnum.LONDON,
        m15_candles_24h=_m15_candles(),
        previous_session_summary=None,
        liquidity_landscape={},
        swing_quality={},
        prior_session_character=None,
        daily_bias=_daily_bias_bullish(),
    )
    out = await engine.run(inp)
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert "prior_session_missing" in out.warnings
    assert fake.calls == []


# ---------------------------------------------------------------------------
# Post-process rules
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_daily_bias_unavailable_caps_confidence() -> None:
    """daily_bias=None → confidence capped at 0.5 + warning."""
    payload = _payload_dict(confidence=0.75)
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input(daily_bias=None))
    # daily_bias_unavailable always added when daily_bias is None
    assert "daily_bias_unavailable" in out.warnings
    # confidence cap applied
    assert out.confidence == pytest.approx(DAILY_BIAS_MISSING_CONFIDENCE_CAP)
    assert any("confidence_capped_daily_bias_unavailable" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_daily_bias_unavailable_warning_when_already_low_confidence() -> None:
    """daily_bias=None + low LLM confidence → warning still added, no cap log."""
    payload = _payload_dict(confidence=0.3)  # already below cap
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input(daily_bias=None))
    assert "daily_bias_unavailable" in out.warnings
    # cap was not applied (no 'capped' tag)
    assert not any("confidence_capped" in w for w in out.warnings)
    assert out.confidence == pytest.approx(0.3)


@pytest.mark.asyncio
async def test_session_label_corrected_when_llm_mismatches() -> None:
    """LLM returns wrong session label → engine forces sync + warning."""
    # Input asks for NY_AM, but LLM hallucinates "London"
    payload = _payload_dict(session="London", bias_direction="BULLISH")
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input(session_to_analyze=SessionEnum.NY_AM))
    assert out.session == SessionEnum.NY_AM
    assert any("session_label_corrected" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_session_dol_unchanged_when_already_at_prev_mid() -> None:
    """NEUTRAL + session_dol already = prev mid → no warning duplicate."""
    prev_mid = (Decimal("18180.00") + Decimal("18080.00")) / Decimal(2)
    payload = _payload_dict(
        bias_direction="NEUTRAL",
        confidence=0.1,
        session_dol=str(prev_mid),
        prior_session_character="unclear",
        smooth_side="unknown",
        jagged_side="unknown",
    )
    fake = _FakeLLM(text=json.dumps(payload))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.session_dol == prev_mid
    # No forced-warning when LLM already aligned
    assert "session_dol_forced_to_prev_mid" not in out.warnings


# ---------------------------------------------------------------------------
# Cache / wiring
# ---------------------------------------------------------------------------


def test_cache_key_format_date_and_session() -> None:
    """cache_key yields ``cache:other:bias:session:YYYY-MM-DD:<session>``."""
    engine = SessionBiasEngine(llm_client=cast(LLMClient, _FakeLLM()))
    key = engine.cache_key(_make_input(session_to_analyze=SessionEnum.NY_AM))
    assert key == "cache:other:bias:session:2026-05-06:NY_AM"


def test_cache_key_per_session_uniqueness() -> None:
    """Different sessions on the same date yield distinct cache keys."""
    engine = SessionBiasEngine(llm_client=cast(LLMClient, _FakeLLM()))
    london = engine.cache_key(_make_input(session_to_analyze=SessionEnum.LONDON))
    ny_am = engine.cache_key(_make_input(session_to_analyze=SessionEnum.NY_AM))
    ny_pm = engine.cache_key(_make_input(session_to_analyze=SessionEnum.NY_PM))
    asia = engine.cache_key(
        _make_input(
            session_to_analyze=SessionEnum.ASIA,
            previous_session_summary=_prior_session_summary(SessionEnum.NY_PM),
        )
    )
    assert len({london, ny_am, ny_pm, asia}) == 4


@pytest.mark.asyncio
async def test_run_calls_llm_with_session_bias_tier_and_cache_on() -> None:
    fake = _FakeLLM(text=json.dumps(_payload_dict()))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    await engine.run(_make_input())
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["model_tier"] == SESSION_BIAS_MODEL_TIER == "session_bias"
    assert call["prompt_cache"] is True


@pytest.mark.asyncio
async def test_run_user_block_contains_serialized_input_json() -> None:
    fake = _FakeLLM(text=json.dumps(_payload_dict()))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    await engine.run(_make_input())
    user_block = fake.calls[0]["user"]
    assert "Session Bias inputs" in user_block
    assert "NQ" in user_block
    assert "NY_AM" in user_block


# ---------------------------------------------------------------------------
# Prompt template
# ---------------------------------------------------------------------------


def test_prompt_template_file_exists_and_has_required_sections() -> None:
    """Prompt template must exist and cite Decision #21 + schema."""
    from pathlib import Path

    here = Path(__file__).resolve()
    repo_root = here.parents[3]
    prompt_path = (
        repo_root
        / "src"
        / "ict_trader"
        / "bias_engine"
        / "prompts"
        / SESSION_BIAS_DEFAULT_PROMPT
    )
    assert prompt_path.exists(), f"Prompt template missing at {prompt_path}"
    text = prompt_path.read_text(encoding="utf-8")
    assert "Decision #21" in text
    assert "TRIGGER" in text
    assert "QUALITY" in text
    assert "SessionBiasOutput" in text
    assert "BULLISH" in text and "BEARISH" in text and "NEUTRAL" in text
    # All 4 session enum literals must be in the prompt
    for label in ("Asia", "London", "NY_AM", "NY_PM"):
        assert label in text


@pytest.mark.asyncio
async def test_engine_caches_template_after_first_load() -> None:
    """Template loaded once per engine instance to avoid disk IO every call."""
    fake = _FakeLLM(text=json.dumps(_payload_dict()))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    await engine.run(_make_input())
    await engine.run(_make_input())
    assert engine._cached_template is not None
    assert len(fake.calls) == 2
    # both system prompts should be identical (cached)
    assert fake.calls[0]["system"] == fake.calls[1]["system"]


# ---------------------------------------------------------------------------
# Output / wiring stamping + Pydantic validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_engine_stamps_name_and_version_on_output() -> None:
    fake = _FakeLLM(text=json.dumps(_payload_dict()))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.engine_name == SESSION_BIAS_ENGINE_NAME == "session"
    assert out.engine_version == SESSION_BIAS_ENGINE_VERSION == "v0.1"


@pytest.mark.asyncio
async def test_generated_at_echoes_input_current_ts() -> None:
    fake = _FakeLLM(text=json.dumps(_payload_dict()))
    engine = SessionBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.generated_at == _BASE_TS


def test_output_rejects_invalid_confidence() -> None:
    """Confidence must be ``[0, 1]``."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        SessionBiasOutput(
            generated_at=_BASE_TS,
            bias_direction=BiasDirection.BULLISH,
            confidence=1.5,
            narrative_reason="x",
            session=SessionEnum.NY_AM,
            session_dol=Decimal("18250.00"),
            prior_session_character=PriorSessionCharacter.MANIPULATION,
            swing_quality_smooth_side=SwingSide.HIGH,
            swing_quality_jagged_side=SwingSide.LOW,
            expansion_expectation="x",
        )


def test_output_rejects_empty_narrative() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        SessionBiasOutput(
            generated_at=_BASE_TS,
            bias_direction=BiasDirection.NEUTRAL,
            confidence=0.0,
            narrative_reason="",
            session=SessionEnum.NY_AM,
            session_dol=Decimal("18130.00"),
            prior_session_character=PriorSessionCharacter.UNCLEAR,
            swing_quality_smooth_side=SwingSide.UNKNOWN,
            swing_quality_jagged_side=SwingSide.UNKNOWN,
            expansion_expectation="x",
        )
