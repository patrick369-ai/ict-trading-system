"""Unit tests — SizingEngine + DynamicSize (R1, INN-173).

Patrick 弹性原则 lock 2026-05-07:

    DynamicSize formula = score * tier * per_trade_risk
                          * (governor_scale * cooldown_scale * multi_setup_scale)
                          clipped to per_trade_hard_cap_pct.
    position_size = floor(equity * effective_risk_pct / 100 / (sl * point_value)).

These tests cover:
  * happy-path scoring + tier multiplier + 1.5% per-trade default
  * each soft layer triggers independently and composes multiplicatively
  * hard cap clipping
  * confluence FAILED -> CONFLUENCE_FAILED status, position_size=0
  * invalid input (zero equity / sl, missing point_value) -> INVALID_INPUT
  * point_value resolution (account_state override > config default)
  * floor rounding, no over-budget contracts
  * config hot-reload override per call
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from ict_trader.confluence_engine.config import (
    _default_outer_weights,
    _default_timing_inner_weights,
)
from ict_trader.confluence_engine.models import (
    ConfluenceDimension,
    ConfluenceScore,
    ConfluenceScoreOutcome,
    SetupQualityTier,
    TimingContextInnerDimension,
)
from ict_trader.entry_engine.models import TradeCandidate
from ict_trader.market_structure import Direction
from ict_trader.risk_engine.r1_config import (
    CooldownConfig,
    DailyLossGovernorConfig,
    MultiSetupBudgetConfig,
    RiskV1Config,
)
from ict_trader.risk_engine.r1_sizing import (
    DynamicSizeStatus,
    R1AccountState,
    SizingEngine,
)

_NOW = datetime(2026, 5, 7, 13, 30, tzinfo=UTC)


def _config(
    *,
    per_trade_risk_pct: Decimal = Decimal("1.5"),
    per_trade_hard_cap_pct: Decimal = Decimal("3.0"),
    governor: DailyLossGovernorConfig | None = None,
    cooldown: CooldownConfig | None = None,
    multi_setup: MultiSetupBudgetConfig | None = None,
) -> RiskV1Config:
    return RiskV1Config(
        per_trade_risk_pct=per_trade_risk_pct,
        per_trade_hard_cap_pct=per_trade_hard_cap_pct,
        daily_loss_governor=governor or DailyLossGovernorConfig(),
        cooldown=cooldown or CooldownConfig(),
        multi_setup_budget=multi_setup or MultiSetupBudgetConfig(),
    )


def _candidate(
    *,
    symbol: str = "MNQ",
    entry: str = "20800",
    stop: str = "20780",
    tp: str = "20900",
) -> TradeCandidate:
    return TradeCandidate(
        setup_decision_id=uuid4(),
        plan_id=uuid4(),
        symbol=symbol,
        direction=Direction.BULLISH,
        entry_price=Decimal(entry),
        stop_price=Decimal(stop),
        target_prices=[Decimal(tp)],
        created_at=_NOW,
    )


def _score(
    *,
    total_score: Decimal | None = Decimal("0.80"),
    tier: SetupQualityTier = SetupQualityTier.S,
    multiplier: Decimal = Decimal("1.0"),
    outcome: ConfluenceScoreOutcome = ConfluenceScoreOutcome.SUCCESS,
) -> ConfluenceScore:
    return ConfluenceScore(
        snapshot_id=uuid4(),
        engine_version="v0.2",
        total_score=total_score,
        subscores={dim: Decimal("0.5") for dim in ConfluenceDimension},
        weights_used=_default_outer_weights(),
        timing_inner_subscores={dim: Decimal("0.5") for dim in TimingContextInnerDimension},
        timing_inner_weights_used=_default_timing_inner_weights(),
        tier=tier,
        tier_size_multiplier=multiplier,
        outcome=outcome,
        computed_at=_NOW,
    )


def _state(
    *,
    equity: Decimal = Decimal("100000"),
    loss_pct: Decimal = Decimal("0"),
    streak: int = 0,
    concurrent_amount: Decimal = Decimal("0"),
    point_value: Decimal | None = None,
) -> R1AccountState:
    return R1AccountState(
        account_equity=equity,
        daily_loss_pct_realized_abs=loss_pct,
        consecutive_loss_streak=streak,
        current_concurrent_risk_amount=concurrent_amount,
        point_value=point_value,
    )


# ---------------------------------------------------------------------------
# Happy-path formula
# ---------------------------------------------------------------------------


def test_dynamic_size_formula_score_x_tier_x_per_trade_risk() -> None:
    """DoD #1: DynamicSize = score x tier x per_trade_risk (no soft scales active)."""
    cfg = _config()
    engine = SizingEngine(cfg)

    candidate = _candidate(entry="20800", stop="20780")  # MNQ, sl=20pts
    score = _score(total_score=Decimal("0.80"), tier=SetupQualityTier.S, multiplier=Decimal("1.0"))
    state = _state()

    dyn = engine.compute(candidate=candidate, score=score, account_state=state, decided_at=_NOW)
    # effective_risk_pct = 1.5 * 0.80 * 1.0 * 1 * 1 * 1 = 1.20%
    assert dyn.status == DynamicSizeStatus.OK
    assert dyn.confluence_score_factor == Decimal("0.80")
    assert dyn.tier_multiplier == Decimal("1.0")
    assert dyn.governor_scale == Decimal("1")
    assert dyn.cooldown_scale == Decimal("1")
    assert dyn.multi_setup_scale == Decimal("1")
    assert dyn.effective_risk_pct == Decimal("1.200")
    # max_loss = 100000 * 1.2 / 100 = 1200; sl_dollar = 20 * 2 = 40; raw=30; floor=30
    assert dyn.max_loss_amount == Decimal("1200.000")
    assert dyn.position_size == Decimal("30")


def test_dynamic_size_tier_b_shrinks_size() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)

    score = _score(total_score=Decimal("0.50"), tier=SetupQualityTier.B, multiplier=Decimal("0.4"))
    dyn = engine.compute(
        candidate=_candidate(),
        score=score,
        account_state=_state(),
        decided_at=_NOW,
    )
    # 1.5 * 0.50 * 0.4 = 0.30%
    assert dyn.effective_risk_pct == Decimal("0.300")
    # max_loss=300; sl_dollar=40; raw=7.5; floor=7
    assert dyn.position_size == Decimal("7")


def test_dynamic_size_reject_tier_collapses_to_zero() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)

    score = _score(
        total_score=Decimal("0.10"),
        tier=SetupQualityTier.REJECT,
        multiplier=Decimal("0"),
    )
    dyn = engine.compute(
        candidate=_candidate(),
        score=score,
        account_state=_state(),
        decided_at=_NOW,
    )
    # Multiplier=0 forces zero size while remaining status=OK
    assert dyn.status == DynamicSizeStatus.OK
    assert dyn.position_size == Decimal("0")
    assert not dyn.is_actionable


# ---------------------------------------------------------------------------
# DoD #2: daily_loss soft cap (>= 5% -> size * 0.5)
# ---------------------------------------------------------------------------


def test_governor_soft_cap_halves_size_at_5pct_loss() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)

    score = _score(total_score=Decimal("0.80"), tier=SetupQualityTier.S, multiplier=Decimal("1.0"))
    dyn_baseline = engine.compute(
        candidate=_candidate(),
        score=score,
        account_state=_state(),
        decided_at=_NOW,
    )

    state_throttled = _state(loss_pct=Decimal("5.0"))
    dyn_throttled = engine.compute(
        candidate=_candidate(),
        score=score,
        account_state=state_throttled,
        decided_at=_NOW,
    )
    assert dyn_throttled.governor_scale == Decimal("0.5")
    assert dyn_throttled.effective_risk_pct == dyn_baseline.effective_risk_pct / 2
    assert dyn_throttled.position_size <= dyn_baseline.position_size / 2 + Decimal("1")
    assert dyn_throttled.position_size >= dyn_baseline.position_size // 2 - Decimal("1")


def test_governor_below_5pct_does_not_throttle() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    dyn = engine.compute(
        candidate=_candidate(),
        score=_score(),
        account_state=_state(loss_pct=Decimal("4.99")),
        decided_at=_NOW,
    )
    assert dyn.governor_scale == Decimal("1")


# ---------------------------------------------------------------------------
# DoD #3: cooldown soft cap (>= 5 streak -> size * 0.7)
# ---------------------------------------------------------------------------


def test_cooldown_soft_cap_scales_size_at_streak_5() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)

    score = _score()
    dyn_baseline = engine.compute(
        candidate=_candidate(),
        score=score,
        account_state=_state(),
        decided_at=_NOW,
    )

    dyn_throttled = engine.compute(
        candidate=_candidate(),
        score=score,
        account_state=_state(streak=5),
        decided_at=_NOW,
    )
    assert dyn_throttled.cooldown_scale == Decimal("0.7")
    expected = dyn_baseline.effective_risk_pct * Decimal("0.7")
    assert dyn_throttled.effective_risk_pct == expected


def test_cooldown_below_5_does_not_throttle() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    dyn = engine.compute(
        candidate=_candidate(),
        score=_score(),
        account_state=_state(streak=4),
        decided_at=_NOW,
    )
    assert dyn.cooldown_scale == Decimal("1")


# ---------------------------------------------------------------------------
# Composition: governor + cooldown + multi-setup all multiply
# ---------------------------------------------------------------------------


def test_all_three_soft_layers_compose_multiplicatively() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)

    # Force multi_setup throttle: at 100k account, current_concurrent_amount
    # of 7000 plus 1.5% (1500) = 8500, which is 8.5% > 8% ceiling.
    state = _state(
        loss_pct=Decimal("5.0"),
        streak=5,
        concurrent_amount=Decimal("7000"),
    )
    dyn = engine.compute(
        candidate=_candidate(),
        score=_score(),
        account_state=state,
        decided_at=_NOW,
    )
    assert dyn.governor_scale == Decimal("0.5")
    assert dyn.cooldown_scale == Decimal("0.7")
    assert dyn.multi_setup_scale == Decimal("0.5")
    # 1.5 * 0.8 * 1.0 * 0.5 * 0.7 * 0.5 = 0.21%
    assert dyn.effective_risk_pct == Decimal("0.2100")


def test_multi_setup_throttle_alone() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    state = _state(concurrent_amount=Decimal("7000"))
    dyn = engine.compute(
        candidate=_candidate(),
        score=_score(),
        account_state=state,
        decided_at=_NOW,
    )
    assert dyn.multi_setup_scale == Decimal("0.5")
    assert dyn.governor_scale == Decimal("1")
    assert dyn.cooldown_scale == Decimal("1")


# ---------------------------------------------------------------------------
# Hard cap clipping (the only hard line in this layer)
# ---------------------------------------------------------------------------


def test_hard_cap_clips_high_score_x_tier_x_per_trade() -> None:
    cfg = _config(per_trade_risk_pct=Decimal("4.0"), per_trade_hard_cap_pct=Decimal("3.0"))
    engine = SizingEngine(cfg)
    score = _score(total_score=Decimal("1.0"), tier=SetupQualityTier.S, multiplier=Decimal("1.0"))
    dyn = engine.compute(
        candidate=_candidate(),
        score=score,
        account_state=_state(),
        decided_at=_NOW,
    )
    # 4.0 * 1.0 * 1.0 = 4.0 -> clipped to 3.0
    assert dyn.pre_cap_effective_risk_pct == Decimal("4.000")
    assert dyn.effective_risk_pct == Decimal("3.0")
    assert dyn.hard_cap_clipped is True


def test_hard_cap_no_clip_when_below_ceiling() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    dyn = engine.compute(
        candidate=_candidate(),
        score=_score(),
        account_state=_state(),
        decided_at=_NOW,
    )
    assert dyn.hard_cap_clipped is False
    assert dyn.effective_risk_pct == dyn.pre_cap_effective_risk_pct


# ---------------------------------------------------------------------------
# Failed confluence -> CONFLUENCE_FAILED status
# ---------------------------------------------------------------------------


def test_failed_confluence_outcome_collapses_to_zero() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    # FAILED outcome requires degraded dims and total_score=None per validator.
    subscores: dict[ConfluenceDimension, Decimal | None] = {
        dim: Decimal("0.5") for dim in ConfluenceDimension
    }
    failed_dims = list(ConfluenceDimension)[:4]
    for dim in failed_dims:
        subscores[dim] = None
    score = ConfluenceScore(
        snapshot_id=uuid4(),
        engine_version="v0.2",
        total_score=None,
        subscores=subscores,
        weights_used=_default_outer_weights(),
        timing_inner_subscores={dim: Decimal("0.5") for dim in TimingContextInnerDimension},
        timing_inner_weights_used=_default_timing_inner_weights(),
        tier=SetupQualityTier.REJECT,
        tier_size_multiplier=Decimal("0"),
        degraded_dimensions=failed_dims,
        outcome=ConfluenceScoreOutcome.FAILED,
        computed_at=_NOW,
    )
    dyn = engine.compute(
        candidate=_candidate(),
        score=score,
        account_state=_state(),
        decided_at=_NOW,
    )
    assert dyn.status == DynamicSizeStatus.CONFLUENCE_FAILED
    assert dyn.position_size == Decimal("0")
    assert dyn.effective_risk_pct == Decimal("0")
    assert any("confluence_failed" in n for n in dyn.notes)


# ---------------------------------------------------------------------------
# Invalid input -> INVALID_INPUT status
# ---------------------------------------------------------------------------


def test_invalid_account_state_zero_equity_raises_at_construction() -> None:
    with pytest.raises(ValueError, match="account_equity"):
        _state(equity=Decimal("0"))


def test_invalid_input_unknown_symbol_no_point_value() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    candidate = _candidate(symbol="UNKNOWN")
    dyn = engine.compute(
        candidate=candidate,
        score=_score(),
        account_state=_state(),  # no override
        decided_at=_NOW,
    )
    assert dyn.status == DynamicSizeStatus.INVALID_INPUT
    assert dyn.position_size == Decimal("0")
    assert any("point_value" in n for n in dyn.notes)


def test_invalid_input_naive_decided_at_raises() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    naive = datetime(2026, 5, 7, 13, 30)
    with pytest.raises(ValueError, match="timezone-aware"):
        engine.compute(
            candidate=_candidate(),
            score=_score(),
            account_state=_state(),
            decided_at=naive,
        )


# ---------------------------------------------------------------------------
# Point value resolution
# ---------------------------------------------------------------------------


def test_point_value_state_override_takes_precedence_over_config() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    # override caller-side: NQ at $20/pt instead of MNQ default $2
    candidate = _candidate(symbol="MNQ", entry="20800", stop="20780")
    state = _state(point_value=Decimal("20"))
    dyn = engine.compute(
        candidate=candidate,
        score=_score(total_score=Decimal("0.8"), multiplier=Decimal("1.0")),
        account_state=state,
        decided_at=_NOW,
    )
    assert dyn.point_value == Decimal("20")
    # max_loss = 100000 * 1.2/100 = 1200; sl_dollar = 20 * 20 = 400; raw=3; floor=3
    assert dyn.position_size == Decimal("3")


def test_point_value_falls_back_to_config_default_for_known_symbol() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    candidate = _candidate(symbol="NQ", entry="20800", stop="20780")
    dyn = engine.compute(
        candidate=candidate,
        score=_score(total_score=Decimal("0.8"), multiplier=Decimal("1.0")),
        account_state=_state(),
        decided_at=_NOW,
    )
    assert dyn.point_value == Decimal("20.0")
    # 100000 * 1.2/100 = 1200; 20 * 20 = 400; raw=3; floor=3
    assert dyn.position_size == Decimal("3")


# ---------------------------------------------------------------------------
# Floor rounding never exceeds budget
# ---------------------------------------------------------------------------


def test_position_size_floor_never_exceeds_max_loss() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    # Construct so raw_size has fractional part
    candidate = _candidate(entry="20800.5", stop="20780.5")  # sl = 20 pts
    dyn = engine.compute(
        candidate=candidate,
        score=_score(total_score=Decimal("0.55"), multiplier=Decimal("0.4")),
        account_state=_state(),
        decided_at=_NOW,
    )
    actual_risk_dollars = dyn.position_size * dyn.sl_dollar_per_contract
    assert actual_risk_dollars <= dyn.max_loss_amount


def test_position_size_floors_to_zero_when_budget_too_small() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    # 1k account, score 0.5 * tier 0.2 * 1.5% = 0.0015% -> $0.015 max loss
    state = _state(equity=Decimal("1000"))
    candidate = _candidate(entry="20800", stop="20700")  # 100 pts
    dyn = engine.compute(
        candidate=candidate,
        score=_score(total_score=Decimal("0.5"), multiplier=Decimal("0.2")),
        account_state=state,
        decided_at=_NOW,
    )
    assert dyn.status == DynamicSizeStatus.OK
    assert dyn.position_size == Decimal("0")
    assert not dyn.is_actionable


# ---------------------------------------------------------------------------
# Hot-reload override (compute(..., config=...) takes the new snapshot)
# ---------------------------------------------------------------------------


def test_compute_accepts_per_call_config_override() -> None:
    cfg_initial = _config()
    cfg_updated = _config(per_trade_risk_pct=Decimal("2.0"))
    engine = SizingEngine(cfg_initial)

    candidate = _candidate()
    score = _score(total_score=Decimal("0.80"), multiplier=Decimal("1.0"))

    dyn1 = engine.compute(
        candidate=candidate,
        score=score,
        account_state=_state(),
        decided_at=_NOW,
    )
    dyn2 = engine.compute(
        candidate=candidate,
        score=score,
        account_state=_state(),
        decided_at=_NOW,
        config=cfg_updated,
    )
    # 1.5 -> 2.0 per_trade_risk_pct
    assert dyn1.base_risk_pct == Decimal("1.5")
    assert dyn2.base_risk_pct == Decimal("2.0")
    assert dyn2.effective_risk_pct == dyn1.effective_risk_pct * Decimal("2.0") / Decimal("1.5")


def test_dynamic_size_notes_carry_factor_provenance() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    dyn = engine.compute(
        candidate=_candidate(),
        score=_score(total_score=Decimal("0.55")),
        account_state=_state(loss_pct=Decimal("5.0"), streak=5),
        decided_at=_NOW,
    )
    joined = " | ".join(dyn.notes)
    assert "risk_v1_config_version=v1.0" in joined
    assert "per_trade_risk_pct=1.5" in joined
    assert "confluence_total_score=0.55" in joined
    assert "soft_throttled" in joined  # at least one of governor / cooldown
    assert "effective_risk_pct=" in joined


def test_dynamic_size_immutable_after_construction() -> None:
    cfg = _config()
    engine = SizingEngine(cfg)
    dyn = engine.compute(
        candidate=_candidate(),
        score=_score(),
        account_state=_state(),
        decided_at=_NOW,
    )
    with pytest.raises((AttributeError, TypeError)):
        dyn.position_size = Decimal("999")  # type: ignore[misc]
