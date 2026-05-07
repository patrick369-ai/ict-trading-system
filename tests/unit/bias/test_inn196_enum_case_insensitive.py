"""INN-196 Bug 1 — DailyBiasOutput enum case-insensitivity (PM smoke crash).

Real DeepSeek 60s smoke landed ``expected_day_type='UNKNOWN'`` (upper-case),
which clashed with ``DailyProfile.UNKNOWN = "unknown"`` and forced the bias
engine into the Decision #21 NEUTRAL fail-safe even though the LLM had
returned a directional read.  These tests cover the case-insensitive enum
fallback added in ``planning.models.DailyProfile._missing_`` /
``BiasDirection._missing_`` and verify the existing ValidationError → NEUTRAL
fallback still kicks in for genuinely malformed input.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast

import pytest

from ict_trader.adapters.llm import LLMClient, LLMResponse
from ict_trader.bias_engine.daily import (
    BiasDirection,
    DailyBiasEngine,
    DailyBiasInput,
    DailyBiasOutput,
)
from ict_trader.planning.models import DailyProfile, WeeklyProfile


class _FakeLLM:
    def __init__(self, *, text: str) -> None:
        self.text = text
        self.calls: list[dict[str, Any]] = []

    async def complete(
        self,
        *,
        system: str,
        user: str,
        model_tier: str,
        prompt_cache: bool = True,
        correlation_id: object | None = None,
    ) -> LLMResponse:
        self.calls.append(
            {
                "system": system,
                "user": user,
                "model_tier": model_tier,
                "prompt_cache": prompt_cache,
                "correlation_id": correlation_id,
            }
        )
        return LLMResponse(text=self.text, model="deepseek-v4-pro", provider="deepseek")


def _input() -> DailyBiasInput:
    return DailyBiasInput(
        current_ts=datetime(2026, 5, 8, 10, 0, tzinfo=UTC),
        instrument="NQ",
        pdh=Decimal("19250.00"),
        pdl=Decimal("19120.00"),
    )


def test_daily_profile_missing_accepts_upper_case_unknown() -> None:
    assert DailyProfile("UNKNOWN") is DailyProfile.UNKNOWN
    assert DailyProfile("unknown") is DailyProfile.UNKNOWN
    assert DailyProfile("Unknown") is DailyProfile.UNKNOWN
    # Already-upper variants still work.
    assert DailyProfile("T1_TREND_BULLISH_OLHC") is DailyProfile.T1_TREND_BULLISH_OLHC
    # Non-string / unknown labels still raise (Pydantic surfaces ValidationError).
    with pytest.raises(ValueError):
        DailyProfile("not-a-profile")


def test_weekly_profile_missing_accepts_upper_case_unknown() -> None:
    assert WeeklyProfile("UNKNOWN") is WeeklyProfile.UNKNOWN
    assert WeeklyProfile("unknown") is WeeklyProfile.UNKNOWN
    with pytest.raises(ValueError):
        WeeklyProfile("not-a-profile")


def test_bias_direction_missing_accepts_lower_case() -> None:
    assert BiasDirection("BULLISH") is BiasDirection.BULLISH
    assert BiasDirection("bullish") is BiasDirection.BULLISH
    assert BiasDirection("Bearish") is BiasDirection.BEARISH
    with pytest.raises(ValueError):
        BiasDirection("UP")


@pytest.mark.asyncio
async def test_daily_bias_parses_upper_case_unknown_day_type() -> None:
    """The exact PM-observed payload (UNKNOWN day type) parses to DailyProfile.UNKNOWN
    instead of forcing the NEUTRAL fail-safe."""
    payload = json.dumps(
        {
            "bias_direction": "BULLISH",
            "confidence": 0.6,
            "narrative_reason": (
                "TRIGGER: NY-AM swept PDL into D1 FVG. QUALITY: weekly bullish, "
                "no high-impact news today. Capped at 0.6 due to no DXY confirmation."
            ),
            "draw_on_liquidity_target": "19250.00",
            "pdh_level": "19245.50",
            "pdl_level": "19115.25",
            "expected_day_type": "UNKNOWN",  # <-- the bug payload
            "warnings": [],
        }
    )
    fake = _FakeLLM(text=payload)
    engine = DailyBiasEngine(llm_client=cast(LLMClient, fake))

    out = await engine.run(_input())

    assert out.bias_direction is BiasDirection.BULLISH
    assert out.expected_day_type is DailyProfile.UNKNOWN
    assert out.warnings == []
    assert out.confidence == pytest.approx(0.6)


@pytest.mark.asyncio
async def test_daily_bias_parses_lower_case_bias_direction() -> None:
    """LLM occasionally lower-cases ``bias_direction`` despite system prompt."""
    payload = json.dumps(
        {
            "bias_direction": "bearish",
            "confidence": 0.55,
            "narrative_reason": (
                "TRIGGER: PDH swept yesterday, draw shifts to discount. "
                "QUALITY: weekly profile aligns. No high-impact news today."
            ),
            "expected_day_type": "T2_TREND_BEARISH_OHLC",
            "warnings": [],
        }
    )
    fake = _FakeLLM(text=payload)
    engine = DailyBiasEngine(llm_client=cast(LLMClient, fake))

    out = await engine.run(_input())

    assert out.bias_direction is BiasDirection.BEARISH
    assert out.expected_day_type is DailyProfile.T2_TREND_BEARISH_OHLC


def test_daily_bias_output_constructible_with_upper_case_unknown() -> None:
    """Pydantic ``model_validate`` round-trips ``UNKNOWN`` directly."""
    out = DailyBiasOutput.model_validate(
        {
            "bias_direction": "NEUTRAL",
            "confidence": 0.0,
            "narrative_reason": "stillness is king",
            "expected_day_type": "UNKNOWN",
        }
    )
    assert out.expected_day_type is DailyProfile.UNKNOWN


@pytest.mark.asyncio
async def test_daily_bias_failsafe_neutral_on_truly_invalid_enum() -> None:
    """Decision #21 fallback still kicks in for completely unknown labels."""
    payload = json.dumps(
        {
            "bias_direction": "UPWARD_TREND",  # genuinely invalid
            "confidence": 0.5,
            "narrative_reason": "fake",
            "expected_day_type": "T1_TREND_BULLISH_OLHC",
        }
    )
    fake = _FakeLLM(text=payload)
    engine = DailyBiasEngine(llm_client=cast(LLMClient, fake))

    out = await engine.run(_input())

    assert out.bias_direction is BiasDirection.NEUTRAL
    assert out.confidence == 0.0
    assert any("parse_error" in w for w in out.warnings)
