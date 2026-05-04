"""Deterministic TradingPlan provider tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from ict_trader.entry_engine import SetupModel
from ict_trader.market_state import MarketStateSnapshot
from ict_trader.market_structure import (
    Direction,
    EntityRef,
    EventFamily,
    EventStatus,
    MarketStructureEvent,
)
from ict_trader.planning import (
    DailyProfile,
    DeterministicTradingPlanProvider,
    MarketNarrative,
    MarketRegime,
    ProfileNarrativeInput,
    RiskBudget,
    SessionPermission,
    SessionState,
    TradingPlan,
    TradingPlanBuildStatus,
    TradingPlanSourceKind,
    TradingPlanSourceMetadata,
    WeeklyProfile,
    validate_trading_plan_snapshot_boundary,
)
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture

INITIAL_UNIVERSE_SYMBOLS = (
    "NQ",
    "MNQ",
    "ES",
    "MES",
    "YM",
    "MYM",
    "GC",
    "MGC",
    "SI",
    "SIL",
    "CL",
    "MCL",
)


def test_profile_input_provider_builds_plan_with_source_metadata() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    provider = DeterministicTradingPlanProvider.from_profile_input(
        profile_input=_profile_input(snapshot.liquidity_map.nearest_bsl),
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
        source_kind=TradingPlanSourceKind.FIXTURE_PROFILE_INPUT,
        source_id=fixture.replay_scenario_id,
        source_path=str(fixture.replay_source_path),
        source_version="m1-fixture-v1",
    )

    result = provider.build(snapshot)

    assert result.status == TradingPlanBuildStatus.ACCEPTED
    assert result.accepted is True
    assert result.plan is not None
    assert result.narrative is not None
    assert result.rejection_reasons == []
    assert result.source_metadata.source_kind == TradingPlanSourceKind.FIXTURE_PROFILE_INPUT
    assert result.source_metadata.source_id == fixture.replay_scenario_id
    assert result.source_metadata.source_path == str(fixture.replay_source_path)
    assert result.source_metadata.snapshot_id == snapshot.id
    assert result.source_metadata.narrative_id == result.narrative.id
    assert result.source_metadata.plan_id == result.plan.id
    assert result.plan.narrative_id == result.narrative.id
    assert result.plan.draw_on_liquidity == snapshot.liquidity_map.nearest_bsl
    assert provider(snapshot) is not None


@pytest.mark.parametrize("symbol", INITIAL_UNIVERSE_SYMBOLS)
def test_profile_input_provider_preserves_snapshot_symbol_for_initial_universe(
    symbol: str,
) -> None:
    snapshot = _snapshot_with_symbol(
        m1_unicorn_bullish_replay_fixture().build_snapshot(),
        symbol,
    )
    provider = DeterministicTradingPlanProvider.from_profile_input(
        profile_input=_profile_input(snapshot.liquidity_map.nearest_bsl),
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
        source_id=f"{symbol.lower()}-structured-profile-input",
    )

    result = provider.build(snapshot)

    assert result.accepted is True
    assert result.plan is not None
    assert result.plan.symbol == symbol


def test_plan_snapshot_boundary_does_not_treat_mini_and_micro_as_equivalent() -> None:
    snapshot = _snapshot_with_symbol(
        m1_unicorn_bullish_replay_fixture().build_snapshot(),
        "MNQ",
    )
    plan = TradingPlan(
        symbol="NQ",
        trading_date=snapshot.as_of.date(),
        allowed_directions=[Direction.BULLISH],
        allowed_setups=[SetupModel.UNICORN],
        allowed_sessions=["NY_AM"],
        draw_on_liquidity=snapshot.liquidity_map.nearest_bsl,
        risk_budget=_risk_budget(),
        created_at=snapshot.as_of,
    )

    rejection_reasons = validate_trading_plan_snapshot_boundary(plan, snapshot)

    assert "TradingPlan.symbol must match MarketStateSnapshot.symbol" in rejection_reasons


def test_profile_input_provider_uses_injected_session_labels_without_calendar_policy() -> None:
    snapshot = _snapshot_with_symbol(
        m1_unicorn_bullish_replay_fixture().build_snapshot(),
        "GC",
    )
    provider = DeterministicTradingPlanProvider.from_profile_input(
        profile_input=_profile_input(
            snapshot.liquidity_map.nearest_bsl,
            session="COMEX_AM",
        ),
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="COMEX_AM",
        allowed_sessions=["COMEX_AM"],
        source_id="gc-custom-session-profile-input",
    )

    result = provider.build(snapshot)

    assert result.accepted is True
    assert result.plan is not None
    assert result.plan.symbol == "GC"
    assert result.plan.allowed_sessions == ["COMEX_AM"]


def test_profile_input_provider_does_not_infer_plan_from_symbol_or_raw_candles() -> None:
    snapshot = _snapshot_with_symbol(
        m1_unicorn_bullish_replay_fixture().build_snapshot(),
        "NQ",
    )
    provider = DeterministicTradingPlanProvider.from_profile_input(
        profile_input=_profile_input(
            snapshot.liquidity_map.nearest_bsl,
            directional_bias=None,
        ),
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
        source_id="nq-raw-candles-cannot-create-plan",
    )

    result = provider.build(snapshot)

    assert snapshot.recent_candles[snapshot.base_timeframe]
    assert result.rejected is True
    assert result.narrative is None
    assert result.plan is None
    assert "ProfileNarrativeInput.directional_bias is required" in result.rejection_reasons


def test_market_narrative_provider_builds_plan_with_narrative_metadata() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    narrative = _narrative(snapshot.id, snapshot.liquidity_map.nearest_bsl)
    provider = DeterministicTradingPlanProvider.from_narrative(
        narrative=narrative,
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
        source_id="recorded-narrative-fixture",
    )

    result = provider.build(snapshot)

    assert result.accepted is True
    assert result.plan is not None
    assert result.source_metadata.source_kind == TradingPlanSourceKind.MARKET_NARRATIVE
    assert result.source_metadata.narrative_id == narrative.id
    assert result.source_metadata.plan_id == result.plan.id
    assert result.plan.narrative_id == narrative.id


def test_provider_fails_closed_without_creating_narrative_for_invalid_profile_input() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    provider = DeterministicTradingPlanProvider.from_profile_input(
        profile_input=_profile_input(
            snapshot.liquidity_map.nearest_bsl,
            directional_bias=None,
        ),
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
        source_id="invalid-profile-input",
    )

    result = provider.build(snapshot)

    assert result.rejected is True
    assert result.plan is None
    assert result.narrative is None
    assert provider(snapshot) is None
    assert result.source_metadata.snapshot_id == snapshot.id
    assert result.source_metadata.narrative_id is None
    assert result.source_metadata.plan_id is None
    assert "ProfileNarrativeInput.directional_bias is required" in result.rejection_reasons


def test_provider_fails_closed_when_dol_ref_is_not_snapshot_visible() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    missing_ref = EntityRef(kind="bsl", id=uuid4(), context="market_structure")
    provider = DeterministicTradingPlanProvider.from_profile_input(
        profile_input=_profile_input(missing_ref),
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
        source_id="unresolved-dol-profile-input",
    )

    result = provider.build(snapshot)

    assert result.rejected is True
    assert result.plan is None
    assert result.narrative is not None
    assert provider(snapshot) is None
    assert result.source_metadata.narrative_id == result.narrative.id
    assert result.source_metadata.plan_id is None
    assert any("EntityRef cannot be resolved" in reason for reason in result.rejection_reasons)


def test_profile_input_provider_resolves_decimal_dol_to_snapshot_liquidity_ref() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    provider = DeterministicTradingPlanProvider.from_profile_input(
        profile_input=_profile_input(Decimal("18428.00")),
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
        source_id="decimal-dol-profile-input",
    )

    result = provider.build(snapshot)

    assert result.accepted is True
    assert result.plan is not None
    assert result.plan.draw_on_liquidity == snapshot.liquidity_map.nearest_bsl


def test_profile_input_provider_accepts_snapshot_visible_key_level_dol_ref() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    key_level = _dol_event(
        snapshot,
        event_type="pdh",
        family=EventFamily.KEY_LEVEL,
        price_level=Decimal("18431.00"),
        direction=None,
    )
    snapshot = snapshot.model_copy(update={"active_events": [*snapshot.active_events, key_level]})
    provider = DeterministicTradingPlanProvider.from_profile_input(
        profile_input=_profile_input(key_level.ref),
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
        source_id="key-level-dol-profile-input",
    )

    result = provider.build(snapshot)

    assert result.accepted is True
    assert result.plan is not None
    assert result.plan.draw_on_liquidity == key_level.ref


def test_provider_decimal_dol_prefers_confirmed_evidence_over_candidate_same_price() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    candidate_bsl = _dol_event(
        snapshot,
        event_type="bsl",
        family=EventFamily.LIQUIDITY,
        price_level=Decimal("18428.00"),
        status=EventStatus.CANDIDATE,
    )
    snapshot = snapshot.model_copy(
        update={"active_events": [*snapshot.active_events, candidate_bsl]}
    )
    provider = DeterministicTradingPlanProvider.from_profile_input(
        profile_input=_profile_input(Decimal("18428.00")),
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
        source_id="decimal-dol-confirmed-over-candidate",
    )

    result = provider.build(snapshot)

    assert result.accepted is True
    assert result.plan is not None
    assert result.plan.draw_on_liquidity == snapshot.liquidity_map.nearest_bsl


def test_provider_fails_closed_when_decimal_dol_only_matches_candidate_evidence() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    candidate_bsl = _dol_event(
        snapshot,
        event_type="bsl",
        family=EventFamily.LIQUIDITY,
        price_level=Decimal("18429.00"),
        status=EventStatus.CANDIDATE,
    )
    snapshot = snapshot.model_copy(
        update={"active_events": [*snapshot.active_events, candidate_bsl]}
    )
    provider = DeterministicTradingPlanProvider.from_profile_input(
        profile_input=_profile_input(Decimal("18429.00")),
        risk_budget=_risk_budget(),
        allowed_setups=[SetupModel.UNICORN],
        required_setups=[SetupModel.UNICORN],
        current_session="NY_AM",
        allowed_sessions=["NY_AM"],
        source_id="decimal-dol-candidate-only",
    )

    result = provider.build(snapshot)

    assert result.rejected is True
    assert result.plan is None
    assert (
        "MarketNarrative.draw_on_liquidity Decimal source is not executable: "
        "must reference confirmed liquidity/key_level"
    ) in result.rejection_reasons


def test_source_metadata_requires_explicit_source_id() -> None:
    try:
        TradingPlanSourceMetadata(
            source_kind=TradingPlanSourceKind.PROFILE_NARRATIVE_INPUT,
            provider_name="ict_trader.planning.test_provider",
            source_id=" ",
        )
    except ValueError as exc:
        assert "non-empty" in str(exc)
    else:
        raise AssertionError("source metadata must reject blank source_id")


def test_plan_snapshot_boundary_rejects_non_executable_plan_fixture() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    plan = TradingPlan(
        symbol=snapshot.symbol,
        trading_date=snapshot.as_of.date(),
        allowed_directions=[Direction.BULLISH],
        allowed_setups=[SetupModel.UNICORN],
        allowed_sessions=["NY_AM"],
        draw_on_liquidity=None,
        no_trade_conditions=["manual no-trade fixture"],
        risk_budget=_risk_budget(),
        created_at=snapshot.as_of,
    )

    rejection_reasons = validate_trading_plan_snapshot_boundary(plan, snapshot)

    assert "TradingPlan.no_trade_conditions must be empty" in rejection_reasons
    assert "TradingPlan.draw_on_liquidity is required" in rejection_reasons


def test_plan_snapshot_boundary_resolves_decimal_dol_to_confirmed_snapshot_evidence() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()
    candidate_bsl = _dol_event(
        snapshot,
        event_type="bsl",
        family=EventFamily.LIQUIDITY,
        price_level=Decimal("18428.00"),
        status=EventStatus.CANDIDATE,
    )
    snapshot = snapshot.model_copy(
        update={"active_events": [*snapshot.active_events, candidate_bsl]}
    )
    plan = TradingPlan(
        symbol=snapshot.symbol,
        trading_date=snapshot.as_of.date(),
        allowed_directions=[Direction.BULLISH],
        allowed_setups=[SetupModel.UNICORN],
        allowed_sessions=["NY_AM"],
        draw_on_liquidity=Decimal("18428.00"),
        risk_budget=_risk_budget(),
        created_at=snapshot.as_of,
    )

    rejection_reasons = validate_trading_plan_snapshot_boundary(plan, snapshot)

    assert rejection_reasons == []


def _narrative(
    snapshot_id: UUID,
    draw_on_liquidity: EntityRef | Decimal | None,
) -> MarketNarrative:
    return MarketNarrative(
        snapshot_id=snapshot_id,
        generated_at=datetime(2026, 5, 1, 13, 30, tzinfo=UTC),
        directional_bias=Direction.BULLISH,
        draw_on_liquidity=draw_on_liquidity,
        confidence=0.8,
        weekly_profile=WeeklyProfile.I_CLASSIC_TUESDAY_LOW,
        daily_profile=DailyProfile.T1_TREND_BULLISH_OLHC,
        session_state=SessionState(
            session="NY_AM",
            permission=SessionPermission.ALLOWED,
            direction=Direction.BULLISH,
        ),
        market_regime=MarketRegime.TRENDING,
        reasoning="structured fixture narrative",
    )


def _profile_input(
    draw_on_liquidity: EntityRef | Decimal | None,
    *,
    directional_bias: Direction | None = Direction.BULLISH,
    session: str = "NY_AM",
) -> ProfileNarrativeInput:
    return ProfileNarrativeInput(
        generated_at=datetime(2026, 5, 1, 13, 30, tzinfo=UTC),
        directional_bias=directional_bias,
        draw_on_liquidity=draw_on_liquidity,
        confidence=0.8,
        weekly_profile=WeeklyProfile.I_CLASSIC_TUESDAY_LOW,
        daily_profile=DailyProfile.T1_TREND_BULLISH_OLHC,
        session_state=SessionState(
            session=session,
            permission=SessionPermission.ALLOWED,
            direction=Direction.BULLISH,
        ),
        market_regime=MarketRegime.TRENDING,
        reasoning="explicit deterministic profile input",
    )


def _risk_budget() -> RiskBudget:
    return RiskBudget(
        max_risk_pct_per_trade=Decimal("1"),
        max_daily_loss_pct=Decimal("3"),
        max_open_positions=1,
        allow_new_positions=True,
    )


def _snapshot_with_symbol(snapshot: MarketStateSnapshot, symbol: str) -> MarketStateSnapshot:
    active_events = [
        event.model_copy(update={"symbol": symbol}) for event in snapshot.active_events
    ]
    recent_events = [
        event.model_copy(update={"symbol": symbol}) for event in snapshot.recent_events
    ]
    recent_candles = {
        timeframe: [candle.model_copy(update={"symbol": symbol}) for candle in candles]
        for timeframe, candles in snapshot.recent_candles.items()
    }
    return snapshot.model_copy(
        update={
            "symbol": symbol,
            "active_events": active_events,
            "recent_events": recent_events,
            "recent_candles": recent_candles,
        }
    )


def _dol_event(
    snapshot: MarketStateSnapshot,
    *,
    event_type: str,
    family: EventFamily,
    price_level: Decimal,
    direction: Direction | None = Direction.BULLISH,
    status: EventStatus = EventStatus.CONFIRMED,
) -> MarketStructureEvent:
    return MarketStructureEvent(
        symbol=snapshot.symbol,
        timeframe=snapshot.base_timeframe,
        family=family,
        event_type=event_type,
        direction=direction,
        status=status,
        formed_at=snapshot.as_of,
        confirmed_at=snapshot.as_of if status == EventStatus.CONFIRMED else None,
        price_level=price_level,
    )
