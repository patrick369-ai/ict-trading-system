"""Confluence engine v0.2 configuration.

Loads `config/confluence_weights.yaml` per §5A and validates engine_version_pin,
weight sums, tier ordering, and timing inner weights at engine init time.

Validation surfaces typed exceptions so callers can distinguish corruption
modes (per §5A.4):
    ConfluenceConfigVersionMismatch  — yaml engine_version_pin != engine code v
    ConfluenceConfigWeightsImbalance — outer or inner weights sum != 1.0
    ConfluenceConfigTierThresholdInvalid — tier thresholds not strictly desc
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from ..data_pipeline.models import Timeframe
from .models import ConfluenceDimension, SetupQualityTier, TimingContextInnerDimension

logger = logging.getLogger(__name__)

DEFAULT_ENGINE_VERSION = "v0.2"
WEIGHT_TOLERANCE = Decimal("0.0001")


class ConfluenceConfigError(ValueError):
    """Base class for confluence config validation errors."""


class ConfluenceConfigVersionMismatch(ConfluenceConfigError):  # noqa: N818 — spec §5A.4 names
    """yaml `engine_version_pin` does not match engine code default."""


class ConfluenceConfigWeightsImbalance(ConfluenceConfigError):  # noqa: N818
    """Weights do not sum to 1.0 within tolerance."""


class ConfluenceConfigTierThresholdInvalid(ConfluenceConfigError):  # noqa: N818
    """tier thresholds violate strict descending order (S > A > B > C > 0)."""


_TF_LABEL_TO_ENUM: dict[str, Timeframe] = {
    "M1": Timeframe.M1,
    "M5": Timeframe.M5,
    "M15": Timeframe.M15,
    "H1": Timeframe.H1,
    "H4": Timeframe.H4,
    "D1": Timeframe.D1,
}


def timeframe_label_to_enum(label: str) -> Timeframe:
    """Map yaml-style label (`"H1"`) to Timeframe enum (`Timeframe.H1`)."""
    if label not in _TF_LABEL_TO_ENUM:
        raise ConfluenceConfigError(
            f"unknown timeframe label {label!r}; "
            f"expected one of {sorted(_TF_LABEL_TO_ENUM.keys())}"
        )
    return _TF_LABEL_TO_ENUM[label]


# ---------------------------------------------------------------------------
# Per-dimension config dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HtfPdaOverlapConfig:
    htf_timeframes: tuple[Timeframe, ...] = (Timeframe.M15, Timeframe.H1, Timeframe.H4)
    full_overlap_score: Decimal = Decimal("1.0")
    two_tf_score: Decimal = Decimal("0.7")
    one_tf_score: Decimal = Decimal("0.4")
    zero_tf_score: Decimal = Decimal("0.1")


@dataclass(frozen=True, slots=True)
class KeyLevelProximityConfig:
    too_close_atr_threshold: Decimal = Decimal("0.25")
    too_far_atr_threshold: Decimal = Decimal("2.0")
    atr_timeframe: Timeframe = Timeframe.H1


@dataclass(frozen=True, slots=True)
class PdZoneConfig:
    dealing_range_tf: Timeframe = Timeframe.H4
    equilibrium_band: Decimal = Decimal("0.05")


@dataclass(frozen=True, slots=True)
class EventConfluenceConfig:
    recent_events_lookback_bars: int = 20
    weight_per_event: dict[str, Decimal] = field(
        default_factory=lambda: {
            "liquidity_sweep_with_reversal": Decimal("0.25"),
            "inducement_swept": Decimal("0.25"),
            "mss_confirmed_same_direction": Decimal("0.20"),
            "cisd_present": Decimal("0.15"),
            "displacement_recent": Decimal("0.10"),
            "bos_recent": Decimal("0.05"),
        }
    )


@dataclass(frozen=True, slots=True)
class BiasAlignmentConfig:
    bias_confidence_low_threshold: Decimal = Decimal("0.4")
    bias_confidence_high_threshold: Decimal = Decimal("0.7")
    tier_priority: tuple[str, ...] = ("intraday", "session", "daily", "weekly")


@dataclass(frozen=True, slots=True)
class GeometryConfig:
    zone_too_wide_ticks: int = 40
    zone_too_narrow_ticks: int = 2
    freshness_max_bars_since_formed: int = 50
    default_tick_size: Decimal = Decimal("0.25")
    ote_sweet_spot: Decimal = Decimal("0.705")
    ote_tight_band: Decimal = Decimal("0.05")
    ote_loose_band: Decimal = Decimal("0.15")


@dataclass(frozen=True, slots=True)
class MacroWindowConfig:
    active_score: Decimal = Decimal("1.0")
    inactive_score: Decimal = Decimal("0.3")
    unknown_score: Decimal | None = None


@dataclass(frozen=True, slots=True)
class KillzoneTierConfig:
    ny_am_score: Decimal = Decimal("1.0")
    london_score: Decimal = Decimal("0.8")
    ny_pm_score: Decimal = Decimal("0.6")
    asia_score: Decimal = Decimal("0.3")
    dead_zone_score: Decimal = Decimal("0.1")
    unknown_score: Decimal | None = None


@dataclass(frozen=True, slots=True)
class EcProximityConfig:
    far_hours_threshold: Decimal = Decimal("24")
    near_hours_threshold: Decimal = Decimal("1")
    medium_hours_threshold: Decimal = Decimal("6")
    far_score: Decimal = Decimal("1.0")
    medium_score: Decimal = Decimal("0.6")
    near_score: Decimal = Decimal("0.3")
    very_near_score: Decimal = Decimal("0.0")
    unknown_score: Decimal | None = None


@dataclass(frozen=True, slots=True)
class TimingContextConfig:
    macro_window: MacroWindowConfig = field(default_factory=MacroWindowConfig)
    killzone_tier: KillzoneTierConfig = field(default_factory=KillzoneTierConfig)
    ec_proximity: EcProximityConfig = field(default_factory=EcProximityConfig)


@dataclass(frozen=True, slots=True)
class QualityFlagBackfillConfig:
    enabled: bool = True
    htf_aligned_threshold: Decimal = Decimal("0.6")
    at_htf_pda_when_overlap_count_ge: int = 2


# ---------------------------------------------------------------------------
# Top-level engine config
# ---------------------------------------------------------------------------


def _default_outer_weights() -> dict[ConfluenceDimension, Decimal]:
    return {
        ConfluenceDimension.HTF_PDA_OVERLAP: Decimal("0.10"),
        ConfluenceDimension.KEY_LEVEL_PROXIMITY: Decimal("0.10"),
        ConfluenceDimension.PD_ZONE: Decimal("0.10"),
        ConfluenceDimension.EVENT_CONFLUENCE: Decimal("0.20"),
        ConfluenceDimension.BIAS_ALIGNMENT: Decimal("0.20"),
        ConfluenceDimension.GEOMETRY: Decimal("0.15"),
        ConfluenceDimension.TIMING_CONTEXT: Decimal("0.15"),
    }


def _default_timing_inner_weights() -> dict[TimingContextInnerDimension, Decimal]:
    return {
        TimingContextInnerDimension.MACRO_WINDOW: Decimal("0.50"),
        TimingContextInnerDimension.KILLZONE_TIER: Decimal("0.33"),
        TimingContextInnerDimension.EC_PROXIMITY: Decimal("0.17"),
    }


def _default_tier_thresholds() -> dict[SetupQualityTier, Decimal]:
    return {
        SetupQualityTier.S: Decimal("0.75"),
        SetupQualityTier.A: Decimal("0.60"),
        SetupQualityTier.B: Decimal("0.45"),
        SetupQualityTier.C: Decimal("0.30"),
    }


def _default_tier_size_multipliers() -> dict[SetupQualityTier, Decimal]:
    return {
        SetupQualityTier.S: Decimal("1.0"),
        SetupQualityTier.A: Decimal("0.7"),
        SetupQualityTier.B: Decimal("0.4"),
        SetupQualityTier.C: Decimal("0.2"),
        SetupQualityTier.REJECT: Decimal("0.0"),
    }


@dataclass(frozen=True, slots=True)
class ConfluenceEngineConfig:
    """v0.2 engine config — loaded from `config/confluence_weights.yaml`."""

    engine_version: str = DEFAULT_ENGINE_VERSION
    weights: dict[ConfluenceDimension, Decimal] = field(default_factory=_default_outer_weights)
    timing_inner_weights: dict[TimingContextInnerDimension, Decimal] = field(
        default_factory=_default_timing_inner_weights
    )
    min_dimensions_required: int = 4
    tier_thresholds: dict[SetupQualityTier, Decimal] = field(
        default_factory=_default_tier_thresholds
    )
    tier_size_multipliers: dict[SetupQualityTier, Decimal] = field(
        default_factory=_default_tier_size_multipliers
    )

    htf_pda_overlap: HtfPdaOverlapConfig = field(default_factory=HtfPdaOverlapConfig)
    key_level_proximity: KeyLevelProximityConfig = field(default_factory=KeyLevelProximityConfig)
    pd_zone: PdZoneConfig = field(default_factory=PdZoneConfig)
    event_confluence: EventConfluenceConfig = field(default_factory=EventConfluenceConfig)
    bias_alignment: BiasAlignmentConfig = field(default_factory=BiasAlignmentConfig)
    geometry: GeometryConfig = field(default_factory=GeometryConfig)
    timing_context: TimingContextConfig = field(default_factory=TimingContextConfig)
    quality_flag_backfill: QualityFlagBackfillConfig = field(
        default_factory=QualityFlagBackfillConfig
    )

    @classmethod
    def from_yaml(cls, path: Path | str) -> ConfluenceEngineConfig:
        """Load + validate yaml; raise ConfluenceConfigError on any defect."""
        path = Path(path)
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ConfluenceConfigError(
                f"{path}: root yaml node must be a mapping; got {type(raw).__name__}"
            )
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> ConfluenceEngineConfig:
        version = str(raw.get("engine_version_pin", "")).strip()
        if version != DEFAULT_ENGINE_VERSION:
            raise ConfluenceConfigVersionMismatch(
                f"engine_version_pin={version!r}; expected {DEFAULT_ENGINE_VERSION!r}"
            )

        outer_weights = _parse_outer_weights(raw.get("weights", {}))
        inner_weights = _parse_inner_weights(raw.get("timing_inner_weights", {}))

        graceful = raw.get("graceful_degrade", {}) or {}
        min_dims = int(graceful.get("min_dimensions_required", 4))
        if not 1 <= min_dims <= 7:
            raise ConfluenceConfigError(
                f"min_dimensions_required must be in [1, 7]; got {min_dims}"
            )

        tier_thresholds = _parse_tier_thresholds(raw.get("tier_thresholds", {}))
        tier_multipliers = _parse_tier_multipliers(raw.get("tier_size_multipliers", {}))

        # Patrick priority warn-only check (per §2A.5 invariant 16):
        loc_sum = (
            outer_weights[ConfluenceDimension.HTF_PDA_OVERLAP]
            + outer_weights[ConfluenceDimension.KEY_LEVEL_PROXIMITY]
            + outer_weights[ConfluenceDimension.PD_ZONE]
        )
        if loc_sum < outer_weights[ConfluenceDimension.EVENT_CONFLUENCE]:
            logger.warning(
                "Patrick priority ordering violated: location group sum %s < event %s",
                loc_sum,
                outer_weights[ConfluenceDimension.EVENT_CONFLUENCE],
            )
        if loc_sum < outer_weights[ConfluenceDimension.BIAS_ALIGNMENT]:
            logger.warning(
                "Patrick priority ordering violated: location group sum %s < bias %s",
                loc_sum,
                outer_weights[ConfluenceDimension.BIAS_ALIGNMENT],
            )

        htf_raw = raw.get("htf_pda_overlap", {}) or {}
        htf_tfs = tuple(
            timeframe_label_to_enum(tf) for tf in htf_raw.get("htf_timeframes", ["M15", "H1", "H4"])
        )
        htf_cfg = HtfPdaOverlapConfig(
            htf_timeframes=htf_tfs,
            full_overlap_score=_dec(htf_raw.get("full_overlap_score", "1.0")),
            two_tf_score=_dec(htf_raw.get("two_tf_score", "0.7")),
            one_tf_score=_dec(htf_raw.get("one_tf_score", "0.4")),
            zero_tf_score=_dec(htf_raw.get("zero_tf_score", "0.1")),
        )

        kl_raw = raw.get("key_level_proximity", {}) or {}
        kl_cfg = KeyLevelProximityConfig(
            too_close_atr_threshold=_dec(kl_raw.get("too_close_atr_threshold", "0.25")),
            too_far_atr_threshold=_dec(kl_raw.get("too_far_atr_threshold", "2.0")),
            atr_timeframe=timeframe_label_to_enum(kl_raw.get("atr_timeframe", "H1")),
        )

        pd_raw = raw.get("pd_zone", {}) or {}
        pd_cfg = PdZoneConfig(
            dealing_range_tf=timeframe_label_to_enum(pd_raw.get("dealing_range_tf", "H4")),
            equilibrium_band=_dec(pd_raw.get("equilibrium_band", "0.05")),
        )

        ev_raw = raw.get("event_confluence", {}) or {}
        ev_weights = {
            key: _dec(val) for key, val in (ev_raw.get("weight_per_event", {}) or {}).items()
        }
        ev_cfg = EventConfluenceConfig(
            recent_events_lookback_bars=int(ev_raw.get("recent_events_lookback_bars", 20)),
            weight_per_event=ev_weights or EventConfluenceConfig().weight_per_event,
        )

        bias_raw = raw.get("bias_alignment", {}) or {}
        bias_cfg = BiasAlignmentConfig(
            bias_confidence_low_threshold=_dec(bias_raw.get("bias_confidence_low_threshold", "0.4")),
            bias_confidence_high_threshold=_dec(
                bias_raw.get("bias_confidence_high_threshold", "0.7")
            ),
            tier_priority=tuple(
                bias_raw.get("tier_priority", ["intraday", "session", "daily", "weekly"])
            ),
        )

        geo_raw = raw.get("geometry", {}) or {}
        geo_cfg = GeometryConfig(
            zone_too_wide_ticks=int(geo_raw.get("zone_too_wide_ticks", 40)),
            zone_too_narrow_ticks=int(geo_raw.get("zone_too_narrow_ticks", 2)),
            freshness_max_bars_since_formed=int(geo_raw.get("freshness_max_bars_since_formed", 50)),
            default_tick_size=_dec(geo_raw.get("default_tick_size", "0.25")),
            ote_sweet_spot=_dec(geo_raw.get("ote_sweet_spot", "0.705")),
            ote_tight_band=_dec(geo_raw.get("ote_tight_band", "0.05")),
            ote_loose_band=_dec(geo_raw.get("ote_loose_band", "0.15")),
        )

        timing_cfg = _parse_timing_context_config(raw.get("timing_context", {}) or {})

        backfill_raw = raw.get("quality_flag_backfill", {}) or {}
        backfill_cfg = QualityFlagBackfillConfig(
            enabled=bool(backfill_raw.get("enabled", True)),
            htf_aligned_threshold=_dec(backfill_raw.get("htf_aligned_threshold", "0.6")),
            at_htf_pda_when_overlap_count_ge=int(
                backfill_raw.get("at_htf_pda_when_overlap_count_ge", 2)
            ),
        )

        return cls(
            engine_version=DEFAULT_ENGINE_VERSION,
            weights=outer_weights,
            timing_inner_weights=inner_weights,
            min_dimensions_required=min_dims,
            tier_thresholds=tier_thresholds,
            tier_size_multipliers=tier_multipliers,
            htf_pda_overlap=htf_cfg,
            key_level_proximity=kl_cfg,
            pd_zone=pd_cfg,
            event_confluence=ev_cfg,
            bias_alignment=bias_cfg,
            geometry=geo_cfg,
            timing_context=timing_cfg,
            quality_flag_backfill=backfill_cfg,
        )


def _dec(value: Any) -> Decimal:
    """Cast yaml-loaded value (typically str, occasionally int/float) to Decimal."""
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _parse_outer_weights(raw: Any) -> dict[ConfluenceDimension, Decimal]:
    if not isinstance(raw, dict):
        raise ConfluenceConfigError(f"weights must be a mapping; got {type(raw).__name__}")
    parsed: dict[ConfluenceDimension, Decimal] = {}
    for key, value in raw.items():
        try:
            dim = ConfluenceDimension(key)
        except ValueError as exc:
            raise ConfluenceConfigError(f"unknown weights key {key!r}") from exc
        weight = _dec(value)
        if weight < 0:
            raise ConfluenceConfigError(f"weight {key} must be >= 0; got {weight}")
        parsed[dim] = weight
    missing = set(ConfluenceDimension) - set(parsed.keys())
    if missing:
        raise ConfluenceConfigError(
            f"weights missing dimensions: {sorted(d.value for d in missing)}"
        )
    total = sum(parsed.values(), Decimal("0"))
    if abs(total - Decimal("1.0")) > WEIGHT_TOLERANCE:
        raise ConfluenceConfigWeightsImbalance(
            f"outer weights sum to {total}; expected 1.0 (tolerance {WEIGHT_TOLERANCE})"
        )
    return parsed


def _parse_inner_weights(raw: Any) -> dict[TimingContextInnerDimension, Decimal]:
    if not isinstance(raw, dict):
        raise ConfluenceConfigError(
            f"timing_inner_weights must be a mapping; got {type(raw).__name__}"
        )
    parsed: dict[TimingContextInnerDimension, Decimal] = {}
    for key, value in raw.items():
        try:
            inner = TimingContextInnerDimension(key)
        except ValueError as exc:
            raise ConfluenceConfigError(f"unknown timing_inner_weights key {key!r}") from exc
        weight = _dec(value)
        if weight < 0:
            raise ConfluenceConfigError(f"inner weight {key} must be >= 0; got {weight}")
        parsed[inner] = weight
    missing = set(TimingContextInnerDimension) - set(parsed.keys())
    if missing:
        raise ConfluenceConfigError(
            f"timing_inner_weights missing dimensions: {sorted(d.value for d in missing)}"
        )
    total = sum(parsed.values(), Decimal("0"))
    if abs(total - Decimal("1.0")) > WEIGHT_TOLERANCE:
        raise ConfluenceConfigWeightsImbalance(
            f"timing_inner_weights sum to {total}; expected 1.0"
        )
    return parsed


def _parse_tier_thresholds(raw: Any) -> dict[SetupQualityTier, Decimal]:
    if not isinstance(raw, dict):
        raise ConfluenceConfigError(
            f"tier_thresholds must be a mapping; got {type(raw).__name__}"
        )
    parsed: dict[SetupQualityTier, Decimal] = {}
    expected_keys = {SetupQualityTier.S, SetupQualityTier.A, SetupQualityTier.B, SetupQualityTier.C}
    for key, value in raw.items():
        try:
            tier = SetupQualityTier(key)
        except ValueError as exc:
            raise ConfluenceConfigError(f"unknown tier_thresholds key {key!r}") from exc
        if tier == SetupQualityTier.REJECT:
            raise ConfluenceConfigError(
                "tier_thresholds must not include REJECT (reject = score < C threshold)"
            )
        parsed[tier] = _dec(value)
    if set(parsed.keys()) != expected_keys:
        raise ConfluenceConfigError(
            f"tier_thresholds must have exactly {sorted(t.value for t in expected_keys)}"
        )
    s = parsed[SetupQualityTier.S]
    a = parsed[SetupQualityTier.A]
    b = parsed[SetupQualityTier.B]
    c = parsed[SetupQualityTier.C]
    if not (s > a > b > c > Decimal("0")):
        raise ConfluenceConfigTierThresholdInvalid(
            f"tier thresholds must satisfy S > A > B > C > 0; got S={s} A={a} B={b} C={c}"
        )
    return parsed


def _parse_tier_multipliers(raw: Any) -> dict[SetupQualityTier, Decimal]:
    if not isinstance(raw, dict):
        raise ConfluenceConfigError(
            f"tier_size_multipliers must be a mapping; got {type(raw).__name__}"
        )
    parsed: dict[SetupQualityTier, Decimal] = {}
    for key, value in raw.items():
        try:
            tier = SetupQualityTier(key)
        except ValueError as exc:
            raise ConfluenceConfigError(f"unknown tier_size_multipliers key {key!r}") from exc
        mult = _dec(value)
        if mult < 0 or mult > 1:
            raise ConfluenceConfigError(
                f"tier_size_multipliers[{key}] must be in [0, 1]; got {mult}"
            )
        parsed[tier] = mult
    expected = set(SetupQualityTier)
    if set(parsed.keys()) != expected:
        raise ConfluenceConfigError(
            f"tier_size_multipliers must have all 5 tiers; got {sorted(t.value for t in parsed)}"
        )
    return parsed


def _parse_timing_context_config(raw: dict[str, Any]) -> TimingContextConfig:
    macro_raw = raw.get("macro_window", {}) or {}
    macro = MacroWindowConfig(
        active_score=_dec(macro_raw.get("active_score", "1.0")),
        inactive_score=_dec(macro_raw.get("inactive_score", "0.3")),
        unknown_score=_optional_dec(macro_raw.get("unknown_score")),
    )

    kz_raw = raw.get("killzone_tier", {}) or {}
    kz = KillzoneTierConfig(
        ny_am_score=_dec(kz_raw.get("ny_am_score", "1.0")),
        london_score=_dec(kz_raw.get("london_score", "0.8")),
        ny_pm_score=_dec(kz_raw.get("ny_pm_score", "0.6")),
        asia_score=_dec(kz_raw.get("asia_score", "0.3")),
        dead_zone_score=_dec(kz_raw.get("dead_zone_score", "0.1")),
        unknown_score=_optional_dec(kz_raw.get("unknown_score")),
    )

    ec_raw = raw.get("ec_proximity", {}) or {}
    ec = EcProximityConfig(
        far_hours_threshold=_dec(ec_raw.get("far_hours_threshold", "24")),
        near_hours_threshold=_dec(ec_raw.get("near_hours_threshold", "1")),
        medium_hours_threshold=_dec(ec_raw.get("medium_hours_threshold", "6")),
        far_score=_dec(ec_raw.get("far_score", "1.0")),
        medium_score=_dec(ec_raw.get("medium_score", "0.6")),
        near_score=_dec(ec_raw.get("near_score", "0.3")),
        very_near_score=_dec(ec_raw.get("very_near_score", "0.0")),
        unknown_score=_optional_dec(ec_raw.get("unknown_score")),
    )
    return TimingContextConfig(macro_window=macro, killzone_tier=kz, ec_proximity=ec)


def _optional_dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    return _dec(value)


__all__ = [
    "DEFAULT_ENGINE_VERSION",
    "WEIGHT_TOLERANCE",
    "BiasAlignmentConfig",
    "ConfluenceConfigError",
    "ConfluenceConfigTierThresholdInvalid",
    "ConfluenceConfigVersionMismatch",
    "ConfluenceConfigWeightsImbalance",
    "ConfluenceEngineConfig",
    "EcProximityConfig",
    "EventConfluenceConfig",
    "GeometryConfig",
    "HtfPdaOverlapConfig",
    "KeyLevelProximityConfig",
    "KillzoneTierConfig",
    "MacroWindowConfig",
    "PdZoneConfig",
    "QualityFlagBackfillConfig",
    "TimingContextConfig",
    "timeframe_label_to_enum",
]
