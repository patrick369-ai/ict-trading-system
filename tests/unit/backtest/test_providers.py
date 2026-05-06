"""Provider tests — snapshot, plan, and bias provider behavior."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import cast

from ict_trader.backtest import (
    BacktestConfig,
    BatchPlanProvider,
    BatchSnapshotProvider,
    FakeBiasProvider,
    RecordedBiasProvider,
    make_session_state,
)
from ict_trader.core import SetupModel
from ict_trader.market_structure import Direction
from ict_trader.planning.models import (
    DailyProfile,
    MarketNarrative,
    MarketRegime,
    SessionPermission,
    WeeklyProfile,
)
from ict_trader.replay.runner import PlanProvider, SnapshotProvider
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture


def _config(*, allowed_setups: list[SetupModel] | None = None) -> BacktestConfig:
    return BacktestConfig(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
        instrument="MNQ",
        setup_models=allowed_setups or [SetupModel.UNICORN],
    )


def test_batch_snapshot_provider_satisfies_protocol() -> None:
    provider = BatchSnapshotProvider()
    typed: SnapshotProvider = provider
    assert callable(typed)


def test_batch_plan_provider_satisfies_protocol() -> None:
    fake = FakeBiasProvider(
        narrative=_dummy_narrative(),
    )
    plan_provider = BatchPlanProvider(
        bias_payload_provider=fake,
        config=_config(),
    )
    typed: PlanProvider = plan_provider
    assert callable(typed)


def test_fake_bias_provider_returns_same_narrative_for_every_lookup() -> None:
    narrative = _dummy_narrative()
    fake = FakeBiasProvider(narrative=narrative)
    assert fake(date(2025, 6, 26), "MNQ") is narrative
    assert fake(date(2025, 7, 4), "ES") is narrative


def test_recorded_bias_provider_loads_jsonl(tmp_path: Path) -> None:
    base_narrative = _dummy_narrative()
    fixture_path = tmp_path / "bias.jsonl"
    fixture_path.write_text(base_narrative.model_dump_json() + "\n", encoding="utf-8")

    provider = RecordedBiasProvider.from_path(fixture_path, symbol="MNQ")
    direct = provider(base_narrative.generated_at.date(), "MNQ")
    assert direct is not None
    assert direct.directional_bias == base_narrative.directional_bias

    fallback = provider(base_narrative.generated_at.date() + timedelta(days=5), "MNQ")
    assert fallback is not None
    assert fallback.directional_bias == base_narrative.directional_bias


def test_recorded_bias_provider_returns_none_when_symbol_unseen(tmp_path: Path) -> None:
    fixture_path = tmp_path / "bias.jsonl"
    fixture_path.write_text(
        _dummy_narrative().model_dump_json() + "\n",
        encoding="utf-8",
    )
    provider = RecordedBiasProvider.from_path(fixture_path, symbol="MNQ")
    assert provider(date(2025, 1, 1), "ES") is None


def test_batch_plan_provider_emits_plan_when_narrative_resolves() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()

    narrative = MarketNarrative(
        snapshot_id=snapshot.id,
        generated_at=snapshot.as_of,
        directional_bias=Direction.BULLISH,
        draw_on_liquidity=snapshot.liquidity_map.nearest_bsl,
        confidence=0.85,
        weekly_profile=WeeklyProfile.IV_WEDNESDAY_HIGH,
        daily_profile=DailyProfile.T1_TREND_BULLISH_OLHC,
        session_state=make_session_state(
            session="NY",
            permission=SessionPermission.ALLOWED,
            direction=Direction.BULLISH,
        ),
        market_regime=MarketRegime.TRENDING,
    )

    plan_provider = BatchPlanProvider(
        bias_payload_provider=FakeBiasProvider(narrative=narrative),
        config=_config(),
    )
    plan = plan_provider(snapshot)
    assert plan is not None
    assert plan.symbol == snapshot.symbol
    assert Direction.BULLISH in plan.allowed_directions
    assert SetupModel.UNICORN in plan.allowed_setups


def test_batch_plan_provider_returns_none_when_bias_provider_returns_none() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()

    def empty_provider(trading_date: date, symbol: str) -> MarketNarrative | None:
        return None

    plan_provider = BatchPlanProvider(
        bias_payload_provider=empty_provider,
        config=_config(),
    )
    assert plan_provider(snapshot) is None


def test_batch_snapshot_provider_with_precomputed_events() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    candle = fixture.candle_series.candles[-1]
    close_at = candle.ts_utc + timedelta(seconds=candle.timeframe.seconds())

    provider = BatchSnapshotProvider(
        precomputed_events_by_close={close_at: tuple(fixture.detector_events)},
    )
    snapshot = provider(candle, fixture.candle_series.candles)
    assert snapshot is not None
    assert snapshot.symbol == candle.symbol
    assert snapshot.base_timeframe == candle.timeframe
    assert snapshot.data_watermark == candle.ts_utc
    assert snapshot.as_of == close_at


def test_batch_snapshot_provider_returns_none_for_missing_precomputed_bar() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    provider = BatchSnapshotProvider(precomputed_events_by_close={})
    candle = fixture.candle_series.candles[-1]
    assert provider(candle, fixture.candle_series.candles) is None


def _dummy_narrative() -> MarketNarrative:
    return MarketNarrative(
        snapshot_id=cast(
            object,
            __import__("uuid").uuid4(),
        ),
        generated_at=datetime(2025, 6, 26, 14, 0, tzinfo=UTC),
        directional_bias=Direction.BULLISH,
        confidence=0.8,
    )
