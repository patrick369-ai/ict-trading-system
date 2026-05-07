"""DailyBiasEngine unit tests — Sprint 1.B Phase 7 v0.

NEVER hits a real API. The ``LLMClient`` dependency is replaced with a
fake ``_FakeLLM`` whose ``complete()`` returns scripted responses, so
the engine's prompt assembly + response parsing + fail-safe fallbacks
are exercised in isolation.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast

import pytest

from ict_trader.adapters.llm import LLMClient, LLMClientError, LLMResponse
from ict_trader.bias_engine import (
    BiasDirection,
    DailyBiasEngine,
    DailyBiasInput,
    DailyBiasOutput,
    LiquidityPoolSnapshot,
)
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
        if self.raise_exc is not None:
            raise self.raise_exc
        return LLMResponse(
            text=self.text,
            model="claude-sonnet-4-6",
            provider="anthropic_primary",
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_input() -> DailyBiasInput:
    return DailyBiasInput(
        current_ts=datetime(2026, 4, 29, 10, 0, tzinfo=UTC),
        instrument="MNQ",
        bsl_pools=[
            LiquidityPoolSnapshot(
                pool_type="BSL",
                price=Decimal("19250.00"),
                formed_ts=datetime(2026, 4, 28, 14, 0, tzinfo=UTC),
                swept=False,
            )
        ],
        ssl_pools=[
            LiquidityPoolSnapshot(
                pool_type="SSL",
                price=Decimal("19120.00"),
                formed_ts=datetime(2026, 4, 28, 9, 30, tzinfo=UTC),
                swept=True,
            )
        ],
        pdh=Decimal("19245.50"),
        pdl=Decimal("19115.25"),
        weekly_bias_direction=BiasDirection.BULLISH,
        weekly_bias_confidence=0.7,
        has_high_impact_news_today=False,
    )


def _good_output_json() -> str:
    return json.dumps(
        {
            "bias_direction": "BULLISH",
            "confidence": 0.65,
            "narrative_reason": (
                "TRIGGER: PDL swept yesterday in NY AM, draw shifts to "
                "internal range; nearest active D1 FVG CE 19200 = primary "
                "DOL. QUALITY: weekly bias bullish (+0.20), no high-impact "
                "news (+0.05). Capped at 0.65 due to no DXY confirmation yet."
            ),
            "draw_on_liquidity_target": "19250.00",
            "pdh_level": "19245.50",
            "pdl_level": "19115.25",
            "expected_day_type": "T1_TREND_BULLISH_OLHC",
            "warnings": [],
        }
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_parses_well_formed_json() -> None:
    fake = _FakeLLM(text=_good_output_json())
    engine = DailyBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert isinstance(out, DailyBiasOutput)
    assert out.bias_direction == BiasDirection.BULLISH
    assert out.confidence == pytest.approx(0.65)
    assert out.draw_on_liquidity_target == Decimal("19250.00")
    assert out.expected_day_type == DailyProfile.T1_TREND_BULLISH_OLHC
    assert out.warnings == []


@pytest.mark.asyncio
async def test_run_calls_llm_with_daily_bias_tier_and_cache_on() -> None:
    fake = _FakeLLM(text=_good_output_json())
    engine = DailyBiasEngine(llm_client=cast(LLMClient, fake))
    await engine.run(_make_input())
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["model_tier"] == "daily_bias"
    assert call["prompt_cache"] is True
    # System prompt should contain Decision #21 + JSON schema directives
    assert "Decision #21" in call["system"]
    assert "DailyBiasOutput" in call["system"]
    # User block should contain serialized JSON payload
    assert "Today's Daily Bias inputs (JSON)" in call["user"]
    assert "MNQ" in call["user"]


@pytest.mark.asyncio
async def test_run_extracts_json_from_code_fence() -> None:
    """LLM occasionally wraps in ```json fences; engine must tolerate it."""
    fenced = "Here is the answer:\n```json\n" + _good_output_json() + "\n```\n"
    fake = _FakeLLM(text=fenced)
    engine = DailyBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.bias_direction == BiasDirection.BULLISH


@pytest.mark.asyncio
async def test_run_extracts_json_from_leading_prose() -> None:
    """LLM occasionally prepends a sentence; engine must slice on first {."""
    raw = "I think the bias is bullish today. " + _good_output_json() + " Done."
    fake = _FakeLLM(text=raw)
    engine = DailyBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.bias_direction == BiasDirection.BULLISH


@pytest.mark.asyncio
async def test_run_returns_neutral_on_malformed_json() -> None:
    """Bad JSON → fail-safe NEUTRAL, parse_error in warnings."""
    fake = _FakeLLM(text="this is not json at all")
    engine = DailyBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert out.confidence == 0.0
    assert any("parse_error" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_run_returns_neutral_on_schema_violation() -> None:
    """Valid JSON but wrong fields → fail-safe NEUTRAL."""
    bad = json.dumps({"bias": "UP", "score": 0.9})
    fake = _FakeLLM(text=bad)
    engine = DailyBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert any("parse_error" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_run_returns_neutral_on_llm_provider_exhaustion() -> None:
    """LLMClientError → fail-safe NEUTRAL with llm_error in warnings."""
    fake = _FakeLLM(raise_exc=LLMClientError("all providers dead"))
    engine = DailyBiasEngine(llm_client=cast(LLMClient, fake))
    out = await engine.run(_make_input())
    assert out.bias_direction == BiasDirection.NEUTRAL
    assert out.confidence == 0.0
    assert any("llm_error" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_input_pydantic_model_serializes_decimals_as_strings() -> None:
    """Decimal fields must round-trip via JSON without float precision loss."""
    inp = _make_input()
    serialized = inp.model_dump_json()
    parsed = json.loads(serialized)
    # Pydantic v2 default-serializes Decimal as string
    assert parsed["pdh"] == "19245.50"
    assert parsed["pdl"] == "19115.25"


def test_output_rejects_invalid_confidence() -> None:
    """Confidence must be ``[0, 1]``."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        DailyBiasOutput(
            bias_direction=BiasDirection.BULLISH,
            confidence=1.5,
            narrative_reason="x",
        )


def test_output_rejects_empty_narrative() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        DailyBiasOutput(
            bias_direction=BiasDirection.NEUTRAL,
            confidence=0.0,
            narrative_reason="",
        )


def test_prompt_template_file_exists_and_has_required_sections() -> None:
    """Prompt template must exist and cite Decision #21 + schema."""
    from pathlib import Path

    here = Path(__file__).resolve()
    repo_root = here.parents[3]
    prompt_path = repo_root / "src" / "ict_trader" / "bias_engine" / "prompts" / "daily_bias_v0.md"
    assert prompt_path.exists(), f"Prompt template missing at {prompt_path}"
    text = prompt_path.read_text(encoding="utf-8")
    assert "Decision #21" in text
    assert "TRIGGER" in text
    assert "QUALITY" in text
    assert "DailyBiasOutput" in text
    assert "BULLISH" in text and "BEARISH" in text and "NEUTRAL" in text


@pytest.mark.asyncio
async def test_engine_caches_template_after_first_load() -> None:
    """Template loaded once per engine instance to avoid disk IO every call."""
    fake = _FakeLLM(text=_good_output_json())
    engine = DailyBiasEngine(llm_client=cast(LLMClient, fake))
    await engine.run(_make_input())
    await engine.run(_make_input())
    # both calls succeed; template should have been cached on first call
    assert engine._cached_template is not None
    assert len(fake.calls) == 2
    # both system prompts should be identical (cached)
    assert fake.calls[0]["system"] == fake.calls[1]["system"]
