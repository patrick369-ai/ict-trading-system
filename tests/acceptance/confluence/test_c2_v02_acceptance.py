"""INN-177 — ConfluenceEngine v0.2 acceptance scenarios (Q1 C2).

Replay-driven 5-scenario gate per the issue dispatch:

1. ``test_s_tier_setup_full_size_pass`` — high-confluence setup classifies
   as ``SetupQualityTier.S`` with ``tier_size_multiplier=Decimal("1.0")``;
   total_score ≥ 0.75 (per spec §2B.1 / §4A.8).
2. ``test_c_tier_setup_soft_pass`` — marginal setup classifies as ``C``
   with multiplier ``0.2`` (soft pass; ``0.30 ≤ total < 0.45``).
3. ``test_low_score_rejects_even_with_perfect_timing`` — low综合 quality
   rejects even though ``timing_context`` subscore is 1.0 (NY AM + macro +
   far EC). Verifies the §2B.2 弹性 invariant: REJECT is综合 score, not
   a single-dimension hard gate.
4. ``test_multi_setup_same_bar_orders_by_score_desc`` — two setups on the
   same bar; ``order_candidates_for_risk`` places the higher-scoring one
   first (per §8.7).
5. ``test_atom_quality_flag_backfill_deterministic`` — engine writes
   ``htf_aligned`` and ``at_htf_pda`` onto the supporting FVG atom's
   ``quality_flags``; second invocation is idempotent (first-write-wins per
   §6.5.7).

Each scenario uses the deterministic 200-bar MNQ M5 fixture in ``_factories``;
running the same scenario twice yields byte-identical inputs and outputs (the
replay invariant).

Patrick anti-laziness lock (2026-05-07): every assertion below is a real,
tight bound (tier match, multiplier exact, total_score range tied to the
locked tier thresholds, evidence presence). No ``assert True``, no
``pytest.skipif`` placeholders, no ``pytest.importorskip``.
"""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from ict_trader.confluence_engine import (
    ConfluenceEngine,
    ConfluenceEngineConfig,
    ConfluenceScore,
    SetupQualityTier,
    order_candidates_for_risk,
)
from ict_trader.confluence_engine.models import (
    ConfluenceDimension,
    ConfluenceScoreOutcome,
)
from ict_trader.entry_engine.models import TradeCandidate
from ict_trader.market_structure.models import Direction

from ._factories import (
    build_backfill_inputs,
    build_c_tier_inputs,
    build_multi_setup_inputs,
    build_reject_low_quality_inputs,
    build_s_tier_inputs,
)


def _engine() -> ConfluenceEngine:
    """Default-config engine — seven dimensions, default weights, v0.2 pin."""
    return ConfluenceEngine(ConfluenceEngineConfig())


# ---------------------------------------------------------------------------
# Scenario 1 — S-tier full-size pass
# ---------------------------------------------------------------------------


def test_s_tier_setup_full_size_pass() -> None:
    inputs = build_s_tier_inputs()
    engine = _engine()
    score = engine.evaluate(
        inputs.setup,
        inputs.snapshot,
        inputs.narrative,
        inputs.timing,
        daily_bias=inputs.daily_bias,
        ec_distance_hours=inputs.ec_distance_hours,
    )

    assert score.engine_version == "v0.2"
    assert score.outcome == ConfluenceScoreOutcome.SUCCESS
    assert score.total_score is not None
    assert score.total_score >= Decimal("0.75"), (
        f"S-tier scenario expected total_score ≥ 0.75; got {score.total_score} "
        f"with subscores {score.subscores}"
    )
    assert score.tier == SetupQualityTier.S
    assert score.tier_size_multiplier == Decimal("1.0")

    # All seven dimensions populated and non-degraded — every input was
    # constructed to drive the calculator into a defined valid path.
    assert score.degraded_dimensions == []
    for dim in ConfluenceDimension:
        assert score.subscores[dim] is not None, (
            f"S-tier scenario expected dim {dim} non-degraded; got None"
        )

    # Snapshot evidence pinned (lineage to the snapshot is mandatory per spec).
    snapshot_refs = [
        ref for ref in score.evidence if ref.kind == "market_state_snapshot"
    ]
    assert len(snapshot_refs) == 1
    assert snapshot_refs[0].id == inputs.snapshot.id


# ---------------------------------------------------------------------------
# Scenario 2 — C-tier soft pass
# ---------------------------------------------------------------------------


def test_c_tier_setup_soft_pass() -> None:
    inputs = build_c_tier_inputs()
    engine = _engine()
    score = engine.evaluate(
        inputs.setup,
        inputs.snapshot,
        inputs.narrative,
        inputs.timing,
        daily_bias=inputs.daily_bias,
        ec_distance_hours=inputs.ec_distance_hours,
    )

    assert score.engine_version == "v0.2"
    assert score.total_score is not None
    assert Decimal("0.30") <= score.total_score < Decimal("0.45"), (
        f"C-tier scenario expected 0.30 ≤ total_score < 0.45; "
        f"got {score.total_score} with subscores {score.subscores}"
    )
    assert score.tier == SetupQualityTier.C
    assert score.tier_size_multiplier == Decimal("0.2")
    # outcome ∈ {SUCCESS, DEGRADED} — both are acceptable; FAILED would mean
    # < 4 dims valid, which the C-tier construction explicitly avoids.
    assert score.outcome in (
        ConfluenceScoreOutcome.SUCCESS,
        ConfluenceScoreOutcome.DEGRADED,
    )

    # ec_proximity inner subscore reflects the medium 8h distance per fixture.
    inner = score.timing_inner_subscores
    assert any(v is not None for v in inner.values())


# ---------------------------------------------------------------------------
# Scenario 3 — Reject (综合 quality, NOT a timing hard gate)
# ---------------------------------------------------------------------------


def test_low_score_rejects_even_with_perfect_timing() -> None:
    inputs = build_reject_low_quality_inputs()
    engine = _engine()
    score = engine.evaluate(
        inputs.setup,
        inputs.snapshot,
        inputs.narrative,
        inputs.timing,
        daily_bias=inputs.daily_bias,
        ec_distance_hours=inputs.ec_distance_hours,
    )

    assert score.engine_version == "v0.2"
    assert score.total_score is not None, (
        "low-quality scenario should still compute a score (FAILED path "
        "would mean < min_dims_required valid; we keep all 7 valid here)"
    )
    assert score.total_score < Decimal("0.30"), (
        f"reject scenario expected total_score < 0.30; got {score.total_score} "
        f"with subscores {score.subscores}"
    )
    assert score.tier == SetupQualityTier.REJECT
    assert score.tier_size_multiplier == Decimal("0.0")

    # 弹性 invariant proof — timing_context subscore is high (NY AM + macro +
    # far EC = 1.0) but the综合 still rejects because the other 6 dimensions
    # are weak. This locks the §2B.2 contract: REJECT cannot be patched into
    # a "killzone=False → reject" hard gate.
    timing_sub = score.subscores[ConfluenceDimension.TIMING_CONTEXT]
    assert timing_sub is not None
    assert timing_sub >= Decimal("0.9"), (
        f"timing_context expected ≥ 0.9 (NY AM + macro + far EC); "
        f"got {timing_sub}"
    )


# ---------------------------------------------------------------------------
# Scenario 4 — Multi-setup same-bar ordering
# ---------------------------------------------------------------------------


def test_multi_setup_same_bar_orders_by_score_desc() -> None:
    s_inputs, c_inputs = build_multi_setup_inputs()
    engine = _engine()

    s_score = engine.evaluate(
        s_inputs.setup,
        s_inputs.snapshot,
        s_inputs.narrative,
        s_inputs.timing,
        daily_bias=s_inputs.daily_bias,
        ec_distance_hours=s_inputs.ec_distance_hours,
    )
    c_score = engine.evaluate(
        c_inputs.setup,
        c_inputs.snapshot,
        c_inputs.narrative,
        c_inputs.timing,
        daily_bias=c_inputs.daily_bias,
        ec_distance_hours=c_inputs.ec_distance_hours,
    )

    # Sanity: tier divergence is real before we exercise the sort helper.
    assert s_score.tier == SetupQualityTier.S
    assert c_score.tier == SetupQualityTier.C
    assert s_score.total_score is not None
    assert c_score.total_score is not None
    assert s_score.total_score > c_score.total_score

    s_candidate = _candidate_for(s_score, s_inputs.setup.entry_price)
    c_candidate = _candidate_for(c_score, c_inputs.setup.entry_price)

    # Insertion order intentionally inverts the desired output — proves the
    # sort actually reorders rather than passing through.
    sorted_pairs = order_candidates_for_risk(
        [(c_candidate, c_score), (s_candidate, s_score)]
    )
    assert len(sorted_pairs) == 2
    first_candidate, first_score = sorted_pairs[0]
    second_candidate, second_score = sorted_pairs[1]
    assert first_score.tier == SetupQualityTier.S
    assert first_candidate.id == s_candidate.id
    assert second_score.tier == SetupQualityTier.C
    assert second_candidate.id == c_candidate.id

    # And the underlying total_score ordering is strictly descending (per §8.7).
    # Both scores are non-None (each scenario builder asserted it above).
    first_total = first_score.total_score
    second_total = second_score.total_score
    assert first_total is not None
    assert second_total is not None
    assert first_total > second_total


def _candidate_for(score: ConfluenceScore, entry_price: Decimal) -> TradeCandidate:
    """Build a minimal TradeCandidate that references the given score.

    The acceptance gate exercises ``order_candidates_for_risk`` only; full
    setup→candidate projection is the entry_engine layer's contract — out of
    scope per the §14.6.2 INN-177 boundary.
    """
    return TradeCandidate(
        setup_decision_id=score.setup_decision_id or uuid4(),
        plan_id=score.plan_id or uuid4(),
        symbol="MNQ",
        direction=Direction.BULLISH,
        entry_price=entry_price,
        stop_price=entry_price - Decimal("5"),
        target_prices=[entry_price + Decimal("10")],
        confluence_score=score.total_score,
        evidence=score.evidence,
        created_at=score.computed_at,
    )


# ---------------------------------------------------------------------------
# Scenario 5 — Atom backfill (deterministic + idempotent)
# ---------------------------------------------------------------------------


def test_atom_quality_flag_backfill_deterministic() -> None:
    inputs = build_backfill_inputs()
    assert inputs.anchor_event is not None
    anchor_id = inputs.anchor_event.id

    # Pre-evaluate sanity: anchor atom carries no backfilled flags yet.
    pre_event = next(
        ev for ev in inputs.snapshot.active_events if ev.id == anchor_id
    )
    assert "htf_aligned" not in pre_event.quality_flags
    assert "at_htf_pda" not in pre_event.quality_flags

    engine = _engine()
    score = engine.evaluate(
        inputs.setup,
        inputs.snapshot,
        inputs.narrative,
        inputs.timing,
        daily_bias=inputs.daily_bias,
        ec_distance_hours=inputs.ec_distance_hours,
    )

    # The S-tier construction drives bias_alignment=1.0 (≥ default threshold
    # 0.6) and htf_pda_overlap_count=3 (≥ default threshold 2) — both
    # backfill conditions per §6.5.3.
    bias_sub = score.subscores[ConfluenceDimension.BIAS_ALIGNMENT]
    assert bias_sub is not None
    assert bias_sub >= Decimal("0.6")
    assert score.subscores[ConfluenceDimension.HTF_PDA_OVERLAP] == Decimal("1.0000")

    # The supporting FVG atom is backfilled with both flags.
    post_event = next(
        ev for ev in inputs.snapshot.active_events if ev.id == anchor_id
    )
    assert post_event.quality_flags.get("htf_aligned") is True
    assert post_event.quality_flags.get("at_htf_pda") is True

    # Determinism — second engine call on the same snapshot is a no-op
    # (first-write-wins per §6.5.7), the flags retain their first-pass values.
    score2 = engine.evaluate(
        inputs.setup,
        inputs.snapshot,
        inputs.narrative,
        inputs.timing,
        daily_bias=inputs.daily_bias,
        ec_distance_hours=inputs.ec_distance_hours,
    )
    repost_event = next(
        ev for ev in inputs.snapshot.active_events if ev.id == anchor_id
    )
    assert repost_event.quality_flags.get("htf_aligned") is True
    assert repost_event.quality_flags.get("at_htf_pda") is True

    # Replay invariant — identical inputs yield identical scoring outputs.
    assert score2.total_score == score.total_score
    assert score2.tier == score.tier
    assert score2.subscores == score.subscores
