"""Unit tests for confluence_engine.models — ConfluenceScore + tier derivation."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from ict_trader.confluence_engine.config import (
    _default_outer_weights,
    _default_tier_size_multipliers,
    _default_tier_thresholds,
    _default_timing_inner_weights,
)
from ict_trader.confluence_engine.models import (
    ConfluenceDimension,
    ConfluenceScore,
    ConfluenceScoreOutcome,
    SetupQualityTier,
    TimingContextInnerDimension,
    derive_tier,
    location_group_dimensions,
)

_TZ = UTC
_NOW = datetime(2026, 5, 7, 13, 30, tzinfo=_TZ)


def _full_subscores(
    value: Decimal | None = Decimal("0.5"),
) -> dict[ConfluenceDimension, Decimal | None]:
    return {dim: value for dim in ConfluenceDimension}


def _build_score(
    *,
    total_score: Decimal | None = Decimal("0.5"),
    subscores: dict[ConfluenceDimension, Decimal | None] | None = None,
    tier: SetupQualityTier = SetupQualityTier.B,
    multiplier: Decimal = Decimal("0.4"),
    outcome: ConfluenceScoreOutcome = ConfluenceScoreOutcome.SUCCESS,
    timing_inner: dict[TimingContextInnerDimension, Decimal | None] | None = None,
) -> ConfluenceScore:
    subscores = subscores or _full_subscores()
    return ConfluenceScore(
        snapshot_id=uuid4(),
        engine_version="v0.2",
        total_score=total_score,
        subscores=subscores,
        weights_used=_default_outer_weights(),
        timing_inner_subscores=timing_inner
        or {dim: Decimal("0.5") for dim in TimingContextInnerDimension},
        timing_inner_weights_used=_default_timing_inner_weights(),
        tier=tier,
        tier_size_multiplier=multiplier,
        outcome=outcome,
        computed_at=_NOW,
    )


# ---------------------------------------------------------------------------
# derive_tier
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("score", "tier", "mult"),
    [
        (Decimal("0.99"), SetupQualityTier.S, Decimal("1.0")),
        (Decimal("0.75"), SetupQualityTier.S, Decimal("1.0")),
        (Decimal("0.7499"), SetupQualityTier.A, Decimal("0.7")),
        (Decimal("0.60"), SetupQualityTier.A, Decimal("0.7")),
        (Decimal("0.59"), SetupQualityTier.B, Decimal("0.4")),
        (Decimal("0.45"), SetupQualityTier.B, Decimal("0.4")),
        (Decimal("0.30"), SetupQualityTier.C, Decimal("0.2")),
        (Decimal("0.2999"), SetupQualityTier.REJECT, Decimal("0.0")),
        (Decimal("0.0"), SetupQualityTier.REJECT, Decimal("0.0")),
    ],
)
def test_derive_tier_boundary_cases(score: Decimal, tier: SetupQualityTier, mult: Decimal) -> None:
    derived_tier, derived_mult = derive_tier(
        score,
        thresholds=_default_tier_thresholds(),
        multipliers=_default_tier_size_multipliers(),
    )
    assert derived_tier == tier
    assert derived_mult == mult


def test_derive_tier_none_score_returns_reject() -> None:
    tier, mult = derive_tier(
        None,
        thresholds=_default_tier_thresholds(),
        multipliers=_default_tier_size_multipliers(),
    )
    assert tier == SetupQualityTier.REJECT
    assert mult == Decimal("0.0")


# ---------------------------------------------------------------------------
# ConfluenceScore validators
# ---------------------------------------------------------------------------


def test_confluence_score_round_trip_succeeds() -> None:
    score = _build_score()
    assert score.tier == SetupQualityTier.B
    assert score.outcome == ConfluenceScoreOutcome.SUCCESS
    assert score.engine_version == "v0.2"
    assert score.snapshot_id is not None


def test_confluence_score_total_out_of_range_rejected() -> None:
    with pytest.raises(ValueError, match="total_score must be in"):
        _build_score(total_score=Decimal("1.5"))


def test_confluence_score_subscore_out_of_range_rejected() -> None:
    subscores = _full_subscores()
    subscores[ConfluenceDimension.GEOMETRY] = Decimal("-0.1")
    with pytest.raises(ValueError, match="subscore"):
        _build_score(subscores=subscores)


def test_confluence_score_missing_dim_rejected() -> None:
    subscores = _full_subscores()
    subscores.pop(ConfluenceDimension.GEOMETRY)
    with pytest.raises(ValueError, match="subscores keys must be all 7"):
        _build_score(subscores=subscores)


def test_confluence_score_failed_outcome_requires_none_total() -> None:
    # Construct 4 degraded dims so the n_none gate accepts FAILED outcome
    subscores = _full_subscores()
    for dim in list(ConfluenceDimension)[:4]:
        subscores[dim] = None
    with pytest.raises(ValueError, match="FAILED outcome must have total_score=None"):
        _build_score(
            total_score=Decimal("0.5"),
            outcome=ConfluenceScoreOutcome.FAILED,
            subscores=subscores,
            tier=SetupQualityTier.REJECT,
            multiplier=Decimal("0"),
        )


def test_confluence_score_non_failed_outcome_with_none_total_rejected() -> None:
    # 1 degraded dim → DEGRADED outcome, but total_score=None should still be rejected
    subscores = _full_subscores()
    subscores[ConfluenceDimension.GEOMETRY] = None
    with pytest.raises(ValueError, match="non-FAILED outcome must have non-None"):
        _build_score(
            total_score=None,
            outcome=ConfluenceScoreOutcome.DEGRADED,
            subscores=subscores,
            tier=SetupQualityTier.REJECT,
            multiplier=Decimal("0"),
        )


def test_confluence_score_reject_tier_with_nonzero_multiplier_rejected() -> None:
    with pytest.raises(ValueError, match="REJECT tier requires tier_size_multiplier"):
        _build_score(
            total_score=Decimal("0.1"),
            outcome=ConfluenceScoreOutcome.SUCCESS,
            tier=SetupQualityTier.REJECT,
            multiplier=Decimal("0.5"),
        )


def test_confluence_score_naive_datetime_rejected() -> None:
    with pytest.raises(ValueError, match="computed_at must be timezone-aware"):
        ConfluenceScore(
            snapshot_id=uuid4(),
            engine_version="v0.2",
            total_score=Decimal("0.5"),
            subscores=_full_subscores(),
            weights_used=_default_outer_weights(),
            timing_inner_subscores={dim: Decimal("0.5") for dim in TimingContextInnerDimension},
            timing_inner_weights_used=_default_timing_inner_weights(),
            tier=SetupQualityTier.B,
            tier_size_multiplier=Decimal("0.4"),
            outcome=ConfluenceScoreOutcome.SUCCESS,
            computed_at=datetime(2026, 5, 7),
        )


def test_confluence_score_frozen_blocks_field_mutation() -> None:
    score = _build_score()
    with pytest.raises(ValueError):
        score.tier = SetupQualityTier.S


def test_confluence_score_timing_inner_all_none_rejected_when_outer_present() -> None:
    inner: dict[TimingContextInnerDimension, Decimal | None] = {
        dim: None for dim in TimingContextInnerDimension
    }
    with pytest.raises(ValueError, match="timing_inner_subscores"):
        _build_score(timing_inner=inner)


def test_location_group_dimensions_returns_three_dims() -> None:
    group = location_group_dimensions()
    assert ConfluenceDimension.HTF_PDA_OVERLAP in group
    assert ConfluenceDimension.KEY_LEVEL_PROXIMITY in group
    assert ConfluenceDimension.PD_ZONE in group
    assert len(group) == 3


def test_setup_quality_tier_string_values_stable() -> None:
    """Tier enum string values are part of the public ledger contract — must be stable."""
    assert SetupQualityTier.S.value == "S"
    assert SetupQualityTier.A.value == "A"
    assert SetupQualityTier.B.value == "B"
    assert SetupQualityTier.C.value == "C"
    assert SetupQualityTier.REJECT.value == "reject"
