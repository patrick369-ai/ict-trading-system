"""TradingPlan builder boundary tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from ict_trader.entry_engine import SetupModel
from ict_trader.market_structure import Direction, EntityRef
from ict_trader.planning import (
    DailyProfile,
    MarketNarrative,
    MarketRegime,
    RiskBudget,
    SessionPermission,
    SessionState,
    WeeklyProfile,
    build_trading_plan_from_narrative,
)
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture


def test_builds_plan_from_structured_narrative_and_resolved_dol_ref() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    narrative = _narrative(snapshot.id, snapshot.liquidity_map.nearest_bsl)

    result = build_trading_plan_from_narrative(
        snapshot=snapshot,
        narrative=narrative,
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
    )

    assert result.rejection_reasons == []
    assert result.plan is not None
    assert result.plan.narrative_id == narrative.id
    assert result.plan.allowed_directions == [Direction.BULLISH]
    assert result.plan.draw_on_liquidity == snapshot.liquidity_map.nearest_bsl


def test_builder_resolves_decimal_dol_to_snapshot_liquidity_source() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    narrative = _narrative(snapshot.id, Decimal("18428.00"))

    result = build_trading_plan_from_narrative(
        snapshot=snapshot,
        narrative=narrative,
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
    )

    assert result.plan is not None
    assert result.plan.draw_on_liquidity == snapshot.liquidity_map.nearest_bsl


def test_builder_rejects_unresolved_entity_ref_dol() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    missing_ref = EntityRef(kind="bsl", id=uuid4(), context="market_structure")
    narrative = _narrative(snapshot.id, missing_ref)

    result = build_trading_plan_from_narrative(
        snapshot=snapshot,
        narrative=narrative,
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
    )

    assert result.plan is None
    assert any("EntityRef cannot be resolved" in reason for reason in result.rejection_reasons)


def test_builder_rejects_neutral_narrative() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    narrative = _narrative(
        snapshot.id,
        snapshot.liquidity_map.nearest_bsl,
        directional_bias=Direction.NEUTRAL,
    )

    result = build_trading_plan_from_narrative(
        snapshot=snapshot,
        narrative=narrative,
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
    )

    assert result.plan is None
    assert "MarketNarrative.directional_bias is neutral" in result.rejection_reasons


def test_builder_rejects_no_trade_regime() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    narrative = _narrative(
        snapshot.id,
        snapshot.liquidity_map.nearest_bsl,
        market_regime=MarketRegime.NO_TRADE,
    )

    result = build_trading_plan_from_narrative(
        snapshot=snapshot,
        narrative=narrative,
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
    )

    assert result.plan is None
    assert "MarketNarrative.market_regime is no_trade" in result.rejection_reasons


def test_builder_rejects_session_not_allowed() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    narrative = _narrative(snapshot.id, snapshot.liquidity_map.nearest_bsl)

    result = build_trading_plan_from_narrative(
        snapshot=snapshot,
        narrative=narrative,
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        current_session="LONDON",
        allowed_sessions=["NY_AM"],
    )

    assert result.plan is None
    assert any(
        "current session LONDON is not allowed" in reason
        for reason in result.rejection_reasons
    )
    assert "SessionState.session does not match current_session" in result.rejection_reasons


def _narrative(
    snapshot_id: UUID,
    draw_on_liquidity: EntityRef | Decimal | None,
    *,
    directional_bias: Direction = Direction.BULLISH,
    market_regime: MarketRegime = MarketRegime.TRENDING,
) -> MarketNarrative:
    return MarketNarrative(
        snapshot_id=snapshot_id,
        generated_at=datetime(2026, 5, 1, 13, 30, tzinfo=UTC),
        directional_bias=directional_bias,
        draw_on_liquidity=draw_on_liquidity,
        confidence=0.8,
        weekly_profile=WeeklyProfile.I_CLASSIC_TUESDAY_LOW,
        daily_profile=DailyProfile.T1_TREND_BULLISH_OLHC,
        session_state=SessionState(
            session="NY_AM",
            permission=SessionPermission.ALLOWED,
            direction=directional_bias,
        ),
        market_regime=market_regime,
        reasoning="structured fixture narrative",
    )


def _risk_budget() -> RiskBudget:
    return RiskBudget(
        max_risk_pct_per_trade=Decimal("1"),
        max_daily_loss_pct=Decimal("3"),
        max_open_positions=1,
        allow_new_positions=True,
    )
