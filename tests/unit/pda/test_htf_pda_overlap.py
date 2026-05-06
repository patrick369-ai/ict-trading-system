"""HTF PDA Multi-Timeframe Overlap detector unit tests — M2 INN-157.

Per Decision #21 (geometric overlap = identification, strength = quality flag),
Decision #27 Taxonomy v2.1 (派生 atom — htf_key_levels-class reference),
atom_minimalism (1 maximal cluster → 1 entity, no aggregation).

The detector composes over upstream PDA atom output (FVG / IFVG / OB /
Breaker) and emits one HTFPDAOverlap per maximal common-intersection cluster
spanning ≥2 distinct timeframes from {M5, M15, H1, H4}.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Timeframe
from ict_trader.market_structure.models import EntityRef, PriceZone
from ict_trader.pda_engine import (
    FVG,
    IFVG,
    BreakerBlock,
    BreakerState,
    DetectorPool,
    FVGDirection,
    FVGState,
    FVGStrength,
    HTFPDAOverlap,
    HTFPDAOverlapDetector,
    HTFPDAOverlapState,
    IFVGState,
    IllegalHTFPDAOverlapTransitionError,
    OBState,
    OrderBlock,
    backfill_htf_aligned,
    filter_active_pool,
)

# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------

_T0 = datetime(2026, 5, 6, 13, 0, tzinfo=UTC)


def _ts(minute_offset: int) -> datetime:
    return _T0 + timedelta(minutes=minute_offset)


def _fvg(
    *,
    tf: Timeframe,
    top: str,
    bottom: str,
    minute: int = 0,
    direction: FVGDirection = FVGDirection.BULLISH,
    state: FVGState = FVGState.ACTIVE,
    symbol: str = "MNQ",
) -> FVG:
    return FVG(
        symbol=symbol,
        timeframe=tf,
        direction=direction,
        left_ts=_ts(minute),
        mid_ts=_ts(minute + 1),
        right_ts=_ts(minute + 2),
        top=Decimal(top),
        bottom=Decimal(bottom),
        strength=FVGStrength.QUIETLY_STRONG,
        state=state,
    )


def _ob(
    *,
    tf: Timeframe,
    high: str,
    low: str,
    minute: int = 0,
    direction: FVGDirection = FVGDirection.BULLISH,
    state: OBState = OBState.ACTIVE,
    symbol: str = "MNQ",
) -> OrderBlock:
    return OrderBlock(
        symbol=symbol,
        timeframe=tf,
        direction=direction,
        cluster_first_ts=_ts(minute),
        cluster_last_ts=_ts(minute + 1),
        cluster_size=2,
        high=Decimal(high),
        low=Decimal(low),
        cluster_last_open=Decimal(low),
        displacement_id=uuid4(),
        displacement_bar_ts=_ts(minute + 2),
        displacement_bar_close=Decimal(high),
        state=state,
    )


def _breaker(
    *,
    tf: Timeframe,
    top: str,
    bottom: str,
    minute: int = 0,
    direction: FVGDirection = FVGDirection.BULLISH,
    state: BreakerState = BreakerState.FORMED,
    symbol: str = "MNQ",
) -> BreakerBlock:
    return BreakerBlock(
        symbol=symbol,
        timeframe=tf,
        parent_ob_id=uuid4(),
        direction=direction,
        top=Decimal(top),
        bottom=Decimal(bottom),
        formed_ts=_ts(minute),
        parent_ob_displacement_id=uuid4(),
        state=state,
    )


def _ifvg(
    *,
    tf: Timeframe,
    top: str,
    bottom: str,
    minute: int = 0,
    direction: FVGDirection = FVGDirection.BEARISH,
    state: IFVGState = IFVGState.ACTIVE,
    symbol: str = "MNQ",
) -> IFVG:
    return IFVG(
        symbol=symbol,
        parent_fvg_id=uuid4(),
        timeframe=tf,
        direction=direction,
        top=Decimal(top),
        bottom=Decimal(bottom),
        formed_ts=_ts(minute),
        state=state,
    )


def _det() -> HTFPDAOverlapDetector:
    return HTFPDAOverlapDetector()


# ---------------------------------------------------------------------------
# Empty / single-TF / out-of-scope inputs
# ---------------------------------------------------------------------------


def test_empty_pool_returns_empty() -> None:
    """No atoms → no overlaps."""
    assert _det().scan(DetectorPool()) == []


def test_single_atom_returns_empty() -> None:
    """One atom alone cannot form a multi-tf overlap."""
    pool = DetectorPool(fvgs_by_tf={Timeframe.M15: [_fvg(tf=Timeframe.M15, top="105", bottom="100")]})
    assert _det().scan(pool) == []


def test_two_atoms_same_timeframe_no_emit() -> None:
    """≥2 distinct timeframes is the only emit gate — same-TF stacking is dropped."""
    pool = DetectorPool(
        fvgs_by_tf={
            Timeframe.M15: [
                _fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0),
                _fvg(tf=Timeframe.M15, top="106", bottom="101", minute=3),
            ]
        }
    )
    assert _det().scan(pool) == []


def test_unsupported_timeframe_dropped() -> None:
    """M1 / D1 atoms are silently ignored (out of issue scope set)."""
    pool = DetectorPool(
        fvgs_by_tf={
            Timeframe.M1: [_fvg(tf=Timeframe.M1, top="105", bottom="100", minute=0)],
            Timeframe.D1: [_fvg(tf=Timeframe.D1, top="105", bottom="100", minute=3)],
        }
    )
    assert _det().scan(pool) == []


# ---------------------------------------------------------------------------
# Basic overlap geometry
# ---------------------------------------------------------------------------


def test_two_atoms_two_timeframes_overlap_emits_one() -> None:
    """M15 FVG [100,105] ∩ H1 FVG [102,108] → overlap [102,105], strength=2."""
    f_m15 = _fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0)
    f_h1 = _fvg(tf=Timeframe.H1, top="108", bottom="102", minute=10)
    pool = DetectorPool(
        fvgs_by_tf={Timeframe.M15: [f_m15], Timeframe.H1: [f_h1]},
    )
    out = _det().scan(pool)
    assert len(out) == 1
    ov = out[0]
    assert ov.timeframes_overlapping == [Timeframe.M15, Timeframe.H1]
    assert ov.price_zone.top == Decimal("105")
    assert ov.price_zone.bottom == Decimal("102")
    assert ov.overlap_strength == Decimal(2)
    assert ov.member_count == 2
    assert ov.formed_ts == f_h1.right_ts  # max of constituent formation timestamps
    assert ov.state == HTFPDAOverlapState.ACTIVE
    assert {r.id for r in ov.member_atom_refs} == {f_m15.id, f_h1.id}


def test_three_timeframes_full_intersection_emits_one_strength_three() -> None:
    """M15+H1+H4 all share [102,105] → ONE overlap with strength=3 (per issue spec)."""
    f_m15 = _fvg(tf=Timeframe.M15, top="106", bottom="100", minute=0)
    f_h1 = _fvg(tf=Timeframe.H1, top="108", bottom="102", minute=10)
    f_h4 = _fvg(tf=Timeframe.H4, top="105", bottom="101", minute=60)
    pool = DetectorPool(
        fvgs_by_tf={
            Timeframe.M15: [f_m15],
            Timeframe.H1: [f_h1],
            Timeframe.H4: [f_h4],
        }
    )
    out = _det().scan(pool)
    assert len(out) == 1
    ov = out[0]
    assert ov.overlap_strength == Decimal(3)
    assert ov.timeframes_overlapping == [Timeframe.M15, Timeframe.H1, Timeframe.H4]
    assert ov.price_zone.top == Decimal("105")  # min of tops
    assert ov.price_zone.bottom == Decimal("102")  # max of bottoms


def test_chain_overlap_emits_two_pairwise_clusters() -> None:
    """A∩B and B∩C but A and C disjoint → two 2-tf overlaps (no spurious 3-tf)."""
    f_m15 = _fvg(tf=Timeframe.M15, top="103", bottom="100", minute=0)
    f_h1 = _fvg(tf=Timeframe.H1, top="106", bottom="102", minute=10)
    f_h4 = _fvg(tf=Timeframe.H4, top="110", bottom="105", minute=60)
    pool = DetectorPool(
        fvgs_by_tf={
            Timeframe.M15: [f_m15],
            Timeframe.H1: [f_h1],
            Timeframe.H4: [f_h4],
        }
    )
    out = _det().scan(pool)
    assert len(out) == 2
    # Both clusters have strength=2; first cluster lower price band.
    zones = sorted([(ov.price_zone.bottom, ov.price_zone.top) for ov in out])
    assert zones == [(Decimal("102"), Decimal("103")), (Decimal("105"), Decimal("106"))]
    for ov in out:
        assert ov.overlap_strength == Decimal(2)
        assert ov.member_count == 2


def test_disjoint_atoms_no_emit() -> None:
    """Different TFs but no zone intersection → no overlap."""
    pool = DetectorPool(
        fvgs_by_tf={
            Timeframe.M15: [_fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0)],
            Timeframe.H1: [_fvg(tf=Timeframe.H1, top="120", bottom="115", minute=10)],
        }
    )
    assert _det().scan(pool) == []


def test_touching_zones_no_emit() -> None:
    """Top==bottom touch is degenerate (zero width) — no positive overlap."""
    pool = DetectorPool(
        fvgs_by_tf={
            Timeframe.M15: [_fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0)],
            Timeframe.H1: [_fvg(tf=Timeframe.H1, top="110", bottom="105", minute=10)],
        }
    )
    assert _det().scan(pool) == []


# ---------------------------------------------------------------------------
# Mixed atom types
# ---------------------------------------------------------------------------


def test_mixed_fvg_and_ob_across_timeframes_overlap() -> None:
    """OB on M15 + FVG on H1 with intersecting zones → emit overlap."""
    ob_m15 = _ob(tf=Timeframe.M15, high="105", low="100", minute=0)
    fvg_h1 = _fvg(tf=Timeframe.H1, top="107", bottom="102", minute=10)
    pool = DetectorPool(obs_by_tf={Timeframe.M15: [ob_m15]}, fvgs_by_tf={Timeframe.H1: [fvg_h1]})
    out = _det().scan(pool)
    assert len(out) == 1
    kinds = sorted(r.kind for r in out[0].member_atom_refs)
    assert kinds == ["fvg", "order_block"]
    assert out[0].price_zone.top == Decimal("105")
    assert out[0].price_zone.bottom == Decimal("102")


def test_breaker_and_ifvg_across_timeframes_overlap() -> None:
    """Breaker on H1 + IFVG on H4 with intersecting zones → emit overlap."""
    br = _breaker(tf=Timeframe.H1, top="108", bottom="100", minute=10)
    ifvg = _ifvg(tf=Timeframe.H4, top="106", bottom="103", minute=60)
    pool = DetectorPool(
        breakers_by_tf={Timeframe.H1: [br]},
        ifvgs_by_tf={Timeframe.H4: [ifvg]},
    )
    out = _det().scan(pool)
    assert len(out) == 1
    kinds = sorted(r.kind for r in out[0].member_atom_refs)
    assert kinds == ["breaker_block", "ifvg"]


# ---------------------------------------------------------------------------
# Active-state filter helper
# ---------------------------------------------------------------------------


def test_filter_active_pool_drops_terminal_atoms() -> None:
    """Mitigated FVG + Active FVG + Broken OB → only Active FVG survives."""
    active_fvg = _fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0)
    mitigated_fvg = _fvg(
        tf=Timeframe.M15, top="106", bottom="101", minute=3, state=FVGState.MITIGATED
    )
    broken_ob = _ob(tf=Timeframe.H1, high="108", low="100", minute=10, state=OBState.BROKEN)

    pool = filter_active_pool(
        fvgs_by_tf={Timeframe.M15: [active_fvg, mitigated_fvg]},
        obs_by_tf={Timeframe.H1: [broken_ob]},
    )
    assert pool.fvgs_by_tf[Timeframe.M15] == [active_fvg]
    assert pool.obs_by_tf[Timeframe.H1] == []


# ---------------------------------------------------------------------------
# State machine — ACTIVE → CONSUMED
# ---------------------------------------------------------------------------


def test_advance_state_consumes_when_member_no_longer_active() -> None:
    """advance_state marks overlap CONSUMED when ≥1 member exits the active set."""
    f_m15 = _fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0)
    f_h1 = _fvg(tf=Timeframe.H1, top="108", bottom="102", minute=10)
    pool = DetectorPool(fvgs_by_tf={Timeframe.M15: [f_m15], Timeframe.H1: [f_h1]})
    overlaps = _det().scan(pool)
    assert overlaps[0].state == HTFPDAOverlapState.ACTIVE

    # Simulate f_h1 transitioning to MITIGATED — it's no longer in the active set.
    consumption_ts = _ts(120)
    advanced = HTFPDAOverlapDetector.advance_state(
        overlaps,
        current_active_atom_ids={f_m15.id},  # f_h1.id missing
        consumption_ts=consumption_ts,
    )
    assert len(advanced) == 1
    assert advanced[0].state == HTFPDAOverlapState.CONSUMED
    assert advanced[0].consumed_ts == consumption_ts
    assert advanced[0].consumed_member_id == f_h1.id


def test_advance_state_leaves_active_when_all_members_present() -> None:
    """All members still active → overlap stays ACTIVE."""
    f_m15 = _fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0)
    f_h1 = _fvg(tf=Timeframe.H1, top="108", bottom="102", minute=10)
    pool = DetectorPool(fvgs_by_tf={Timeframe.M15: [f_m15], Timeframe.H1: [f_h1]})
    overlaps = _det().scan(pool)

    advanced = HTFPDAOverlapDetector.advance_state(
        overlaps,
        current_active_atom_ids={f_m15.id, f_h1.id},
        consumption_ts=_ts(120),
    )
    assert advanced[0].state == HTFPDAOverlapState.ACTIVE
    assert advanced[0].consumed_ts is None


def test_consumed_overlap_cannot_transition_further() -> None:
    """CONSUMED is terminal — further transitions raise."""
    f_m15 = _fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0)
    f_h1 = _fvg(tf=Timeframe.H1, top="108", bottom="102", minute=10)
    pool = DetectorPool(fvgs_by_tf={Timeframe.M15: [f_m15], Timeframe.H1: [f_h1]})
    overlaps = _det().scan(pool)
    consumed = overlaps[0].transition(
        HTFPDAOverlapState.CONSUMED,
        _ts(120),
        consumed_member_id=f_h1.id,
    )
    with pytest.raises(IllegalHTFPDAOverlapTransitionError):
        consumed.transition(HTFPDAOverlapState.ACTIVE, _ts(180))


def test_advance_state_passthrough_for_already_consumed() -> None:
    """Already-CONSUMED overlaps are returned unchanged."""
    f_m15 = _fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0)
    f_h1 = _fvg(tf=Timeframe.H1, top="108", bottom="102", minute=10)
    pool = DetectorPool(fvgs_by_tf={Timeframe.M15: [f_m15], Timeframe.H1: [f_h1]})
    overlaps = _det().scan(pool)
    consumed = overlaps[0].transition(
        HTFPDAOverlapState.CONSUMED, _ts(120), consumed_member_id=f_h1.id
    )

    out = HTFPDAOverlapDetector.advance_state(
        [consumed],
        current_active_atom_ids=set(),
        consumption_ts=_ts(180),
    )
    assert out[0] is consumed


# ---------------------------------------------------------------------------
# Pydantic model invariants
# ---------------------------------------------------------------------------


def test_model_requires_at_least_two_timeframes() -> None:
    with pytest.raises(ValidationError):
        HTFPDAOverlap(
            symbol="MNQ",
            timeframes_overlapping=[Timeframe.M15],
            price_zone=PriceZone(top=Decimal("105"), bottom=Decimal("100")),
            member_atom_refs=[
                EntityRef(kind="fvg", id=uuid4(), context="pda_engine"),
                EntityRef(kind="fvg", id=uuid4(), context="pda_engine"),
            ],
            member_count=2,
            formed_ts=_ts(0),
            overlap_strength=Decimal(1),
        )


def test_model_rejects_strength_mismatch() -> None:
    """overlap_strength must equal len(timeframes_overlapping)."""
    with pytest.raises(ValidationError):
        HTFPDAOverlap(
            symbol="MNQ",
            timeframes_overlapping=[Timeframe.M15, Timeframe.H1],
            price_zone=PriceZone(top=Decimal("105"), bottom=Decimal("100")),
            member_atom_refs=[
                EntityRef(kind="fvg", id=uuid4(), context="pda_engine"),
                EntityRef(kind="fvg", id=uuid4(), context="pda_engine"),
            ],
            member_count=2,
            formed_ts=_ts(0),
            overlap_strength=Decimal(3),  # wrong: should be 2
        )


def test_model_rejects_member_count_mismatch() -> None:
    """member_atom_refs length must equal member_count."""
    with pytest.raises(ValidationError):
        HTFPDAOverlap(
            symbol="MNQ",
            timeframes_overlapping=[Timeframe.M15, Timeframe.H1],
            price_zone=PriceZone(top=Decimal("105"), bottom=Decimal("100")),
            member_atom_refs=[EntityRef(kind="fvg", id=uuid4(), context="pda_engine")],
            member_count=2,
            formed_ts=_ts(0),
            overlap_strength=Decimal(2),
        )


def test_model_rejects_duplicate_timeframes() -> None:
    """timeframes_overlapping must be a set of distinct TFs."""
    with pytest.raises(ValidationError):
        HTFPDAOverlap(
            symbol="MNQ",
            timeframes_overlapping=[Timeframe.M15, Timeframe.M15],
            price_zone=PriceZone(top=Decimal("105"), bottom=Decimal("100")),
            member_atom_refs=[
                EntityRef(kind="fvg", id=uuid4(), context="pda_engine"),
                EntityRef(kind="fvg", id=uuid4(), context="pda_engine"),
            ],
            member_count=2,
            formed_ts=_ts(0),
            overlap_strength=Decimal(2),
        )


def test_consumed_state_requires_consumed_ts_and_member_id() -> None:
    """state=CONSUMED requires both consumed_ts and consumed_member_id."""
    with pytest.raises(ValidationError):
        HTFPDAOverlap(
            symbol="MNQ",
            timeframes_overlapping=[Timeframe.M15, Timeframe.H1],
            price_zone=PriceZone(top=Decimal("105"), bottom=Decimal("100")),
            member_atom_refs=[
                EntityRef(kind="fvg", id=uuid4(), context="pda_engine"),
                EntityRef(kind="fvg", id=uuid4(), context="pda_engine"),
            ],
            member_count=2,
            formed_ts=_ts(0),
            overlap_strength=Decimal(2),
            state=HTFPDAOverlapState.CONSUMED,
        )


def test_active_state_forbids_consumed_evidence() -> None:
    """state=ACTIVE forbids consumed_ts / consumed_member_id."""
    with pytest.raises(ValidationError):
        HTFPDAOverlap(
            symbol="MNQ",
            timeframes_overlapping=[Timeframe.M15, Timeframe.H1],
            price_zone=PriceZone(top=Decimal("105"), bottom=Decimal("100")),
            member_atom_refs=[
                EntityRef(kind="fvg", id=uuid4(), context="pda_engine"),
                EntityRef(kind="fvg", id=uuid4(), context="pda_engine"),
            ],
            member_count=2,
            formed_ts=_ts(0),
            overlap_strength=Decimal(2),
            state=HTFPDAOverlapState.ACTIVE,
            consumed_ts=_ts(60),
        )


# ---------------------------------------------------------------------------
# Backfill — atom.htf_aligned
# ---------------------------------------------------------------------------


def test_backfill_htf_aligned_marks_participating_atoms() -> None:
    """Atoms whose ids appear in any overlap.member_atom_refs → htf_aligned=True."""
    f_m15 = _fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0)
    f_h1 = _fvg(tf=Timeframe.H1, top="108", bottom="102", minute=10)
    f_unrelated = _fvg(tf=Timeframe.M15, top="200", bottom="190", minute=20)

    pool = DetectorPool(fvgs_by_tf={Timeframe.M15: [f_m15], Timeframe.H1: [f_h1]})
    overlaps = _det().scan(pool)

    backfilled = backfill_htf_aligned([f_m15, f_h1, f_unrelated], overlaps)
    by_id = {a.id: a for a in backfilled}
    assert by_id[f_m15.id].htf_aligned is True
    assert by_id[f_h1.id].htf_aligned is True
    # Non-participating: keep pending (None) — Confluence may discover later.
    assert by_id[f_unrelated.id].htf_aligned is None


def test_backfill_htf_aligned_no_overlaps_returns_unchanged() -> None:
    """Empty overlaps list → all atoms returned unchanged."""
    atoms = [_fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0)]
    out = backfill_htf_aligned(atoms, [])
    assert out == atoms
    assert out[0].htf_aligned is None


def test_backfill_htf_aligned_works_for_order_blocks() -> None:
    """Backfill is generic across atom types — test on OrderBlock."""
    ob_m15 = _ob(tf=Timeframe.M15, high="105", low="100", minute=0)
    fvg_h1 = _fvg(tf=Timeframe.H1, top="107", bottom="102", minute=10)
    pool = DetectorPool(obs_by_tf={Timeframe.M15: [ob_m15]}, fvgs_by_tf={Timeframe.H1: [fvg_h1]})
    overlaps = _det().scan(pool)

    backfilled_obs = backfill_htf_aligned([ob_m15], overlaps)
    assert backfilled_obs[0].htf_aligned is True
    assert backfilled_obs[0].id == ob_m15.id  # same identity, only flag changed


# ---------------------------------------------------------------------------
# Determinism + edge cases
# ---------------------------------------------------------------------------


def test_deterministic_emission_order() -> None:
    """Same input pool → identical output ordering across invocations."""
    f_m15 = _fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0)
    f_h1 = _fvg(tf=Timeframe.H1, top="108", bottom="102", minute=10)
    f_h4 = _fvg(tf=Timeframe.H4, top="200", bottom="190", minute=60)
    f_h4b = _fvg(tf=Timeframe.H4, top="195", bottom="188", minute=120)
    f_h1b = _fvg(tf=Timeframe.H1, top="194", bottom="189", minute=130)
    pool = DetectorPool(
        fvgs_by_tf={
            Timeframe.M15: [f_m15],
            Timeframe.H1: [f_h1, f_h1b],
            Timeframe.H4: [f_h4, f_h4b],
        }
    )
    a = _det().scan(pool)
    b = _det().scan(pool)
    assert [(o.price_zone.top, o.price_zone.bottom) for o in a] == [
        (o.price_zone.top, o.price_zone.bottom) for o in b
    ]
    assert [o.timeframes_overlapping for o in a] == [o.timeframes_overlapping for o in b]


def test_three_atom_three_tf_strength_three_subsumes_pairs() -> None:
    """When 3 atoms across 3 TFs share a common intersection, only the 3-tf
    cluster emits — strict subsets (the 2-tf pairs) are dropped per
    atom_minimalism §1 (no aggregation duplication)."""
    f_m15 = _fvg(tf=Timeframe.M15, top="106", bottom="100", minute=0)
    f_h1 = _fvg(tf=Timeframe.H1, top="108", bottom="102", minute=10)
    f_h4 = _fvg(tf=Timeframe.H4, top="105", bottom="101", minute=60)
    pool = DetectorPool(
        fvgs_by_tf={
            Timeframe.M15: [f_m15],
            Timeframe.H1: [f_h1],
            Timeframe.H4: [f_h4],
        }
    )
    out = _det().scan(pool)
    # Exactly one cluster — the 3-TF one. No 2-TF emissions.
    assert len(out) == 1
    assert out[0].overlap_strength == Decimal(3)


def test_mixed_symbols_returns_empty_with_warning(caplog: pytest.LogCaptureFixture) -> None:
    """Cross-symbol pool is invalid input — drop silently with WARN log."""
    f_a = _fvg(tf=Timeframe.M15, top="105", bottom="100", minute=0, symbol="MNQ")
    f_b = _fvg(tf=Timeframe.H1, top="108", bottom="102", minute=10, symbol="MES")
    pool = DetectorPool(fvgs_by_tf={Timeframe.M15: [f_a], Timeframe.H1: [f_b]})
    with caplog.at_level("WARNING", logger="ict_trader.pda_engine.htf_pda_overlap"):
        out = _det().scan(pool)
    assert out == []
    assert any("mixed symbols" in r.message for r in caplog.records)
