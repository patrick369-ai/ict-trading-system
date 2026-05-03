"""Unit tests for offline LLM prompt / response orchestration."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from ict_trader.adapters.llm import (
    RECORDED_LLM_NARRATIVE_PROMPT_SCHEMA_VERSION,
    RECORDED_LLM_NARRATIVE_SCHEMA_VERSION,
    RecordedLLMNarrativeRejectionCode,
    orchestrate_offline_llm_narrative_plan,
)
from ict_trader.core import SetupModel
from ict_trader.market_state import MarketStateSnapshot
from ict_trader.market_structure import EntityRef
from ict_trader.planning import (
    RiskBudget,
    TradingPlanBuildStatus,
    run_unicorn_trading_flow,
)
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture


def test_offline_orchestration_selects_first_accepted_local_response() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    prompt = _prompt(snapshot)

    result = orchestrate_offline_llm_narrative_plan(
        snapshot=snapshot,
        prompt=prompt,
        responses=[
            _response(
                snapshot,
                prompt=prompt,
                response_id="rejected-unknown-profile",
                weekly_profile="unknown",
            ),
            _response(snapshot, prompt=prompt, response_id="accepted-recorded-response"),
        ],
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY",
        allowed_sessions=["NY"],
    )

    assert result.accepted is True
    assert result.plan_result.status == TradingPlanBuildStatus.ACCEPTED
    assert result.selected_response_index == 1
    assert result.selected_response_id == "accepted-recorded-response"
    assert result.profile_input is not None
    assert result.plan_result.narrative is not None
    assert result.plan_result.plan is not None
    assert len(result.attempts) == 2
    assert _has_reason(
        result.attempts[0].plan_result.rejection_reasons,
        RecordedLLMNarrativeRejectionCode.PROFILE_UNKNOWN,
        "weekly_profile cannot be unknown",
    )


def test_offline_orchestration_aggregates_rejections_and_keeps_flow_closed() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    prompt = _prompt(snapshot)
    missing_ref = EntityRef(kind="bsl", id=uuid4(), context="market_structure")

    result = orchestrate_offline_llm_narrative_plan(
        snapshot=snapshot,
        prompt=prompt,
        responses=[
            _response(
                snapshot,
                prompt=prompt,
                response_id="rejected-dol",
                draw_on_liquidity=missing_ref.model_dump(mode="json"),
            ),
            _response(
                snapshot,
                prompt=prompt,
                response_id="rejected-setup",
            ),
        ],
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.OTE],
        required_setups=[SetupModel.UNICORN],
        current_session="NY",
        allowed_sessions=["NY"],
    )

    assert result.rejected is True
    assert result.plan_result.plan is None
    assert result.selected_response_index is None
    assert result.profile_input is None
    assert len(result.attempts) == 2
    assert _has_reason(
        result.plan_result.rejection_reasons,
        RecordedLLMNarrativeRejectionCode.DOL_UNRESOLVED,
        "response_id=rejected-dol",
    )
    assert _has_reason(
        result.plan_result.rejection_reasons,
        RecordedLLMNarrativeRejectionCode.SETUP_ALLOWLIST,
        "response_id=rejected-setup",
    )

    flow_result = run_unicorn_trading_flow(
        snapshot,
        result.plan_result.plan,
        decided_at=snapshot.as_of,
    )
    assert flow_result.setup_decision is None
    assert flow_result.trade_candidate is None
    assert flow_result.risk_decision is None
    assert flow_result.order_intent is None


def test_offline_orchestration_rejects_empty_response_pack() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()

    result = orchestrate_offline_llm_narrative_plan(
        snapshot=snapshot,
        prompt=_prompt(snapshot),
        responses=[],
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        current_session="NY",
        allowed_sessions=["NY"],
    )

    assert result.rejected is True
    assert result.attempts == ()
    assert result.plan_result.plan is None
    assert _has_reason(
        result.plan_result.rejection_reasons,
        RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
        "responses is empty",
    )


def test_offline_orchestration_rejects_free_form_prompt_text() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    prompt = _prompt(snapshot)
    prompt["raw_prompt"] = "free-form prompt text must stay outside executable input"

    result = orchestrate_offline_llm_narrative_plan(
        snapshot=snapshot,
        prompt=prompt,
        responses=[_response(snapshot, prompt=_prompt(snapshot))],
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY",
        allowed_sessions=["NY"],
    )

    assert result.rejected is True
    assert result.plan_result.plan is None
    assert _has_reason(
        result.plan_result.rejection_reasons,
        RecordedLLMNarrativeRejectionCode.SCHEMA_INVALID,
        "RecordedLLMPrompt.raw_prompt",
    )


def _prompt(snapshot: MarketStateSnapshot) -> dict[str, object]:
    return {
        "schema_version": RECORDED_LLM_NARRATIVE_PROMPT_SCHEMA_VERSION,
        "prompt_id": "offline-unicorn-m1-narrative-prompt",
        "snapshot_id": snapshot.id,
        "created_at": snapshot.as_of.isoformat(),
        "response_schema_version": RECORDED_LLM_NARRATIVE_SCHEMA_VERSION,
        "allowed_setups": ["UNICORN"],
        "allowed_sessions": ["NY"],
    }


def _response(
    snapshot: MarketStateSnapshot,
    *,
    prompt: dict[str, object],
    source: str = "recorded",
    response_id: str = "offline-recorded-response",
    **profile_overrides: object,
) -> dict[str, object]:
    return {
        "schema_version": RECORDED_LLM_NARRATIVE_SCHEMA_VERSION,
        "source": source,
        "response_id": response_id,
        "prompt_id": prompt["prompt_id"],
        "prompt_schema_version": prompt["schema_version"],
        "snapshot_id": snapshot.id,
        "captured_at": snapshot.as_of.isoformat(),
        "profile": _profile(snapshot, **profile_overrides),
    }


def _profile(
    snapshot: MarketStateSnapshot,
    **overrides: object,
) -> dict[str, object]:
    dol = snapshot.liquidity_map.nearest_bsl
    if dol is None:
        raise AssertionError("fixture missing nearest_bsl")
    profile: dict[str, object] = {
        "generated_at": snapshot.as_of.isoformat(),
        "directional_bias": "bullish",
        "draw_on_liquidity": dol.model_dump(mode="json"),
        "confidence": 0.8,
        "weekly_profile": "I_CLASSIC_TUESDAY_LOW",
        "daily_profile": "T1_TREND_BULLISH_OLHC",
        "session_state": {
            "session": "NY",
            "permission": "allowed",
            "direction": "bullish",
        },
        "market_regime": "trending",
        "reasoning": "offline orchestration structured fixture",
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


def _has_reason(
    reasons: list[str],
    code: RecordedLLMNarrativeRejectionCode,
    detail: str,
) -> bool:
    prefix = f"{code.value}:"
    return any(reason.startswith(prefix) and detail in reason for reason in reasons)
