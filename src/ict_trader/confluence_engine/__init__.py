"""Confluence engine v0.2 — deciding-layer scorer.

Public API surface (per `docs/m2/confluence_layer_contract.md` §3):

    ConfluenceEngine.evaluate(setup, snapshot, narrative, timing) -> ConfluenceScore

Plus configuration / value objects, atom quality_flag backfill helper, and
multi-instrument ordering helper for the orchestrator.
"""

from .backfill import backfill_atom_quality_flags
from .config import (
    DEFAULT_ENGINE_VERSION,
    BiasAlignmentConfig,
    ConfluenceConfigError,
    ConfluenceConfigTierThresholdInvalid,
    ConfluenceConfigVersionMismatch,
    ConfluenceConfigWeightsImbalance,
    ConfluenceEngineConfig,
    EcProximityConfig,
    EventConfluenceConfig,
    GeometryConfig,
    HtfPdaOverlapConfig,
    KeyLevelProximityConfig,
    KillzoneTierConfig,
    MacroWindowConfig,
    PdZoneConfig,
    QualityFlagBackfillConfig,
    TimingContextConfig,
)
from .engine import ConfluenceEngine
from .models import (
    ConfluenceDimension,
    ConfluenceScore,
    ConfluenceScoreOutcome,
    SetupQualityTier,
    TimingContextInnerDimension,
    derive_tier,
    location_group_dimensions,
)
from .ordering import order_candidates_for_risk

__all__ = [
    "DEFAULT_ENGINE_VERSION",
    "BiasAlignmentConfig",
    "ConfluenceConfigError",
    "ConfluenceConfigTierThresholdInvalid",
    "ConfluenceConfigVersionMismatch",
    "ConfluenceConfigWeightsImbalance",
    "ConfluenceDimension",
    "ConfluenceEngine",
    "ConfluenceEngineConfig",
    "ConfluenceScore",
    "ConfluenceScoreOutcome",
    "EcProximityConfig",
    "EventConfluenceConfig",
    "GeometryConfig",
    "HtfPdaOverlapConfig",
    "KeyLevelProximityConfig",
    "KillzoneTierConfig",
    "MacroWindowConfig",
    "PdZoneConfig",
    "QualityFlagBackfillConfig",
    "SetupQualityTier",
    "TimingContextConfig",
    "TimingContextInnerDimension",
    "backfill_atom_quality_flags",
    "derive_tier",
    "location_group_dimensions",
    "order_candidates_for_risk",
]
