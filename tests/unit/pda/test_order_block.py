"""OrderBlock unit tests — mapped to docs/design/order_block.md v2 §4 edges.

Per Decision #23 + #25 + conflicts #019-r1 / #022 lock — OB formation =
opposing-close cluster + close-through cluster_last.open displacement.
Sweep is recorded as quality flag (``swept_liquidity_before``) per #019-r1
修订, NOT a formation_type discriminator.

All shape / displacement-size / location / killzone judgements are quality
flags (Decision #21), never rejection. Phase 3 emits ``formation_type=UNCLASSIFIED``
— Phase 4 MSS detector backfills REVERSAL/CONTINUATION.

State machine v2: ACTIVE / TESTED / VALIDATED / BROKEN (MITIGATED 删除,Decision
#25 整改 3 — 避免 stop hunt 误判;真正消化判定移到 Phase 5/6 用 state+age)。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    DisplacementConfig,
    FVGDirection,
    IllegalOBTransitionError,
    OBFormationType,
    OBState,
    OrderBlock,
    OrderBlockConfig,
    OrderBlockDetector,
    PDAInputError,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_T0 = datetime(2026, 4, 26, 13, 0, tzinfo=UTC)


def _bar(
    minute: int,
    o: str,
    h: str,
    low: str,
    c: str,
    v: str = "10",
    tf: Timeframe = Timeframe.M1,
    symbol: str = "MNQ",
) -> Candle:
    return Candle(
        symbol=symbol,
        timeframe=tf,
        ts_utc=_T0 + timedelta(minutes=minute),
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low),
        close=Decimal(c),
        volume=Decimal(v),
    )


def _det(cfg: OrderBlockConfig | None = None) -> OrderBlockDetector:
    return OrderBlockDetector(config=cfg)


# ---------------------------------------------------------------------------
# Cluster identification (8 tests)
# ---------------------------------------------------------------------------


def test_t1_single_k_bullish_continuation_ob() -> None:
    """Single down-close followed by displacement → bullish continuation_ob."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "99"),  # down-close, cluster
        _bar(2, "99", "106", "99", "105"),  # displacement: close 105 > 100 (cluster_last.open)
        _bar(3, "105", "108", "104", "107"),
    ]
    obs = _det().scan_closed_bars(bars)
    assert len(obs) == 1
    ob = obs[0]
    assert ob.direction == FVGDirection.BULLISH
    assert ob.cluster_size == 1
    assert ob.cluster_last_open == Decimal("100")
    assert ob.high == Decimal("101")
    assert ob.low == Decimal("99")
    # v2 (#019-r1): formation_type 默认 UNCLASSIFIED,Phase 4 MSS detector 回填
    assert ob.formation_type == OBFormationType.UNCLASSIFIED
    # No swing low sweep present in this minimal series → swept_liquidity_before=False
    assert ob.swept_liquidity_before is False


def test_t2_single_k_bearish_continuation_ob() -> None:
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "101"),  # up-close cluster
        _bar(2, "101", "101", "94", "95"),  # displacement: close 95 < 100
        _bar(3, "95", "96", "92", "93"),
    ]
    obs = _det().scan_closed_bars(bars)
    assert len(obs) == 1
    ob = obs[0]
    assert ob.direction == FVGDirection.BEARISH
    assert ob.cluster_last_open == Decimal("100")


def test_t3_three_k_cluster() -> None:
    """Three consecutive down-close → bullish cluster size 3."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "98", "99"),  # down 1
        _bar(2, "99", "100", "97", "98"),  # down 2
        _bar(3, "98", "99", "96", "97"),  # down 3
        _bar(4, "97", "104", "97", "103"),  # displacement: close 103 > 98 (cluster_last open)
    ]
    obs = _det().scan_closed_bars(bars)
    assert len(obs) == 1
    ob = obs[0]
    assert ob.cluster_size == 3
    assert ob.cluster_last_open == Decimal("98")  # last cluster bar open
    assert ob.high == Decimal("101")  # max of cluster
    assert ob.low == Decimal("96")


def test_t4_cluster_truncated_by_same_color() -> None:
    """Same-color close in middle truncates cluster to bars after it."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "98", "99"),  # down
        _bar(2, "99", "101", "98", "100"),  # up — breaks cluster (no opposing)
        _bar(3, "100", "101", "98", "99"),  # down (cluster restart, only this one)
        _bar(4, "99", "104", "99", "103"),  # displacement
    ]
    obs = _det().scan_closed_bars(bars)
    assert len(obs) == 1
    assert obs[0].cluster_size == 1  # only bar 3
    assert obs[0].cluster_last_open == Decimal("100")


def test_t5_cluster_truncated_by_doji() -> None:
    """Doji (close == open) in cluster path truncates per Decision #21."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "99"),  # down
        _bar(2, "99", "101", "98", "99"),  # doji
        _bar(3, "99", "100", "98", "98"),  # down (after doji)
        _bar(4, "98", "104", "98", "103"),  # displacement
    ]
    obs = _det().scan_closed_bars(bars)
    assert len(obs) == 1
    assert obs[0].cluster_size == 1  # doji breaks


def test_t6_cluster_max_size_caps() -> None:
    """cluster_max_size=2 caps a 5-bar down-close run to 2 bars."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "98", "99"),
        _bar(2, "99", "100", "97", "98"),
        _bar(3, "98", "99", "96", "97"),
        _bar(4, "97", "98", "95", "96"),
        _bar(5, "96", "97", "94", "95"),  # 5 down bars
        _bar(6, "95", "104", "95", "103"),  # displacement
    ]
    cfg = OrderBlockConfig(cluster_max_size=2)
    obs = _det(cfg).scan_closed_bars(bars)
    assert len(obs) == 1
    assert obs[0].cluster_size == 2


def test_t7_no_opposing_candle_before_displacement() -> None:
    """Up-close then up-close → no bullish OB (no down cluster)."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "102", "99", "101"),  # up
        _bar(2, "101", "106", "100", "105"),  # up + close > 100 (prev open) → bull candidate
    ]
    # Cluster lookup needs opposing-close at i-1; bar 1 is up-close, so no cluster.
    obs = _det().scan_closed_bars(bars)
    assert obs == []


def test_t8_cluster_at_window_start() -> None:
    """Cluster touching the data window's first bar still emits."""
    bars = [
        _bar(0, "100", "101", "99", "99"),  # cluster bar (down)
        _bar(1, "99", "104", "99", "103"),  # displacement
    ]
    obs = _det().scan_closed_bars(bars)
    assert len(obs) == 1
    assert obs[0].cluster_first_ts == bars[0].ts_utc


# ---------------------------------------------------------------------------
# Displacement integration (5 tests)
# ---------------------------------------------------------------------------


def test_t9_no_displacement_no_ob() -> None:
    """Cluster present but next bar's close not past cluster_last.open."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "98", "99"),  # cluster
        _bar(2, "99", "100", "98", "99.5"),  # close 99.5 < 100, no displacement
    ]
    obs = _det().scan_closed_bars(bars)
    assert obs == []


def test_t10_displacement_strict_gt() -> None:
    """close == cluster_last.open exactly → not displacement (strict >)."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "99"),  # cluster, open=100
        _bar(2, "99", "100", "98", "100"),  # close == 100, not >
    ]
    obs = _det().scan_closed_bars(bars)
    assert obs == []


def test_t11_displacement_id_links() -> None:
    """OB.displacement_id is a real UUID linking to the Displacement event."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "99"),
        _bar(2, "99", "106", "99", "105"),
    ]
    obs = _det().scan_closed_bars(bars)
    assert len(obs) == 1
    assert obs[0].displacement_id is not None
    assert obs[0].displacement_bar_close == Decimal("105")


def test_t12_displacement_validation_does_not_block_emit() -> None:
    """OB emits even if displacement state ends up DETECTED (window short)."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "99"),
        _bar(2, "99", "106", "99", "105"),  # last bar, no follow-through to validate
    ]
    obs = _det().scan_closed_bars(bars)
    assert len(obs) == 1
    # Decision #21: shape / disp size flags are quality, not gates.
    # OB still emits regardless of displacement state.


def test_t13_displacement_size_does_not_filter() -> None:
    """Tiny displacement (close 0.25 over anchor) still emits OB —
    Decision #21 forbids size thresholds in identification."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "99"),  # cluster open=100
        _bar(2, "99", "101", "98", "100.25"),  # close 100.25 > 100 (just barely)
    ]
    obs = _det().scan_closed_bars(bars)
    assert len(obs) == 1


# ---------------------------------------------------------------------------
# Sweep detection — reversal vs continuation (5 tests)
# ---------------------------------------------------------------------------


def test_t14_bullish_ob_with_swing_low_sweep_marks_quality_flag() -> None:
    """Swing low at bar 2 (low=95), bar 4 sweeps it (low=94), cluster forms at
    bar 6, displacement bar 7 → bullish OB with swept_liquidity_before=True.

    v2 (#019-r1): sweep no longer drives formation_type. Phase 3 emits
    UNCLASSIFIED;sweep is recorded as quality flag.

    Multiple OBs may emit in this realistic sequence (the down-move that
    creates the sweep can itself form a bearish OB) — assert on the bullish one.
    """
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "97", "98"),
        _bar(2, "98", "99", "95", "96"),  # swing low at idx 2 (low=95)
        _bar(3, "96", "98", "95.5", "97"),
        _bar(4, "97", "98", "94", "95"),  # sweep: low 94 < 95 (pivot)
        _bar(5, "95", "98", "94.5", "97"),
        _bar(6, "97", "98", "96", "96"),  # cluster (down close)
        _bar(7, "96", "104", "96", "103"),  # displacement
    ]
    obs = _det().scan_closed_bars(bars)
    bullish = [o for o in obs if o.direction == FVGDirection.BULLISH]
    assert len(bullish) == 1
    ob = bullish[0]
    # v2: formation_type always UNCLASSIFIED in Phase 3 (Phase 4 MSS backfills)
    assert ob.formation_type == OBFormationType.UNCLASSIFIED
    # sweep recorded as quality flag (validator enforces tri-field consistency)
    assert ob.swept_liquidity_before is True
    assert ob.sweep_swing_price == Decimal("95")
    assert ob.sweep_ts is not None


def test_t15_bullish_ob_no_sweep_clears_sweep_fields() -> None:
    """No swing low present in lookback → swept_liquidity_before=False + paired
    fields None (validator-enforced).

    v2 (#019-r1): formation_type still UNCLASSIFIED; lack of sweep is reflected
    in quality flag, not classification.
    """
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "99"),
        _bar(2, "99", "104", "99", "103"),
    ]
    obs = _det().scan_closed_bars(bars)
    assert len(obs) == 1
    assert obs[0].formation_type == OBFormationType.UNCLASSIFIED
    assert obs[0].swept_liquidity_before is False
    assert obs[0].sweep_ts is None
    assert obs[0].sweep_swing_price is None


def test_t16_bearish_ob_with_swing_high_sweep_marks_quality_flag() -> None:
    """Bearish OB with swing-high sweep above the cluster — quality flag set.

    v2 (#019-r1): formation_type stays UNCLASSIFIED; sweep recorded as flag.
    """
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "103", "99", "102"),
        _bar(2, "102", "105", "101", "104"),  # swing high at idx 2 (high=105)
        _bar(3, "104", "104.5", "102", "103"),
        _bar(4, "103", "106", "102", "105"),  # sweep: high 106 > 105
        _bar(5, "105", "105.5", "103", "104"),
        _bar(6, "104", "105", "103", "105"),  # cluster (up close)
        _bar(7, "105", "105", "94", "95"),  # displacement: close 95 < 104
    ]
    obs = _det().scan_closed_bars(bars)
    bearish_swept = [
        o for o in obs if o.direction == FVGDirection.BEARISH and o.swept_liquidity_before is True
    ]
    assert len(bearish_swept) >= 1
    assert bearish_swept[0].formation_type == OBFormationType.UNCLASSIFIED


def test_t17_sweep_lookback_bound() -> None:
    """Sweep lookback=3 → swing too far back is missed → swept_liquidity_before=False."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "97", "98"),
        _bar(2, "98", "99", "95", "96"),  # swing low far back
        _bar(3, "96", "98", "95.5", "97"),
        _bar(4, "97", "98", "94", "95"),  # sweep but far back
        # 8 bars between sweep (idx 4) and cluster (idx 12+) — exceeds lookback=3
        _bar(5, "95", "98", "94.5", "97"),
        _bar(6, "97", "99", "96", "98"),
        _bar(7, "98", "100", "97", "99"),
        _bar(8, "99", "100", "98", "99"),
        _bar(9, "99", "101", "98", "100"),
        _bar(10, "100", "101", "99", "100"),
        _bar(11, "100", "101", "99", "100"),
        _bar(12, "100", "101", "99", "99"),  # cluster
        _bar(13, "99", "104", "99", "103"),  # displacement
    ]
    cfg = OrderBlockConfig(sweep_lookback_bars=3)
    obs = _det(cfg).scan_closed_bars(bars)
    # Find the OB whose cluster matches bars[12] (the target cluster)
    target = [o for o in obs if o.cluster_first_ts == bars[12].ts_utc]
    assert len(target) == 1
    assert target[0].formation_type == OBFormationType.UNCLASSIFIED
    assert target[0].swept_liquidity_before is False


def test_t18_swept_liquidity_before_recorded_with_swing_metadata() -> None:
    """swept_liquidity_before=True latches the swept swing's ts/price for
    Phase 5/6 confluence calculations (e.g. distance OB→swept swing)."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "97", "98"),
        _bar(2, "98", "99", "95", "96"),  # pivot low at 95
        _bar(3, "96", "98", "95.5", "97"),
        _bar(4, "97", "98", "94", "95"),  # sweep
        _bar(5, "95", "98", "94.5", "97"),
        _bar(6, "97", "98", "96", "96"),  # cluster, low=96
        _bar(7, "96", "104", "96", "103"),
    ]
    obs = _det().scan_closed_bars(bars)
    # Filter on swept_liquidity_before instead of formation_type (v2 #019-r1)
    bullish_swept = [
        o for o in obs if o.direction == FVGDirection.BULLISH and o.swept_liquidity_before is True
    ]
    assert len(bullish_swept) == 1
    ob = bullish_swept[0]
    assert ob.sweep_swing_price == Decimal("95")
    assert ob.sweep_ts is not None
    # validator guarantees these tri-fields agree (T32 covers the contract)


# ---------------------------------------------------------------------------
# State machine (8 tests)
# ---------------------------------------------------------------------------


def _bullish_ob_seed() -> list[Candle]:
    """Common seed: cluster at bar 1, displacement at bar 2."""
    return [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "99"),  # cluster low=99 high=101
        _bar(2, "99", "106", "99", "105"),  # displacement, OB.high=101 OB.low=99
    ]


def test_t19_state_active_when_no_retest() -> None:
    bars = [
        *_bullish_ob_seed(),
        _bar(3, "105", "108", "104", "107"),  # never returns to OB
        _bar(4, "107", "110", "106", "109"),
    ]
    obs = _det().scan_closed_bars(bars)
    assert obs[0].state == OBState.ACTIVE


def test_t20_state_active_to_tested() -> None:
    bars = [
        *_bullish_ob_seed(),
        _bar(3, "105", "106", "100", "102"),  # bar.low=100 enters [99,101]
    ]
    obs = _det().scan_closed_bars(bars)
    assert obs[0].state == OBState.TESTED


def test_t20b_stop_hunt_through_ob_marks_quality_flag_not_state() -> None:
    """v2 (整改 3): bar wicks below OB.low but body closes back inside →
    stays TESTED + ``had_stop_hunt_through_ob=True`` quality flag.

    Previously (v1) this scenario marked MITIGATED, mis-classifying ICT stop
    hunts as "OB consumed". v2 keeps state at TESTED and surfaces the wick
    incident as a flag (monotonic — never reset).
    """
    bars = [
        *_bullish_ob_seed(),
        # bar.low=98 < OB.low=99 BUT bar.close=100 >= OB.low=99 (close stayed above floor)
        _bar(3, "105", "106", "98", "100"),
    ]
    obs = _det().scan_closed_bars(bars)
    assert obs[0].state == OBState.TESTED
    assert obs[0].had_stop_hunt_through_ob is True


def test_t22_state_tested_to_validated() -> None:
    """TESTED + bar.close >= cluster_last_open + size*0.5 → VALIDATED."""
    # OB.size = 101 - 99 = 2; anchor = 100; threshold = 100 + 2*0.5 = 101
    bars = [
        *_bullish_ob_seed(),
        _bar(3, "105", "106", "100.5", "102"),  # tested (low 100.5)
        _bar(4, "102", "104", "101.5", "103"),  # close 103 >= 101 → validated
    ]
    obs = _det().scan_closed_bars(bars)
    assert obs[0].state == OBState.VALIDATED


def test_t23_state_active_to_broken() -> None:
    bars = [
        *_bullish_ob_seed(),
        _bar(3, "105", "105", "98", "97"),  # close 97 < OB.low 99
    ]
    obs = _det().scan_closed_bars(bars)
    assert obs[0].state == OBState.BROKEN


def test_t24_state_machine_terminal_no_further_change() -> None:
    """v2: once VALIDATED/BROKEN, no further state change (terminal).

    Previously (v1) this also covered MITIGATED terminal — that state is
    deleted in v2 (整改 3). Now we exercise VALIDATED terminal: a bar that
    would be BROKEN after VALIDATED is already reached has no effect.
    """
    # OB.size = 101 - 99 = 2; anchor = 100; threshold = 100 + 2*0.5 = 101.
    bars = [
        *_bullish_ob_seed(),
        _bar(3, "105", "106", "100.5", "102"),  # TESTED (low 100.5 inside)
        _bar(4, "102", "104", "101.5", "103"),  # close 103 ≥ 101 → VALIDATED
        _bar(5, "103", "104", "95", "94"),  # would BROKEN, but VALIDATED is terminal
    ]
    obs = _det().scan_closed_bars(bars)
    assert obs[0].state == OBState.VALIDATED
    # scan_closed_bars early-breaks on terminal state; bar 5 never advances state.


def test_t25_illegal_transition_validated_to_active() -> None:
    """Direct OrderBlock.transition called with backward step raises."""
    ob = OrderBlock(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        direction=FVGDirection.BULLISH,
        formation_type=OBFormationType.UNCLASSIFIED,  # v2 default
        cluster_first_ts=_T0,
        cluster_last_ts=_T0,
        cluster_size=1,
        high=Decimal("101"),
        low=Decimal("99"),
        cluster_last_open=Decimal("100"),
        displacement_id=ob_dummy_uuid(),
        displacement_bar_ts=_T0 + timedelta(minutes=1),
        displacement_bar_close=Decimal("105"),
        state=OBState.VALIDATED,
        state_history=[(OBState.VALIDATED, _T0)],
    )
    with pytest.raises(IllegalOBTransitionError):
        ob.transition(OBState.TESTED, _T0 + timedelta(minutes=2))


def test_t26_state_history_records_transitions() -> None:
    bars = [
        *_bullish_ob_seed(),
        _bar(3, "105", "106", "100", "102"),  # TESTED
    ]
    obs = _det().scan_closed_bars(bars)
    ob = obs[0]
    states_in_history = [s for s, _ in ob.state_history]
    assert OBState.ACTIVE in states_in_history
    assert OBState.TESTED in states_in_history


# ---------------------------------------------------------------------------
# Integration with DisplacementDetector (2 tests)
# ---------------------------------------------------------------------------


def test_t27_ob_uses_displacement_detector_anchor_correctly() -> None:
    """Cluster_last_open is the anchor; displacement check passes when close > it."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "99"),  # cluster open=100 (anchor)
        _bar(2, "99", "101", "99", "100.5"),  # close 100.5 > 100 ✓
    ]
    obs = _det().scan_closed_bars(bars)
    assert len(obs) == 1
    assert obs[0].cluster_last_open == Decimal("100")


def test_t28_displacement_config_propagates() -> None:
    """Custom DisplacementConfig is honored by OB detector."""
    cfg = OrderBlockConfig()
    disp_cfg = DisplacementConfig(
        validation_lookahead=5,
        validation_min_continuation_pct=Decimal("0.1"),
    )
    det = OrderBlockDetector(config=cfg, displacement_config=disp_cfg)
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "99"),
        _bar(2, "99", "106", "99", "105"),
    ]
    obs = det.scan_closed_bars(bars)
    assert len(obs) == 1


# ---------------------------------------------------------------------------
# Input invariants (2 tests)
# ---------------------------------------------------------------------------


def test_t29_empty_bars_returns_empty() -> None:
    assert _det().scan_closed_bars([]) == []


def test_t30_mixed_symbols_raises() -> None:
    bars = [
        _bar(0, "100", "101", "99", "100", symbol="MNQ"),
        _bar(1, "100", "101", "99", "99", symbol="ES"),
        _bar(2, "99", "106", "99", "105", symbol="MNQ"),
    ]
    with pytest.raises(PDAInputError):
        _det().scan_closed_bars(bars)


# ---------------------------------------------------------------------------
# v2 quality flags + validator (Decision #25 整改 2 / 4 — T31, T32)
# ---------------------------------------------------------------------------


def test_t31_cluster_truncated_at_data_start_quality_flag() -> None:
    """v2 (整改 2): cluster walk-back reaches bars[0] without natural break →
    ``cluster_truncated_at_data_start=True`` quality flag set on emitted OB.

    Downstream consumers (Phase 5/6) know the cluster might have been longer
    if more historical bars were available — a soft confidence signal.
    """
    bars = [
        # bar 0 IS the cluster start (no prior context to walk back into)
        _bar(0, "100", "101", "99", "99"),  # cluster bar 1 (down close)
        _bar(1, "99", "100", "98", "98"),  # cluster bar 2 (down close)
        _bar(2, "98", "104", "98", "103"),  # displacement: close 103 > 99 (cluster_last open)
    ]
    obs = _det().scan_closed_bars(bars)
    assert len(obs) == 1
    assert obs[0].cluster_size == 2
    assert obs[0].cluster_truncated_at_data_start is True


def _make_ob(
    *,
    swept_liquidity_before: bool = False,
    sweep_ts: datetime | None = None,
    sweep_swing_price: Decimal | None = None,
) -> OrderBlock:
    """T32 helper: construct a minimal valid OrderBlock with optional sweep
    fields, exercising the model_validator without polluting type-strictness.
    """
    return OrderBlock(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        direction=FVGDirection.BULLISH,
        formation_type=OBFormationType.UNCLASSIFIED,
        cluster_first_ts=_T0,
        cluster_last_ts=_T0,
        cluster_size=1,
        high=Decimal("101"),
        low=Decimal("99"),
        cluster_last_open=Decimal("100"),
        displacement_id=ob_dummy_uuid(),
        displacement_bar_ts=_T0 + timedelta(minutes=1),
        displacement_bar_close=Decimal("105"),
        swept_liquidity_before=swept_liquidity_before,
        sweep_ts=sweep_ts,
        sweep_swing_price=sweep_swing_price,
    )


def test_t32_pydantic_validator_enforces_sweep_field_consistency() -> None:
    """v2 (整改 4): ``swept_liquidity_before`` must agree with
    ``sweep_ts`` / ``sweep_swing_price``. Prevents ambiguous OB schemas
    where downstream cannot tell "no sweep" from "sweep but data missing".
    """
    # Case 1: swept=True but sweep_ts=None → ValidationError
    with pytest.raises(ValidationError, match="swept_liquidity_before=True requires"):
        _make_ob(swept_liquidity_before=True)

    # Case 2: swept=False but sweep_ts has value → ValidationError
    with pytest.raises(ValidationError, match="swept_liquidity_before=False forbids"):
        _make_ob(swept_liquidity_before=False, sweep_ts=_T0, sweep_swing_price=Decimal("95"))

    # Case 3: paired correctly — both set
    ob_with_sweep = _make_ob(
        swept_liquidity_before=True,
        sweep_ts=_T0,
        sweep_swing_price=Decimal("95"),
    )
    assert ob_with_sweep.swept_liquidity_before is True
    assert ob_with_sweep.sweep_ts == _T0
    assert ob_with_sweep.sweep_swing_price == Decimal("95")

    # Case 4: paired correctly — neither set (Phase 3 default for no-sweep OB)
    ob_no_sweep = _make_ob()
    assert ob_no_sweep.swept_liquidity_before is False
    assert ob_no_sweep.sweep_ts is None
    assert ob_no_sweep.sweep_swing_price is None


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def ob_dummy_uuid() -> UUID:
    from uuid import uuid4

    return uuid4()
