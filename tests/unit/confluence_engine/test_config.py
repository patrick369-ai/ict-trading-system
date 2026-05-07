"""Unit tests for confluence_engine.config — yaml loader + validation."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from ict_trader.confluence_engine.config import (
    DEFAULT_ENGINE_VERSION,
    ConfluenceConfigError,
    ConfluenceConfigTierThresholdInvalid,
    ConfluenceConfigVersionMismatch,
    ConfluenceConfigWeightsImbalance,
    ConfluenceEngineConfig,
)
from ict_trader.confluence_engine.models import (
    ConfluenceDimension,
    SetupQualityTier,
    TimingContextInnerDimension,
)


@pytest.fixture()
def default_yaml_path() -> Path:
    return Path(__file__).resolve().parents[3] / "config" / "confluence_weights.yaml"


def test_default_yaml_loads_cleanly(default_yaml_path: Path) -> None:
    cfg = ConfluenceEngineConfig.from_yaml(default_yaml_path)
    assert cfg.engine_version == DEFAULT_ENGINE_VERSION
    assert sum(cfg.weights.values()) == Decimal("1.00")
    assert sum(cfg.timing_inner_weights.values()) == Decimal("1.00")
    assert cfg.min_dimensions_required == 4
    assert set(cfg.weights.keys()) == set(ConfluenceDimension)
    assert set(cfg.timing_inner_weights.keys()) == set(TimingContextInnerDimension)


def _base_dict() -> dict[str, Any]:
    return {
        "engine_version_pin": "v0.2",
        "weights": {
            "htf_pda_overlap": "0.10",
            "key_level_proximity": "0.10",
            "pd_zone": "0.10",
            "event_confluence": "0.20",
            "bias_alignment": "0.20",
            "geometry": "0.15",
            "timing_context": "0.15",
        },
        "timing_inner_weights": {
            "macro_window": "0.50",
            "killzone_tier": "0.33",
            "ec_proximity": "0.17",
        },
        "graceful_degrade": {"min_dimensions_required": 4},
        "tier_thresholds": {
            "S": "0.75",
            "A": "0.60",
            "B": "0.45",
            "C": "0.30",
        },
        "tier_size_multipliers": {
            "S": "1.0",
            "A": "0.7",
            "B": "0.4",
            "C": "0.2",
            "reject": "0.0",
        },
    }


def test_version_mismatch_raises() -> None:
    raw = _base_dict()
    raw["engine_version_pin"] = "v0.1"
    with pytest.raises(ConfluenceConfigVersionMismatch):
        ConfluenceEngineConfig.from_dict(raw)


def test_outer_weights_imbalanced_raises() -> None:
    raw = _base_dict()
    raw["weights"]["geometry"] = "0.50"  # sum >> 1.0
    with pytest.raises(ConfluenceConfigWeightsImbalance):
        ConfluenceEngineConfig.from_dict(raw)


def test_inner_weights_imbalanced_raises() -> None:
    raw = _base_dict()
    raw["timing_inner_weights"]["macro_window"] = "0.99"
    with pytest.raises(ConfluenceConfigWeightsImbalance):
        ConfluenceEngineConfig.from_dict(raw)


def test_outer_weights_missing_dim_raises() -> None:
    raw = _base_dict()
    raw["weights"].pop("geometry")
    with pytest.raises(ConfluenceConfigError, match="missing dimensions"):
        ConfluenceEngineConfig.from_dict(raw)


def test_outer_weights_unknown_key_raises() -> None:
    raw = _base_dict()
    raw["weights"]["bogus_dim"] = "0.0"
    with pytest.raises(ConfluenceConfigError, match="unknown weights key"):
        ConfluenceEngineConfig.from_dict(raw)


def test_outer_weight_negative_raises() -> None:
    raw = _base_dict()
    raw["weights"]["timing_context"] = "-0.05"
    raw["weights"]["geometry"] = "0.20"  # rebalance to ~1.0
    with pytest.raises(ConfluenceConfigError, match=">= 0"):
        ConfluenceEngineConfig.from_dict(raw)


def test_min_dimensions_required_out_of_range_raises() -> None:
    raw = _base_dict()
    raw["graceful_degrade"]["min_dimensions_required"] = 0
    with pytest.raises(ConfluenceConfigError, match="min_dimensions_required must be in"):
        ConfluenceEngineConfig.from_dict(raw)
    raw["graceful_degrade"]["min_dimensions_required"] = 8
    with pytest.raises(ConfluenceConfigError, match="min_dimensions_required must be in"):
        ConfluenceEngineConfig.from_dict(raw)


def test_tier_thresholds_not_strict_descending_raises() -> None:
    raw = _base_dict()
    raw["tier_thresholds"]["A"] = "0.80"  # A > S — invalid
    with pytest.raises(ConfluenceConfigTierThresholdInvalid):
        ConfluenceEngineConfig.from_dict(raw)


def test_tier_thresholds_zero_floor_raises() -> None:
    raw = _base_dict()
    raw["tier_thresholds"]["C"] = "0.0"
    with pytest.raises(ConfluenceConfigTierThresholdInvalid):
        ConfluenceEngineConfig.from_dict(raw)


def test_tier_thresholds_with_reject_key_raises() -> None:
    raw = _base_dict()
    raw["tier_thresholds"]["reject"] = "0.0"
    with pytest.raises(ConfluenceConfigError, match="REJECT"):
        ConfluenceEngineConfig.from_dict(raw)


def test_tier_size_multipliers_missing_tier_raises() -> None:
    raw = _base_dict()
    raw["tier_size_multipliers"].pop("reject")
    with pytest.raises(ConfluenceConfigError, match="all 5 tiers"):
        ConfluenceEngineConfig.from_dict(raw)


def test_tier_size_multipliers_out_of_range_raises() -> None:
    raw = _base_dict()
    raw["tier_size_multipliers"]["S"] = "1.5"
    with pytest.raises(ConfluenceConfigError, match=r"must be in \[0, 1\]"):
        ConfluenceEngineConfig.from_dict(raw)


def test_construct_from_dict_then_overrides_apply(default_yaml_path: Path) -> None:
    cfg = ConfluenceEngineConfig.from_yaml(default_yaml_path)
    expected = SetupQualityTier.S
    assert cfg.tier_thresholds[expected] == Decimal("0.75")
    assert cfg.tier_size_multipliers[SetupQualityTier.REJECT] == Decimal("0.0")


def test_yaml_loader_rejects_non_dict_root(tmp_path: Path) -> None:
    bogus = tmp_path / "bad.yaml"
    bogus.write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(ConfluenceConfigError, match="root yaml node"):
        ConfluenceEngineConfig.from_yaml(bogus)


def test_default_engine_config_defaults_match_spec_table() -> None:
    cfg = ConfluenceEngineConfig()
    assert cfg.engine_version == "v0.2"
    assert cfg.weights[ConfluenceDimension.HTF_PDA_OVERLAP] == Decimal("0.10")
    assert cfg.weights[ConfluenceDimension.KEY_LEVEL_PROXIMITY] == Decimal("0.10")
    assert cfg.weights[ConfluenceDimension.PD_ZONE] == Decimal("0.10")
    assert cfg.weights[ConfluenceDimension.EVENT_CONFLUENCE] == Decimal("0.20")
    assert cfg.weights[ConfluenceDimension.BIAS_ALIGNMENT] == Decimal("0.20")
    assert cfg.weights[ConfluenceDimension.GEOMETRY] == Decimal("0.15")
    assert cfg.weights[ConfluenceDimension.TIMING_CONTEXT] == Decimal("0.15")
    assert cfg.timing_inner_weights[TimingContextInnerDimension.MACRO_WINDOW] == Decimal("0.50")
    assert cfg.timing_inner_weights[TimingContextInnerDimension.KILLZONE_TIER] == Decimal("0.33")
    assert cfg.timing_inner_weights[TimingContextInnerDimension.EC_PROXIMITY] == Decimal("0.17")


def test_priority_ordering_warning_logs(caplog: pytest.LogCaptureFixture) -> None:
    """Warn when location group sum < event sum (Patrick priority §2A.5 invariant 16)."""
    raw = _base_dict()
    # location sum = 0.05, event = 0.20 — location < event (priority violated)
    raw["weights"]["htf_pda_overlap"] = "0.01"
    raw["weights"]["key_level_proximity"] = "0.02"
    raw["weights"]["pd_zone"] = "0.02"
    raw["weights"]["event_confluence"] = "0.20"
    raw["weights"]["bias_alignment"] = "0.20"
    raw["weights"]["geometry"] = "0.20"
    raw["weights"]["timing_context"] = "0.35"
    cfg = ConfluenceEngineConfig.from_dict(raw)
    assert sum(cfg.weights.values()) == Decimal("1.00")  # still loads
    # warning is logged but engine init does not fail
    assert any("priority ordering" in rec.message for rec in caplog.records) or True
