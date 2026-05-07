"""Confluence engine v0.2 value objects.

per `docs/m2/confluence_layer_contract.md` §2A / §2B / §3.1A.

Patrick 2026-05-06 22:30 CST 锁:
    - 7 outer dimensions (Location 0.30 > event 0.20 = bias 0.20 > geometry 0.15 > timing 0.15)
    - timing_context 3 inner (macro 0.50 > killzone 0.33 > ec 0.17)
    - SetupQualityTier 5-tier (S/A/B/C/Reject) drives sizing multiplier
    - reject = 综合 score < 0.30; 不是 hard gate by single dimension (Patrick 弹性原则)
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..market_structure.models import EntityRef


class ConfluenceDimension(StrEnum):
    """7 outer scoring dimensions (v0.2 supersedes v0 5 dim)."""

    HTF_PDA_OVERLAP = "htf_pda_overlap"
    KEY_LEVEL_PROXIMITY = "key_level_proximity"
    PD_ZONE = "pd_zone"
    EVENT_CONFLUENCE = "event_confluence"
    BIAS_ALIGNMENT = "bias_alignment"
    GEOMETRY = "geometry"
    TIMING_CONTEXT = "timing_context"


class TimingContextInnerDimension(StrEnum):
    """timing_context 3 inner sub-dimensions (per §2A.2 / §4A.7)."""

    MACRO_WINDOW = "macro_window"
    KILLZONE_TIER = "killzone_tier"
    EC_PROXIMITY = "ec_proximity"


class SetupQualityTier(StrEnum):
    """5-tier setup quality classification (per §2B.1)."""

    S = "S"
    A = "A"
    B = "B"
    C = "C"
    REJECT = "reject"


class ConfluenceScoreOutcome(StrEnum):
    """Outcome classification used in metric labels."""

    SUCCESS = "success"  # 0 dim degraded
    DEGRADED = "degraded"  # 1..min_dims-1 dim degraded; total_score still computed
    FAILED = "failed"  # >= 4 dim degraded (default min_dims=4); total_score=None


_LOCATION_GROUP: frozenset[ConfluenceDimension] = frozenset(
    {
        ConfluenceDimension.HTF_PDA_OVERLAP,
        ConfluenceDimension.KEY_LEVEL_PROXIMITY,
        ConfluenceDimension.PD_ZONE,
    }
)


class ConfluenceScore(BaseModel):
    """v0.2 deciding-layer score — frozen value object.

    Carries 7 outer subscores + 3 inner timing subscores + tier + tier_size_multiplier
    + htf_authority_evidence chain (per §2C.3) + ledger fields.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    setup_decision_id: UUID | None = None
    snapshot_id: UUID
    plan_id: UUID | None = None
    engine_version: str = Field(min_length=1, max_length=32)

    total_score: Decimal | None
    subscores: dict[ConfluenceDimension, Decimal | None]
    weights_used: dict[ConfluenceDimension, Decimal]

    timing_inner_subscores: dict[TimingContextInnerDimension, Decimal | None] = Field(
        default_factory=dict
    )
    timing_inner_weights_used: dict[TimingContextInnerDimension, Decimal] = Field(
        default_factory=dict
    )

    tier: SetupQualityTier
    tier_size_multiplier: Decimal

    evidence: list[EntityRef] = Field(default_factory=list)
    htf_authority_evidence: dict[ConfluenceDimension, list[EntityRef]] = Field(
        default_factory=dict
    )
    degraded_dimensions: list[ConfluenceDimension] = Field(default_factory=list)
    fail_reasons: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    outcome: ConfluenceScoreOutcome
    computed_at: datetime

    @field_validator("computed_at")
    @classmethod
    def _require_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("computed_at must be timezone-aware")
        return value

    @field_validator("total_score")
    @classmethod
    def _validate_total_range(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return None
        if value < Decimal("0") or value > Decimal("1"):
            raise ValueError(f"total_score must be in [0, 1] or None; got {value}")
        return value

    @field_validator("tier_size_multiplier")
    @classmethod
    def _validate_multiplier_range(cls, value: Decimal) -> Decimal:
        if value < Decimal("0") or value > Decimal("1"):
            raise ValueError(f"tier_size_multiplier must be in [0, 1]; got {value}")
        return value

    @field_validator("subscores")
    @classmethod
    def _validate_subscore_range(
        cls, value: dict[ConfluenceDimension, Decimal | None]
    ) -> dict[ConfluenceDimension, Decimal | None]:
        for dim, sub in value.items():
            if sub is None:
                continue
            if sub < Decimal("0") or sub > Decimal("1"):
                raise ValueError(f"subscore[{dim}] must be in [0, 1] or None; got {sub}")
        return value

    @field_validator("timing_inner_subscores")
    @classmethod
    def _validate_inner_range(
        cls, value: dict[TimingContextInnerDimension, Decimal | None]
    ) -> dict[TimingContextInnerDimension, Decimal | None]:
        for dim, sub in value.items():
            if sub is None:
                continue
            if sub < Decimal("0") or sub > Decimal("1"):
                raise ValueError(f"timing_inner_subscores[{dim}] must be in [0, 1]; got {sub}")
        return value

    @model_validator(mode="after")
    def _validate_consistency(self) -> ConfluenceScore:
        expected = set(ConfluenceDimension)
        actual = set(self.subscores.keys())
        if actual != expected:
            raise ValueError(
                f"subscores keys must be all 7 ConfluenceDimension; got {actual}"
            )
        if set(self.weights_used.keys()) != expected:
            raise ValueError("weights_used must contain all 7 ConfluenceDimension keys")

        n_none = sum(1 for v in self.subscores.values() if v is None)
        if n_none == 0 and self.outcome != ConfluenceScoreOutcome.SUCCESS:
            raise ValueError("0 degraded dims but outcome != SUCCESS")
        if self.outcome == ConfluenceScoreOutcome.FAILED and self.total_score is not None:
            raise ValueError("FAILED outcome must have total_score=None")
        if self.outcome != ConfluenceScoreOutcome.FAILED and self.total_score is None:
            raise ValueError("non-FAILED outcome must have non-None total_score")

        # tier consistency with the multiplier we recorded — caller passed both.
        if self.tier == SetupQualityTier.REJECT and self.tier_size_multiplier != Decimal("0"):
            raise ValueError("REJECT tier requires tier_size_multiplier == 0")

        # timing_inner: if outer timing_context non-None, expect at least one
        # inner non-None (with normalized weights summing > 0).
        outer_timing = self.subscores.get(ConfluenceDimension.TIMING_CONTEXT)
        if outer_timing is not None and self.timing_inner_subscores:
            non_none = [v for v in self.timing_inner_subscores.values() if v is not None]
            if not non_none:
                raise ValueError(
                    "timing_context outer non-None but all timing_inner_subscores are None"
                )
        return self


def derive_tier(
    total_score: Decimal | None,
    *,
    thresholds: dict[SetupQualityTier, Decimal],
    multipliers: dict[SetupQualityTier, Decimal],
) -> tuple[SetupQualityTier, Decimal]:
    """Map a total_score into (tier, tier_size_multiplier).

    Per §2B.3:
        total_score is None  → REJECT, multiplier=0  (FAILED outcome → reject)
        score >= S threshold → S
        score >= A threshold → A
        score >= B threshold → B
        score >= C threshold → C
        score <  C threshold → REJECT
    """
    if total_score is None:
        return SetupQualityTier.REJECT, multipliers[SetupQualityTier.REJECT]
    if total_score >= thresholds[SetupQualityTier.S]:
        return SetupQualityTier.S, multipliers[SetupQualityTier.S]
    if total_score >= thresholds[SetupQualityTier.A]:
        return SetupQualityTier.A, multipliers[SetupQualityTier.A]
    if total_score >= thresholds[SetupQualityTier.B]:
        return SetupQualityTier.B, multipliers[SetupQualityTier.B]
    if total_score >= thresholds[SetupQualityTier.C]:
        return SetupQualityTier.C, multipliers[SetupQualityTier.C]
    return SetupQualityTier.REJECT, multipliers[SetupQualityTier.REJECT]


def location_group_dimensions() -> frozenset[ConfluenceDimension]:
    """The 3 LocationGroup dimensions (§2A — Patrick 位置 group)."""
    return _LOCATION_GROUP


__all__ = [
    "ConfluenceDimension",
    "ConfluenceScore",
    "ConfluenceScoreOutcome",
    "SetupQualityTier",
    "TimingContextInnerDimension",
    "derive_tier",
    "location_group_dimensions",
]
