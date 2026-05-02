"""Unit tests for the local recorded LLM narrative boundary."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from ict_trader.adapters.llm import (
    RECORDED_LLM_NARRATIVE_SCHEMA_VERSION,
    build_trading_plan_from_recorded_llm_response,
    validate_recorded_llm_narrative_response,
)
from ict_trader.core import SetupModel
from ict_trader.market_structure import EntityRef
from ict_trader.planning import RiskBudget, TradingPlanBuildStatus
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture


def test_validate_recorded_llm_response_accepts_structured_profile_input() -> None:
    dol = EntityRef(kind="bsl", id=uuid4(), context="market_structure")

    result = validate_recorded_llm_narrative_response(
        _recorded_response(draw_on_liquidity=dol.model_dump(mode="json"))
    )

    assert result.accepted is True
    assert result.rejection_reasons == []
    assert result.profile_input is not None
    assert result.profile_input.draw_on_liquidity == dol


def test_validate_recorded_llm_response_accepts_decimal_dol_string() -> None:
    result = validate_recorded_llm_narrative_response(
        _recorded_response(draw_on_liquidity="18428.00")
    )

    assert result.profile_input is not None
    assert result.profile_input.draw_on_liquidity == Decimal("18428.00")


def test_validate_recorded_llm_response_rejects_missing_direction() -> None:
    profile = _profile(draw_on_liquidity="18428.00")
    del profile["directional_bias"]

    result = validate_recorded_llm_narrative_response(_recorded_response(profile=profile))

    assert result.rejected is True
    assert result.profile_input is None
    assert "RecordedLLMResponse.profile.directional_bias is required" in (
        result.rejection_reasons
    )


def test_validate_recorded_llm_response_rejects_unknown_profile() -> None:
    result = validate_recorded_llm_narrative_response(
        _recorded_response(weekly_profile="unknown")
    )

    assert result.rejected is True
    assert (
        "RecordedLLMResponse.profile.weekly_profile cannot be unknown"
        in result.rejection_reasons
    )


def test_validate_recorded_llm_response_rejects_directional_conflict() -> None:
    result = validate_recorded_llm_narrative_response(
        _recorded_response(daily_profile="T2_TREND_BEARISH_OHLC")
    )

    assert result.rejected is True
    assert any(
        "daily_profile conflicts with directional_bias" in reason
        for reason in result.rejection_reasons
    )


def test_validate_recorded_llm_response_rejects_unparseable_dol_text() -> None:
    result = validate_recorded_llm_narrative_response(
        _recorded_response(draw_on_liquidity="buy side liquidity above the high")
    )

    assert result.rejected is True
    assert any(
        "draw_on_liquidity cannot be parsed as Decimal or EntityRef" in reason
        for reason in result.rejection_reasons
    )


def test_validate_recorded_llm_response_rejects_free_form_extra_field() -> None:
    profile = _profile(draw_on_liquidity="18428.00")
    profile["raw_text"] = "free-form model text must not enter the plan boundary"

    result = validate_recorded_llm_narrative_response(_recorded_response(profile=profile))

    assert result.rejected is True
    assert result.profile_input is None
    assert any("profile.raw_text" in reason for reason in result.rejection_reasons)


def test_recorded_llm_plan_builder_rejects_snapshot_mismatch_before_flow() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()

    result = build_trading_plan_from_recorded_llm_response(
        snapshot=snapshot,
        response=_recorded_response(snapshot_id=uuid4(), draw_on_liquidity="18428.00"),
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY",
        allowed_sessions=["NY"],
    )

    assert result.status == TradingPlanBuildStatus.REJECTED
    assert result.plan is None
    assert "RecordedLLMResponse.snapshot_id does not match MarketStateSnapshot.id" in (
        result.rejection_reasons
    )


def _recorded_response(
    *,
    source: str = "recorded",
    snapshot_id: object | None = None,
    profile: dict[str, object] | None = None,
    **profile_overrides: object,
) -> dict[str, object]:
    return {
        "schema_version": RECORDED_LLM_NARRATIVE_SCHEMA_VERSION,
        "source": source,
        "response_id": "local-recorded-001",
        "snapshot_id": snapshot_id or uuid4(),
        "captured_at": datetime(2026, 5, 1, 13, 31, tzinfo=UTC).isoformat(),
        "profile": profile if profile is not None else _profile(**profile_overrides),
    }


def _profile(**overrides: object) -> dict[str, object]:
    profile: dict[str, object] = {
        "generated_at": datetime(2026, 5, 1, 13, 30, tzinfo=UTC).isoformat(),
        "directional_bias": "bullish",
        "draw_on_liquidity": "18428.00",
        "confidence": 0.8,
        "weekly_profile": "I_CLASSIC_TUESDAY_LOW",
        "daily_profile": "T1_TREND_BULLISH_OLHC",
        "session_state": {
            "session": "NY",
            "permission": "allowed",
            "direction": "bullish",
        },
        "market_regime": "trending",
        "reasoning": "recorded structured response fixture",
    }
    profile.update(overrides)
    return profile


def _risk_budget() -> RiskBudget:
    return RiskBudget(
        max_risk_pct_per_trade=Decimal("1"),
        max_daily_loss_pct=Decimal("3"),
        max_open_positions=1,
        allow_new_positions=True,
    )
