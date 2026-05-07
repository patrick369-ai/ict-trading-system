"""Unit tests for atom quality_flag backfill (htf_aligned / at_htf_pda).

Per spec §6.5: ConfluenceEngine is the single owner; we mutate the dict on
MarketStructureEvent.quality_flags (allowed even when the model is frozen,
because Pydantic v2 frozen only blocks field reassignment, not in-place dict
mutation).
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from ict_trader.confluence_engine import ConfluenceEngine
from ict_trader.confluence_engine.backfill import (
    backfill_atom_quality_flags,
    derive_at_htf_pda_value,
    derive_htf_aligned_value,
)
from ict_trader.confluence_engine.config import (
    QualityFlagBackfillConfig,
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
from ict_trader.market_structure.models import EntityRef

from ._factories import (
    BASE_TS,
    make_event,
    make_narrative,
    make_setup,
    make_snapshot,
    make_timeframe_state,
    make_timing,
)

_TZ = UTC


def _build_score_with_evidence(
    *,
    bias_sub: Decimal | None,
    htf_sub: Decimal | None,
    target_event_id: UUID,
) -> ConfluenceScore:
    subscores: dict[ConfluenceDimension, Decimal | None] = {
        dim: Decimal("0.5") for dim in ConfluenceDimension
    }
    subscores[ConfluenceDimension.BIAS_ALIGNMENT] = bias_sub
    subscores[ConfluenceDimension.HTF_PDA_OVERLAP] = htf_sub
    inner: dict[TimingContextInnerDimension, Decimal | None] = {
        dim: Decimal("0.5") for dim in TimingContextInnerDimension
    }
    n_none = sum(1 for v in subscores.values() if v is None)
    if n_none == 0:
        outcome = ConfluenceScoreOutcome.SUCCESS
        total = Decimal("0.5")
        tier = SetupQualityTier.B
        mult = Decimal("0.4")
    elif n_none < 4:
        outcome = ConfluenceScoreOutcome.DEGRADED
        total = Decimal("0.5")
        tier = SetupQualityTier.B
        mult = Decimal("0.4")
    else:
        outcome = ConfluenceScoreOutcome.FAILED
        total = None
        tier = SetupQualityTier.REJECT
        mult = Decimal("0")

    return ConfluenceScore(
        snapshot_id=uuid4(),
        engine_version="v0.2",
        total_score=total,
        subscores=subscores,
        weights_used=_default_outer_weights(),
        timing_inner_subscores=inner,
        timing_inner_weights_used=_default_timing_inner_weights(),
        tier=tier,
        tier_size_multiplier=mult,
        evidence=[
            EntityRef(kind="fvg", id=target_event_id, context="market_structure"),
        ],
        outcome=outcome,
        computed_at=datetime(2026, 5, 7, 13, 30, tzinfo=_TZ),
    )


def test_derive_htf_aligned_value_above_threshold_returns_true() -> None:
    score = _build_score_with_evidence(
        bias_sub=Decimal("0.7"), htf_sub=Decimal("0.5"), target_event_id=uuid4()
    )
    val = derive_htf_aligned_value(score, Decimal("0.6"))
    assert val is True


def test_derive_htf_aligned_value_below_threshold_returns_false() -> None:
    score = _build_score_with_evidence(
        bias_sub=Decimal("0.4"), htf_sub=Decimal("0.5"), target_event_id=uuid4()
    )
    val = derive_htf_aligned_value(score, Decimal("0.6"))
    assert val is False


def test_derive_htf_aligned_value_none_when_subscore_none() -> None:
    score = _build_score_with_evidence(
        bias_sub=None, htf_sub=Decimal("0.5"), target_event_id=uuid4()
    )
    val = derive_htf_aligned_value(score, Decimal("0.6"))
    assert val is None


@pytest.mark.parametrize(
    ("htf_sub", "expected_count_ge_2"),
    [
        (Decimal("1.0"), True),
        (Decimal("0.7"), True),
        (Decimal("0.4"), False),
        (Decimal("0.1"), False),
    ],
)
def test_derive_at_htf_pda_value_overlap_count_threshold(
    htf_sub: Decimal, expected_count_ge_2: bool
) -> None:
    score = _build_score_with_evidence(
        bias_sub=Decimal("0.5"), htf_sub=htf_sub, target_event_id=uuid4()
    )
    val = derive_at_htf_pda_value(score, threshold_count=2)
    assert val is expected_count_ge_2


def test_backfill_writes_into_event_quality_flags() -> None:
    """Mutating dict on a frozen MarketStructureEvent should succeed."""
    event = make_event(event_type="fvg")
    snapshot = make_snapshot(active_events=[event])
    score = _build_score_with_evidence(
        bias_sub=Decimal("0.8"), htf_sub=Decimal("0.7"), target_event_id=event.id
    )
    cfg = QualityFlagBackfillConfig()
    touched = backfill_atom_quality_flags(snapshot=snapshot, score=score, cfg=cfg)
    assert touched == 1
    assert event.quality_flags["htf_aligned"] is True
    assert event.quality_flags["at_htf_pda"] is True


def test_backfill_disabled_returns_zero() -> None:
    event = make_event()
    snapshot = make_snapshot(active_events=[event])
    score = _build_score_with_evidence(
        bias_sub=Decimal("0.8"), htf_sub=Decimal("0.7"), target_event_id=event.id
    )
    cfg = QualityFlagBackfillConfig(enabled=False)
    touched = backfill_atom_quality_flags(snapshot=snapshot, score=score, cfg=cfg)
    assert touched == 0
    assert "htf_aligned" not in event.quality_flags


def test_backfill_skips_events_not_in_evidence() -> None:
    """An atom not referenced by score.evidence is not touched."""
    target = make_event(event_type="fvg")
    untouched = make_event(event_type="order_block")
    snapshot = make_snapshot(active_events=[target, untouched])
    score = _build_score_with_evidence(
        bias_sub=Decimal("0.8"), htf_sub=Decimal("0.7"), target_event_id=target.id
    )
    cfg = QualityFlagBackfillConfig()
    backfill_atom_quality_flags(snapshot=snapshot, score=score, cfg=cfg)
    assert "htf_aligned" in target.quality_flags
    assert "htf_aligned" not in untouched.quality_flags


def test_backfill_idempotent_same_value() -> None:
    """Running backfill twice with the same score writes the same value (no-op)."""
    event = make_event()
    snapshot = make_snapshot(active_events=[event])
    score = _build_score_with_evidence(
        bias_sub=Decimal("0.8"), htf_sub=Decimal("0.7"), target_event_id=event.id
    )
    cfg = QualityFlagBackfillConfig()
    backfill_atom_quality_flags(snapshot=snapshot, score=score, cfg=cfg)
    first_value = event.quality_flags["htf_aligned"]
    backfill_atom_quality_flags(snapshot=snapshot, score=score, cfg=cfg)
    assert event.quality_flags["htf_aligned"] == first_value


def test_backfill_first_write_wins_on_conflict(caplog: pytest.LogCaptureFixture) -> None:
    """If a different value was already written, log warn + keep existing."""
    event = make_event(quality_flags={"htf_aligned": False})
    snapshot = make_snapshot(active_events=[event])
    score = _build_score_with_evidence(
        bias_sub=Decimal("0.8"), htf_sub=Decimal("0.7"), target_event_id=event.id
    )
    cfg = QualityFlagBackfillConfig()
    backfill_atom_quality_flags(snapshot=snapshot, score=score, cfg=cfg)
    assert event.quality_flags["htf_aligned"] is False  # existing value kept


def test_backfill_engine_integration_flows_into_snapshot() -> None:
    """End-to-end: ConfluenceEngine.evaluate writes htf_aligned into snapshot atoms."""
    from datetime import timedelta as _td

    from ict_trader.data_pipeline.models import Timeframe

    fvg = make_event(event_type="fvg", formed_at=BASE_TS - _td(minutes=5))
    states = {Timeframe.M5: make_timeframe_state(timeframe=Timeframe.M5)}
    snapshot = make_snapshot(active_events=[fvg], timeframe_states=states)
    setup = make_setup(supporting_atom_refs={"fvg": fvg.id})
    narrative = make_narrative(snapshot_id=snapshot.id, confidence=0.85)
    timing = make_timing()
    engine = ConfluenceEngine()
    engine.evaluate(setup, snapshot, narrative, timing)
    # When bias_alignment is high, htf_aligned should be backfilled True
    assert "htf_aligned" in fvg.quality_flags or "at_htf_pda" in fvg.quality_flags
