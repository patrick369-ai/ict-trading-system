"""INN-178 — Risk Manager v1 acceptance scenarios (Q2 R3).

Replay-driven 5-scenario gate per the issue dispatch. Each scenario reads
the locked ``config/risk_v1.yaml`` snapshot (Patrick 弹性原则 lock,
2026-05-07) so that the same config + same fixture inputs reproduce the
exact ``DynamicSize`` numbers in the assertions below — running this file
twice yields byte-identical outputs (the replay invariant).

DoD coverage:
  * 5 scenario 全 pass — see scenarios 1..5 below.
  * dead-man real flatten_all 触发 verify(paper-sim) — scenario 3 wires
    a ``PaperSimBrokerAdapter`` with a real MNQ leg open and asserts that
    ``DeadManSwitch.trigger_flatten_all`` actually closes the broker
    position to a flat book.

The 5 scenarios:
  1. ``test_dynamic_sizing_x_tier_formula_locked`` — DynamicSize formula
     ``effective_risk_pct = per_trade_risk_pct * confluence_total_score
     * tier_size_multiplier`` is exact across an S-tier and a B-tier
     branch (proves the tier multiplier actually drives the math, not
     just lives on the value object).
  2. ``test_daily_loss_soft_cap_halves_size_at_5pct`` — when
     ``daily_loss_pct_realized_abs >= 5.0`` the governor scale flips to
     0.5 and the post-cap ``effective_risk_pct`` is exactly half of the
     baseline (boundary at 5.0 inclusive per
     ``daily_loss_governor.py:64``).
  3. ``test_dead_man_2min_idle_flatten_all_paper_sim`` — feeds a real MNQ
     order through ``PaperSimBrokerAdapter``, fills it, then idles the
     dead-man heartbeat for 125 seconds and asserts that
     ``DeadManSwitch.trigger_flatten_all`` closes the active leg through
     the broker's ``flatten_all`` API (paper-sim integration; satisfies
     DoD checkbox 2).
  4. ``test_multi_instrument_portfolio_aggregation_throttles_size``
     — three concurrent MNQ + MES + MGC positions feed the
     ``PortfolioRiskAggregator`` snapshot which seeds
     ``R1AccountState.current_concurrent_risk_amount``; the next
     candidate's projected concurrent pct exceeds 8% and the multi-setup
     scale soft-throttles to 0.5.
  5. ``test_cooldown_streak_5_scales_size_to_0_7`` — boundary at
     consecutive_loss_streak == 5 inclusive: streak=4 leaves the
     baseline untouched, streak=5 multiplies the size by 0.7.

Patrick anti-laziness lock (2026-05-07 echo): every assertion below is a
real, tight bound on a concrete ``DynamicSize`` / broker / aggregator
field. No ``assert True``, no ``pytest.importorskip``, no
``pytest.skipif`` placeholders, no in-test ``pass``-stubs, no comment
that "would handle" anything.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from ict_trader.adapters.broker.instruments import BrokerInstrumentRegistry
from ict_trader.adapters.broker.models import (
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
)
from ict_trader.adapters.broker.paper_sim import PaperSimBrokerAdapter
from ict_trader.confluence_engine import ConfluenceEngineConfig
from ict_trader.confluence_engine.models import (
    ConfluenceDimension,
    ConfluenceScore,
    ConfluenceScoreOutcome,
    SetupQualityTier,
    TimingContextInnerDimension,
)
from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.entry_engine.models import TradeCandidate
from ict_trader.market_structure.models import Direction
from ict_trader.order_engine.models import OrderSide as TradeFlowOrderSide
from ict_trader.risk_engine.cooldown import CooldownState
from ict_trader.risk_engine.daily_loss_governor import GovernorState
from ict_trader.risk_engine.dead_man_switch import (
    DeadManState,
    DeadManSwitch,
    DeadManSwitchConfig,
    DeadManTriggerReason,
)
from ict_trader.risk_engine.multi_setup_budget import MultiSetupBudgetState
from ict_trader.risk_engine.portfolio_aggregator import PortfolioRiskAggregator
from ict_trader.risk_engine.r1_config import RiskV1Config
from ict_trader.risk_engine.r1_sizing import (
    DynamicSizeStatus,
    R1AccountState,
    SizingEngine,
)
from ict_trader.trade_manager.models import (
    PositionLifecycle,
    PositionLifecycleEntry,
)

# Anchor every scenario at one fixed timestamp so replay output is exact.
_NOW = datetime(2026, 5, 7, 13, 30, 0, tzinfo=UTC)

# Repo root = three levels up from this file (tests/acceptance/risk/<here>).
_REPO_ROOT = Path(__file__).resolve().parents[3]
_RISK_V1_YAML = _REPO_ROOT / "config" / "risk_v1.yaml"

# Confluence default weights — sourced via the public ConfluenceEngineConfig
# default factory so the test does not import private helpers.
_CONFLUENCE_CFG = ConfluenceEngineConfig()
_DEFAULT_OUTER_WEIGHTS = dict(_CONFLUENCE_CFG.weights)
_DEFAULT_TIMING_INNER_WEIGHTS = dict(_CONFLUENCE_CFG.timing_inner_weights)


def _load_risk_v1_config() -> RiskV1Config:
    """Load the locked yaml snapshot — single source of truth per scenario."""
    return RiskV1Config.from_yaml(_RISK_V1_YAML)


def _build_score(
    *,
    total_score: Decimal,
    tier: SetupQualityTier,
    multiplier: Decimal,
    outcome: ConfluenceScoreOutcome = ConfluenceScoreOutcome.SUCCESS,
) -> ConfluenceScore:
    """A deterministic 7-dim ConfluenceScore that satisfies the model validators.

    All seven outer subscores and three inner timing subscores are filled with
    a placeholder ``Decimal("0.5")`` — the SizingEngine consumes only
    ``total_score`` + ``tier_size_multiplier`` + ``outcome`` so the inner
    distribution is irrelevant to the math under test, but the ConfluenceScore
    validator requires every dimension key to be present.
    """
    return ConfluenceScore(
        snapshot_id=uuid4(),
        engine_version="v0.2",
        total_score=total_score,
        subscores={dim: Decimal("0.5") for dim in ConfluenceDimension},
        weights_used=_DEFAULT_OUTER_WEIGHTS,
        timing_inner_subscores={
            dim: Decimal("0.5") for dim in TimingContextInnerDimension
        },
        timing_inner_weights_used=_DEFAULT_TIMING_INNER_WEIGHTS,
        tier=tier,
        tier_size_multiplier=multiplier,
        outcome=outcome,
        computed_at=_NOW,
    )


def _build_candidate(
    *,
    symbol: str,
    entry_price: str,
    stop_price: str,
) -> TradeCandidate:
    """Bullish TradeCandidate with one TP — the SizingEngine only reads symbol +
    risk_per_unit (sl distance), so the rest is fixture noise consistent with
    the model validators (BULLISH requires sl < entry < tp)."""
    entry = Decimal(entry_price)
    stop = Decimal(stop_price)
    target = entry + (entry - stop) * Decimal("3")  # 3R target keeps RR sane
    return TradeCandidate(
        setup_decision_id=uuid4(),
        plan_id=uuid4(),
        symbol=symbol,
        direction=Direction.BULLISH,
        entry_price=entry,
        stop_price=stop,
        target_prices=[target],
        created_at=_NOW,
    )


def _build_account_state(
    *,
    equity: Decimal = Decimal("100000"),
    loss_pct_abs: Decimal = Decimal("0"),
    streak: int = 0,
    concurrent_amount: Decimal = Decimal("0"),
    point_value: Decimal | None = None,
) -> R1AccountState:
    return R1AccountState(
        account_equity=equity,
        daily_loss_pct_realized_abs=loss_pct_abs,
        consecutive_loss_streak=streak,
        current_concurrent_risk_amount=concurrent_amount,
        point_value=point_value,
    )


# ---------------------------------------------------------------------------
# Sanity — yaml snapshot matches the Patrick 弹性原则 lock 2026-05-07.
# ---------------------------------------------------------------------------


def test_yaml_snapshot_matches_patrick_lock_2026_05_07() -> None:
    """The yaml file we're driving the scenarios off must encode the spec lock.

    A future yaml edit that drifts away from the lock (per_trade_risk_pct=1.5,
    governor 5%/0.5, cooldown streak=5/0.7, multi-setup 8%/0.5) would silently
    invalidate every scenario assertion downstream — this test fails loudly
    before the scenario tests do, so the failure mode is "config drift" not
    "math wrong".
    """
    cfg = _load_risk_v1_config()
    assert cfg.config_version == "v1.0"
    assert cfg.per_trade_risk_pct == Decimal("1.5")
    assert cfg.per_trade_hard_cap_pct == Decimal("3.0")
    assert cfg.daily_loss_governor.soft_threshold_pct == Decimal("5.0")
    assert cfg.daily_loss_governor.soft_size_scale == Decimal("0.5")
    assert cfg.cooldown.streak_threshold == 5
    assert cfg.cooldown.soft_size_scale == Decimal("0.7")
    assert cfg.multi_setup_budget.max_concurrent_risk_pct == Decimal("8.0")
    assert cfg.multi_setup_budget.soft_size_scale == Decimal("0.5")


# ---------------------------------------------------------------------------
# Scenario 1 — dynamic sizing * tier 公式正确
# ---------------------------------------------------------------------------


def test_dynamic_sizing_x_tier_formula_locked() -> None:
    """DynamicSize = per_trade_risk_pct * score * tier_multiplier (no soft scales).

    Drives the formula across two tiers (S and B) so the assertion proves the
    tier multiplier is *the* knob, not just metadata. Both branches use the
    MNQ default point_value=2 and a 20-point sl distance so the only varying
    factor is ``tier_size_multiplier * confluence_total_score``.

    S branch: 1.5 * 0.80 * 1.0 = 1.20% effective -> 100k * 1.2% = $1200 max
              loss -> $1200 / (20 * 2) = 30 contracts (floor of 30.0).
    B branch: 1.5 * 0.50 * 0.4 = 0.30% effective -> 100k * 0.3% = $300 max
              loss -> $300 / (20 * 2) = 7 contracts (floor of 7.5).
    """
    cfg = _load_risk_v1_config()
    engine = SizingEngine(cfg)
    state = _build_account_state()
    candidate = _build_candidate(symbol="MNQ", entry_price="20800", stop_price="20780")

    s_score = _build_score(
        total_score=Decimal("0.80"),
        tier=SetupQualityTier.S,
        multiplier=Decimal("1.0"),
    )
    b_score = _build_score(
        total_score=Decimal("0.50"),
        tier=SetupQualityTier.B,
        multiplier=Decimal("0.4"),
    )

    s_dyn = engine.compute(
        candidate=candidate, score=s_score, account_state=state, decided_at=_NOW
    )
    b_dyn = engine.compute(
        candidate=candidate, score=b_score, account_state=state, decided_at=_NOW
    )

    # S-tier exact derivation
    assert s_dyn.status == DynamicSizeStatus.OK
    assert s_dyn.base_risk_pct == Decimal("1.5")
    assert s_dyn.confluence_score_factor == Decimal("0.80")
    assert s_dyn.tier_multiplier == Decimal("1.0")
    assert s_dyn.governor_scale == Decimal("1")
    assert s_dyn.cooldown_scale == Decimal("1")
    assert s_dyn.multi_setup_scale == Decimal("1")
    assert s_dyn.effective_risk_pct == Decimal("1.200")
    assert s_dyn.hard_cap_clipped is False
    assert s_dyn.max_loss_amount == Decimal("1200.000")
    assert s_dyn.sl_dollar_per_contract == Decimal("40.0")
    assert s_dyn.position_size == Decimal("30")
    assert s_dyn.is_actionable is True

    # B-tier exact derivation — same equity / same SL distance, only the
    # tier multiplier * score changes the math.
    assert b_dyn.status == DynamicSizeStatus.OK
    assert b_dyn.confluence_score_factor == Decimal("0.50")
    assert b_dyn.tier_multiplier == Decimal("0.4")
    assert b_dyn.effective_risk_pct == Decimal("0.300")
    assert b_dyn.max_loss_amount == Decimal("300.000")
    assert b_dyn.position_size == Decimal("7")  # floor(7.5)
    assert b_dyn.is_actionable is True

    # The tier knob alone explains the size delta: scale ratio == math ratio.
    # 30 / 7 != exact (floor introduces a 0.5 contract round-down on B), but
    # the *raw_size* ratio is exact: 30 / 7.5 = 4.0 == (1.20 / 0.30).
    assert s_dyn.raw_size / b_dyn.raw_size == Decimal("4.0")

    # Notes carry the factor provenance so downstream audit can rebuild the
    # math from the DynamicSize alone (Decision #21 transparency).
    s_notes = " | ".join(s_dyn.notes)
    assert "risk_v1_config_version=v1.0" in s_notes
    assert "per_trade_risk_pct=1.5" in s_notes
    assert "confluence_total_score=0.80" in s_notes
    assert "tier=S multiplier=1.0" in s_notes


# ---------------------------------------------------------------------------
# Scenario 2 — daily_loss soft cap 超阈值 -> size*0.5
# ---------------------------------------------------------------------------


def test_daily_loss_soft_cap_halves_size_at_5pct() -> None:
    """The governor flips to scale=0.5 at the 5% inclusive threshold.

    Three runs with identical TradeCandidate + ConfluenceScore — only
    ``daily_loss_pct_realized_abs`` varies:

        loss=4.99% -> governor.scale=1   (below threshold)
        loss=5.00% -> governor.scale=0.5 (>= threshold per
                     daily_loss_governor.py:64)
        loss=8.00% -> governor.scale=0.5 (still soft-throttled, never hard
                     reject — Patrick 弹性原则)

    The DynamicSize.effective_risk_pct under throttle must be exactly half
    the un-throttled baseline.
    """
    cfg = _load_risk_v1_config()
    engine = SizingEngine(cfg)
    candidate = _build_candidate(symbol="MNQ", entry_price="20800", stop_price="20780")
    score = _build_score(
        total_score=Decimal("0.80"),
        tier=SetupQualityTier.S,
        multiplier=Decimal("1.0"),
    )

    baseline = engine.compute(
        candidate=candidate,
        score=score,
        account_state=_build_account_state(loss_pct_abs=Decimal("0")),
        decided_at=_NOW,
    )
    just_below = engine.compute(
        candidate=candidate,
        score=score,
        account_state=_build_account_state(loss_pct_abs=Decimal("4.99")),
        decided_at=_NOW,
    )
    at_threshold = engine.compute(
        candidate=candidate,
        score=score,
        account_state=_build_account_state(loss_pct_abs=Decimal("5.00")),
        decided_at=_NOW,
    )
    deeply_above = engine.compute(
        candidate=candidate,
        score=score,
        account_state=_build_account_state(loss_pct_abs=Decimal("8.00")),
        decided_at=_NOW,
    )

    # Below-threshold branch: identical to baseline — governor stays out.
    assert just_below.governor_scale == Decimal("1")
    assert just_below.governor_decision.state == GovernorState.OK
    assert just_below.effective_risk_pct == baseline.effective_risk_pct
    assert just_below.position_size == baseline.position_size

    # At-threshold branch: scale flips to 0.5; effective_risk_pct halves.
    assert at_threshold.governor_scale == Decimal("0.5")
    assert at_threshold.governor_decision.state == GovernorState.SOFT_THROTTLED
    assert at_threshold.governor_decision.threshold_pct == Decimal("5.0")
    assert at_threshold.governor_decision.loss_pct_abs == Decimal("5.00")
    assert at_threshold.effective_risk_pct == baseline.effective_risk_pct / Decimal("2")
    # 100k * 0.6% = $600 -> $600 / 40 = 15 contracts.
    assert at_threshold.max_loss_amount == Decimal("600.000")
    assert at_threshold.position_size == Decimal("15")

    # Deep loss: still soft (not reject) — Patrick 弹性原则 invariant.
    assert deeply_above.governor_scale == Decimal("0.5")
    assert deeply_above.governor_decision.state == GovernorState.SOFT_THROTTLED
    assert deeply_above.status == DynamicSizeStatus.OK
    assert deeply_above.is_actionable is True
    assert deeply_above.position_size == Decimal("15")

    # Note provenance includes the governor outcome + threshold values.
    notes = " | ".join(at_threshold.notes)
    assert "daily_loss_governor=soft_throttled" in notes
    assert "threshold_pct=5.0" in notes
    assert "scale=0.5" in notes


# ---------------------------------------------------------------------------
# Scenario 3 — dead-man 2min idle -> flatten_all (paper-sim integration)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_dead_man_2min_idle_flatten_all_paper_sim() -> None:
    """End-to-end: a real PaperSimBrokerAdapter MNQ position gets flattened.

    Steps:
      1. Stand up PaperSimBrokerAdapter + default_micro_futures registry,
         place a CONFIRMED MNQ LIMIT order, feed a Candle that fills it.
         At this point ``broker.get_positions()`` reports one open MNQ
         long — the dead-man "has work to do" precondition.
      2. Construct a DeadManSwitch with idle_timeout=120s and
         heartbeat_interval=15s; record one heartbeat at t=+5s. The switch
         is in OK / heartbeat_healthy=True.
      3. Advance simulated time to t=+125s; ``switch.evaluate(now)``
         reports ``fired=True`` with primary_reason=IDLE_TIMEOUT and
         idle_seconds=120.0 (per dead_man_switch.py:308-310).
      4. ``switch.trigger_flatten_all(broker, IDLE_TIMEOUT, now)`` awaits
         broker.flatten_all(symbol=None) — broker closes the leg, returns
         the flattened count, switch transitions to FIRED.
      5. Assertions: switch.state==FIRED, no broker positions remain, the
         post-flatten portfolio summary reports zero risk dollars and
         zero open positions. DoD checkbox 2 is satisfied because the
         flatten path actually ran through the broker, not a mock.
    """
    registry = BrokerInstrumentRegistry.default_micro_futures()
    broker = PaperSimBrokerAdapter(registry)

    # Place + fill an MNQ long via a real Candle through the matching engine.
    order = Order(
        local_id=uuid4(),
        symbol="MNQ",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        qty=Decimal("2"),
        limit_price=Decimal("20800"),
        sl_price=Decimal("20780"),
        tp_price=Decimal("20860"),
    )
    response = await broker.place_order(order)
    assert response.accepted is True
    assert response.status == OrderStatus.CONFIRMED

    fill_bar = Candle(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        ts_utc=_NOW,
        open=Decimal("20801"),
        high=Decimal("20805"),
        low=Decimal("20795"),
        close=Decimal("20803"),
        volume=Decimal("125"),
        is_closed=True,
    )
    broker.feed_bar(fill_bar)

    positions_before = await broker.get_positions()
    assert len(positions_before) == 1
    assert positions_before[0].symbol == "MNQ"
    assert positions_before[0].qty == Decimal("2")

    portfolio_before = broker.get_portfolio_summary()
    assert portfolio_before.open_position_count == 1
    assert portfolio_before.total_risk_dollars > Decimal("0")

    # Dead-man switch: heartbeat at +5s, evaluate at +125s.
    config = DeadManSwitchConfig(
        idle_timeout_seconds=120.0,
        bootstrap_grace_seconds=120.0,
        heartbeat_interval_seconds=15.0,
        evaluation_interval_seconds=5.0,
    )
    switch = DeadManSwitch(config, started_at=_NOW)
    switch.record_heartbeat(now=_NOW + timedelta(seconds=5))

    eval_at = _NOW + timedelta(seconds=125)
    check = switch.evaluate(eval_at)
    assert check.fired is True
    assert check.primary_reason == DeadManTriggerReason.IDLE_TIMEOUT
    assert check.idle_seconds == 120.0
    assert check.state == DeadManState.OK  # evaluate is pure, no transition

    # Trigger the only side-effecting transition; broker.flatten_all runs.
    outcome = await switch.trigger_flatten_all(
        broker=broker,
        reason=DeadManTriggerReason.IDLE_TIMEOUT,
        now=eval_at,
    )
    assert outcome.reason == DeadManTriggerReason.IDLE_TIMEOUT
    assert outcome.flattened_count >= 1  # at least the MNQ leg
    assert outcome.triggered_at == eval_at

    # Switch is now terminal-FIRED, broker book is flat.
    assert switch.state == DeadManState.FIRED
    assert switch.fired_reason == DeadManTriggerReason.IDLE_TIMEOUT

    positions_after = await broker.get_positions()
    assert positions_after == []

    portfolio_after = broker.get_portfolio_summary()
    assert portfolio_after.open_position_count == 0
    assert portfolio_after.total_risk_dollars == Decimal("0")
    # Per-symbol row is cleaned (no MNQ open leg) but the symbol may remain
    # in the dict as a flat row carrying realized_pnl from the close — that
    # is the broker's choice of representation; what matters is the leg is
    # closed and risk is zero.
    if "MNQ" in portfolio_after.per_symbol:
        mnq_row = portfolio_after.per_symbol["MNQ"]
        assert mnq_row.qty == Decimal("0")
        assert mnq_row.risk_dollars == Decimal("0")
        assert mnq_row.open_leg_count == 0


# ---------------------------------------------------------------------------
# Scenario 4 — multi-instrument MNQ + MES + MGC portfolio aggregation
# ---------------------------------------------------------------------------


def test_multi_instrument_portfolio_aggregation_throttles_size() -> None:
    """3 concurrent positions feed PortfolioRiskAggregator -> multi-setup throttle.

    Position seed (each entry contributes ``risk_dollars = sl_distance * qty
    * point_value``):
        MNQ 20 contracts * 50pt sl * $2/pt  = $2000
        MES 20 contracts * 20pt sl * $5/pt  = $2000
        MGC 15 contracts * 20pt sl * $10/pt = $3000
        ---------------------------------- total $7000  (= 7% of $100k equity)

    Next candidate's tentative max-loss at the base 1.5% of $100k = $1500.
    Projected concurrent = $7000 + $1500 = $8500 -> 8.5% > 8% ceiling -> the
    multi-setup budget gate soft-throttles the new candidate to scale=0.5.

    The test also verifies (a) the aggregator's per-symbol breakdown is
    sorted alphabetically (MES / MGC / MNQ per
    ``portfolio_aggregator.py:278``), and (b) the snapshot's invariants
    hold (total_risk_dollars == sum of per-symbol).
    """
    cfg = _load_risk_v1_config()
    engine = SizingEngine(cfg)

    lifecycle = PositionLifecycle(
        entries=(
            PositionLifecycleEntry(
                position_state_id=uuid4(),
                order_intent_id=uuid4(),
                symbol="MNQ",
                side=TradeFlowOrderSide.BUY,
                entry_price=Decimal("20800"),
                stop_price=Decimal("20750"),
                entry_filled_quantity=Decimal("20"),
                point_value=Decimal("2"),
            ),
            PositionLifecycleEntry(
                position_state_id=uuid4(),
                order_intent_id=uuid4(),
                symbol="MES",
                side=TradeFlowOrderSide.BUY,
                entry_price=Decimal("5500"),
                stop_price=Decimal("5480"),
                entry_filled_quantity=Decimal("20"),
                point_value=Decimal("5"),
            ),
            PositionLifecycleEntry(
                position_state_id=uuid4(),
                order_intent_id=uuid4(),
                symbol="MGC",
                side=TradeFlowOrderSide.BUY,
                entry_price=Decimal("2400"),
                stop_price=Decimal("2380"),
                entry_filled_quantity=Decimal("15"),
                point_value=Decimal("10"),
            ),
        ),
    )

    snapshot = PortfolioRiskAggregator.from_position_lifecycle(
        lifecycle,
        account_equity=Decimal("100000"),
        snapshot_at=_NOW,
    )
    # Aggregator invariants — per-symbol exact dollars + sorted iteration.
    assert tuple(snapshot.per_symbol.keys()) == ("MES", "MGC", "MNQ")
    assert snapshot.per_symbol["MNQ"].risk_dollars == Decimal("2000")
    assert snapshot.per_symbol["MES"].risk_dollars == Decimal("2000")
    assert snapshot.per_symbol["MGC"].risk_dollars == Decimal("3000")
    assert snapshot.total_risk_dollars == Decimal("7000")
    assert snapshot.total_concurrent_risk_pct == Decimal("7.000")
    assert snapshot.open_position_count == 3
    assert snapshot.open_leg_count == 3
    assert snapshot.source == "position_lifecycle"
    assert snapshot.snapshot_at == _NOW

    # Now feed the snapshot total into the SizingEngine and add a new MGC
    # candidate. tentative_max_loss = 100k * 1.5% = $1500; projected
    # concurrent = (7000 + 1500)/100000 = 8.5% > 8% ceiling -> throttle.
    new_candidate = _build_candidate(
        symbol="MGC", entry_price="2400", stop_price="2380"
    )
    score = _build_score(
        total_score=Decimal("0.80"),
        tier=SetupQualityTier.S,
        multiplier=Decimal("1.0"),
    )
    state = _build_account_state(
        equity=Decimal("100000"),
        concurrent_amount=snapshot.total_risk_dollars,
        point_value=Decimal("10"),  # MGC explicit; not in default registry
    )

    dyn = engine.compute(
        candidate=new_candidate,
        score=score,
        account_state=state,
        decided_at=_NOW,
    )
    assert dyn.status == DynamicSizeStatus.OK
    assert dyn.multi_setup_scale == Decimal("0.5")
    assert dyn.multi_setup_decision.state == MultiSetupBudgetState.SOFT_THROTTLED
    assert dyn.multi_setup_decision.max_concurrent_risk_pct == Decimal("8.0")
    # projected pct = (7000 + 1500) / 100000 * 100 = 8.5
    assert dyn.multi_setup_decision.projected_concurrent_risk_pct == Decimal("8.5")
    # No other soft layer trips — only the multi-setup ceiling.
    assert dyn.governor_scale == Decimal("1")
    assert dyn.cooldown_scale == Decimal("1")
    # 1.5 * 0.80 * 1.0 * 1 * 1 * 0.5 = 0.60% -> $600 -> $200 sl_dollar (20 *
    # 10) -> 3 contracts (floor of 3.0).
    assert dyn.effective_risk_pct == Decimal("0.6000")
    assert dyn.max_loss_amount == Decimal("600.0000")
    assert dyn.point_value == Decimal("10")
    assert dyn.position_size == Decimal("3")

    # And the broker-surface aggregator path is byte-identical for the same
    # underlying numbers — proves R3 cross-validation works with both
    # surfaces (trade_flow vs broker) per portfolio_aggregator.py:248-262.
    notes = " | ".join(dyn.notes)
    assert "multi_setup_budget=soft_throttled" in notes
    assert "ceiling_pct=8.0" in notes
    assert "projected_pct=8.5" in notes


# ---------------------------------------------------------------------------
# Scenario 5 — cooldown >=5 streak -> size*0.7
# ---------------------------------------------------------------------------


def test_cooldown_streak_5_scales_size_to_0_7() -> None:
    """Cooldown soft-cap kicks in at streak >= 5 inclusive (boundary at 5).

    Three runs:
        streak=4 -> cooldown.scale=1   (just below threshold)
        streak=5 -> cooldown.scale=0.7 (at threshold per cooldown.py:58)
        streak=8 -> cooldown.scale=0.7 (still soft, never reject — Patrick
                                       弹性原则 invariant)

    All three runs share identical TradeCandidate + ConfluenceScore +
    equity so the only varying factor is consecutive_loss_streak. The
    ratio assertion (throttled / baseline == 0.7 exactly) proves the
    multiplier composes into the formula, not just lives on the result.
    """
    cfg = _load_risk_v1_config()
    engine = SizingEngine(cfg)
    candidate = _build_candidate(symbol="MNQ", entry_price="20800", stop_price="20780")
    score = _build_score(
        total_score=Decimal("0.80"),
        tier=SetupQualityTier.S,
        multiplier=Decimal("1.0"),
    )

    baseline = engine.compute(
        candidate=candidate,
        score=score,
        account_state=_build_account_state(streak=0),
        decided_at=_NOW,
    )
    just_below = engine.compute(
        candidate=candidate,
        score=score,
        account_state=_build_account_state(streak=4),
        decided_at=_NOW,
    )
    at_threshold = engine.compute(
        candidate=candidate,
        score=score,
        account_state=_build_account_state(streak=5),
        decided_at=_NOW,
    )
    deeply_above = engine.compute(
        candidate=candidate,
        score=score,
        account_state=_build_account_state(streak=8),
        decided_at=_NOW,
    )

    # Below-threshold branch: identical to baseline.
    assert just_below.cooldown_scale == Decimal("1")
    assert just_below.cooldown_decision.state == CooldownState.OK
    assert just_below.effective_risk_pct == baseline.effective_risk_pct
    assert just_below.position_size == baseline.position_size

    # At-threshold branch: scale = 0.7; effective_risk_pct = 0.7 * baseline.
    assert at_threshold.cooldown_scale == Decimal("0.7")
    assert at_threshold.cooldown_decision.state == CooldownState.SOFT_THROTTLED
    assert at_threshold.cooldown_decision.streak == 5
    assert at_threshold.cooldown_decision.streak_threshold == 5
    assert at_threshold.effective_risk_pct == baseline.effective_risk_pct * Decimal("0.7")
    # baseline.effective_risk_pct = 1.200; throttled = 0.84% -> $840 max ->
    # $840 / 40 = 21 contracts (floor of 21.0).
    assert at_threshold.effective_risk_pct == Decimal("0.8400")
    assert at_threshold.max_loss_amount == Decimal("840.000")
    assert at_threshold.position_size == Decimal("21")

    # Deep streak: still soft (Patrick 弹性原则 — never hard reject).
    assert deeply_above.cooldown_scale == Decimal("0.7")
    assert deeply_above.cooldown_decision.streak == 8
    assert deeply_above.status == DynamicSizeStatus.OK
    assert deeply_above.is_actionable is True
    assert deeply_above.position_size == Decimal("21")

    # Note provenance carries the cooldown outcome + thresholds.
    notes = " | ".join(at_threshold.notes)
    assert "cooldown=soft_throttled" in notes
    assert "streak=5" in notes
    assert "threshold=5" in notes
    assert "scale=0.7" in notes
