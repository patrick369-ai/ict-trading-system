"""Unit tests for offline fake provider preflight / redaction gate."""

from __future__ import annotations

from decimal import Decimal

from ict_trader.adapters.llm import (
    OFFLINE_LLM_PROVIDER_PREFLIGHT_SCHEMA_VERSION,
    OFFLINE_LLM_REDACTION_SENTINEL,
    RECORDED_LLM_NARRATIVE_PROMPT_SCHEMA_VERSION,
    RECORDED_LLM_NARRATIVE_SCHEMA_VERSION,
    RecordedLLMNarrativeRejectionCode,
    orchestrate_offline_llm_narrative_plan,
    preflight_offline_llm_provider_fixture,
)
from ict_trader.core import SetupModel
from ict_trader.market_state import MarketStateSnapshot
from ict_trader.planning import RiskBudget, run_unicorn_trading_flow
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture


def test_provider_preflight_allows_sanitized_request_then_orchestrates_plan() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    prompt = _prompt(snapshot)
    responses = [_response(snapshot, prompt=prompt, response_id="accepted-response")]
    provider_request = _provider_request(prompt, "accepted-response")

    preflight = preflight_offline_llm_provider_fixture(
        request=provider_request,
        prompt=prompt,
        responses=responses,
        snapshot=snapshot,
    )

    assert preflight.accepted is True
    assert preflight.response_ids == ("accepted-response",)

    result = orchestrate_offline_llm_narrative_plan(
        snapshot=snapshot,
        prompt=prompt,
        responses=responses,
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY",
        allowed_sessions=["NY"],
        provider_request=provider_request,
    )

    assert result.accepted is True
    assert result.plan_result.plan is not None
    assert result.plan_result.narrative is not None
    assert result.selected_response_id == "accepted-response"


def test_provider_preflight_rejects_response_order_before_plan_validation() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    prompt = _prompt(snapshot)
    responses = [
        _response(snapshot, prompt=prompt, response_id="second"),
        _response(snapshot, prompt=prompt, response_id="first"),
    ]
    provider_request = _provider_request(prompt, "first", "second")

    result = orchestrate_offline_llm_narrative_plan(
        snapshot=snapshot,
        prompt=prompt,
        responses=responses,
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY",
        allowed_sessions=["NY"],
        provider_request=provider_request,
    )

    assert result.rejected is True
    assert result.attempts == ()
    assert result.plan_result.plan is None
    assert _has_reason(
        result.plan_result.rejection_reasons,
        RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
        "response fixture order",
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


def test_provider_preflight_requires_redaction_sentinel_without_echoing_input() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    prompt = _prompt(snapshot)
    provider_request = _provider_request(prompt, "accepted-response")
    provider_request["redaction_sentinel"] = "fixture-value-that-must-not-echo"

    result = preflight_offline_llm_provider_fixture(
        request=provider_request,
        prompt=prompt,
        responses=[_response(snapshot, prompt=prompt, response_id="accepted-response")],
        snapshot=snapshot,
    )

    reason_text = "\n".join(result.rejection_reasons)
    assert result.rejected is True
    assert _has_reason(
        result.rejection_reasons,
        RecordedLLMNarrativeRejectionCode.SCHEMA_INVALID,
        "redaction_sentinel",
    )
    assert "fixture-value-that-must-not-echo" not in reason_text


def test_provider_preflight_redaction_gate_suppresses_forbidden_payload_values() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    prompt = _prompt(snapshot)
    provider_request = _provider_request(prompt, "accepted-response")
    provider_request["credentials"] = {
        "value": "fixture-provider-field-value-that-must-not-echo"
    }

    result = preflight_offline_llm_provider_fixture(
        request=provider_request,
        prompt=prompt,
        responses=[_response(snapshot, prompt=prompt, response_id="accepted-response")],
        snapshot=snapshot,
    )

    reason_text = "\n".join(result.rejection_reasons)
    assert result.rejected is True
    assert _has_reason(
        result.rejection_reasons,
        RecordedLLMNarrativeRejectionCode.SCHEMA_INVALID,
        "forbidden provider-only or unredacted fixture field",
    )
    assert "fixture-provider-field-value-that-must-not-echo" not in reason_text
    assert "credentials" not in reason_text


def test_provider_preflight_rejects_prompt_response_schema_mismatch() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    prompt = _prompt(snapshot)
    provider_request = _provider_request(prompt, "accepted-response")
    provider_request["prompt"] = dict(prompt)
    provider_request["prompt"]["response_schema_version"] = (
        "m1.recorded_llm_narrative.v0"
    )

    result = preflight_offline_llm_provider_fixture(
        request=provider_request,
        prompt=prompt,
        responses=[_response(snapshot, prompt=prompt, response_id="accepted-response")],
        snapshot=snapshot,
    )

    assert result.rejected is True
    assert _has_reason(
        result.rejection_reasons,
        RecordedLLMNarrativeRejectionCode.SCHEMA_INVALID,
        "response_schema_version",
    )


def _provider_request(
    prompt: dict[str, object],
    *expected_response_ids: str,
) -> dict[str, object]:
    return {
        "schema_version": OFFLINE_LLM_PROVIDER_PREFLIGHT_SCHEMA_VERSION,
        "request_id": "offline-provider-preflight-request",
        "provider_kind": "fake_provider",
        "network_access": False,
        "redaction_sentinel": OFFLINE_LLM_REDACTION_SENTINEL,
        "prompt": prompt,
        "expected_response_ids": list(expected_response_ids),
    }


def _prompt(snapshot: MarketStateSnapshot) -> dict[str, object]:
    return {
        "schema_version": RECORDED_LLM_NARRATIVE_PROMPT_SCHEMA_VERSION,
        "prompt_id": "offline-preflight-unicorn-prompt",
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
    response_id: str = "offline-preflight-recorded-response",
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
        "reasoning": "offline provider preflight structured fixture",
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
