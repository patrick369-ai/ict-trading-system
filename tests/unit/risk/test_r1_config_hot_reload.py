"""Unit tests — RiskV1Config + RiskV1ConfigLoader (hot reload, R1, INN-173)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from textwrap import dedent

import pytest

from ict_trader.risk_engine.r1_config import (
    DEFAULT_CONFIG_VERSION,
    RiskV1Config,
    RiskV1ConfigError,
    RiskV1ConfigLoader,
    RiskV1ConfigVersionMismatch,
)


def _write_yaml(tmp_path: Path, body: str, *, name: str = "risk_v1.yaml") -> Path:
    path = tmp_path / name
    path.write_text(dedent(body), encoding="utf-8")
    return path


_DEFAULT_BODY = """
risk_v1:
  config_version: "v1.0"
  per_trade_risk_pct: 1.5
  per_trade_hard_cap_pct: 3.0
  daily_loss_governor:
    soft_threshold_pct: 5.0
    soft_size_scale: 0.5
  cooldown:
    streak_threshold: 5
    soft_size_scale: 0.7
  multi_setup_budget:
    max_concurrent_risk_pct: 8.0
    soft_size_scale: 0.5
  point_value_defaults:
    MNQ: 2.0
    NQ: 20.0
"""


def test_from_yaml_parses_default_shape(tmp_path: Path) -> None:
    path = _write_yaml(tmp_path, _DEFAULT_BODY)
    cfg = RiskV1Config.from_yaml(path)
    assert cfg.config_version == DEFAULT_CONFIG_VERSION
    assert cfg.per_trade_risk_pct == Decimal("1.5")
    assert cfg.per_trade_hard_cap_pct == Decimal("3.0")
    assert cfg.daily_loss_governor.soft_threshold_pct == Decimal("5.0")
    assert cfg.daily_loss_governor.soft_size_scale == Decimal("0.5")
    assert cfg.cooldown.streak_threshold == 5
    assert cfg.cooldown.soft_size_scale == Decimal("0.7")
    assert cfg.multi_setup_budget.max_concurrent_risk_pct == Decimal("8.0")
    assert cfg.multi_setup_budget.soft_size_scale == Decimal("0.5")
    assert cfg.point_value_defaults["MNQ"] == Decimal("2.0")
    assert cfg.point_value_defaults["NQ"] == Decimal("20.0")


def test_from_yaml_rejects_version_mismatch(tmp_path: Path) -> None:
    body = _DEFAULT_BODY.replace('"v1.0"', '"v2.0"')
    path = _write_yaml(tmp_path, body)
    with pytest.raises(RiskV1ConfigVersionMismatch):
        RiskV1Config.from_yaml(path)


def test_from_yaml_rejects_invalid_scale(tmp_path: Path) -> None:
    body = _DEFAULT_BODY.replace("soft_size_scale: 0.5", "soft_size_scale: 1.5", 1)
    path = _write_yaml(tmp_path, body)
    with pytest.raises(RiskV1ConfigError, match="must be in"):
        RiskV1Config.from_yaml(path)


def test_from_yaml_rejects_hard_cap_below_per_trade(tmp_path: Path) -> None:
    body = _DEFAULT_BODY.replace("per_trade_hard_cap_pct: 3.0", "per_trade_hard_cap_pct: 1.0")
    path = _write_yaml(tmp_path, body)
    with pytest.raises(RiskV1ConfigError, match="hard_cap"):
        RiskV1Config.from_yaml(path)


def test_from_yaml_rejects_negative_streak_threshold(tmp_path: Path) -> None:
    body = _DEFAULT_BODY.replace("streak_threshold: 5", "streak_threshold: 0")
    path = _write_yaml(tmp_path, body)
    with pytest.raises(RiskV1ConfigError, match="streak_threshold"):
        RiskV1Config.from_yaml(path)


def test_from_yaml_rejects_missing_root(tmp_path: Path) -> None:
    path = _write_yaml(tmp_path, "other_section:\n  foo: 1\n")
    with pytest.raises(RiskV1ConfigError, match="risk_v1"):
        RiskV1Config.from_yaml(path)


def test_loader_reload_publishes_new_snapshot(tmp_path: Path) -> None:
    path = _write_yaml(tmp_path, _DEFAULT_BODY)
    loader = RiskV1ConfigLoader(path)

    snap1 = loader.current()
    assert snap1.per_trade_risk_pct == Decimal("1.5")
    assert loader.loaded_count == 1

    new_body = _DEFAULT_BODY.replace("per_trade_risk_pct: 1.5", "per_trade_risk_pct: 2.0")
    path.write_text(dedent(new_body), encoding="utf-8")

    snap2 = loader.reload()
    assert snap2.per_trade_risk_pct == Decimal("2.0")
    assert loader.loaded_count == 2
    # Old snapshot remains frozen — replay determinism.
    assert snap1.per_trade_risk_pct == Decimal("1.5")
    assert loader.current().per_trade_risk_pct == Decimal("2.0")


def test_loader_reload_failure_keeps_previous_snapshot(tmp_path: Path) -> None:
    path = _write_yaml(tmp_path, _DEFAULT_BODY)
    loader = RiskV1ConfigLoader(path)
    snap1 = loader.current()

    # Write a corrupt yaml — reload must raise and not mutate state.
    path.write_text("risk_v1:\n  config_version: 'v9.9'\n", encoding="utf-8")
    with pytest.raises(RiskV1ConfigVersionMismatch):
        loader.reload()
    assert loader.current() is snap1
    assert loader.loaded_count == 1


def test_loader_reload_picks_up_governor_threshold_change(tmp_path: Path) -> None:
    path = _write_yaml(tmp_path, _DEFAULT_BODY)
    loader = RiskV1ConfigLoader(path)
    assert loader.current().daily_loss_governor.soft_threshold_pct == Decimal("5.0")

    new_body = _DEFAULT_BODY.replace("soft_threshold_pct: 5.0", "soft_threshold_pct: 3.0")
    path.write_text(dedent(new_body), encoding="utf-8")

    cfg2 = loader.reload()
    assert cfg2.daily_loss_governor.soft_threshold_pct == Decimal("3.0")
