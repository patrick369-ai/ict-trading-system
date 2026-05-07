"""Risk Manager v1 R1 high-tolerance config (issue INN-173).

Patrick 弹性原则 lock 2026-05-07:
  per_trade=1.5% / daily_loss_soft=5% / cooldown=5 streak / max_concurrent=8%.
  Soft scaling only; the only hard line in this layer is ``per_trade_hard_cap_pct``.

Layout note: ``risk_layer_contract.md`` §11 defines a *different* SOUL-strict
yaml (``config/risk_params.yaml`` 1%/3% / hard reject). R1 issue INN-173 is
the *soft-scaling high-tolerance* variant Patrick locked for wave-3 paper
trading; it lives in ``config/risk_v1.yaml`` and is loaded by this module.
The two coexist intentionally — the strict-reject path (R2 dead-man) still
consumes ``risk_params.yaml``; the soft-sizing path (R1) consumes
``risk_v1.yaml``.

Hot reload: ``RiskV1ConfigLoader.reload()`` re-reads the on-disk yaml and
publishes a new ``RiskV1Config`` instance. Callers that capture a snapshot
keep their old values (frozen dataclass), which preserves replay determinism
for any DynamicSize already produced.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_VERSION = "v1.0"


class RiskV1ConfigError(ValueError):
    """Base class for risk_v1.yaml validation errors."""


class RiskV1ConfigVersionMismatch(RiskV1ConfigError):  # noqa: N818
    """``config_version`` in yaml does not match the engine default."""


@dataclass(frozen=True, slots=True)
class DailyLossGovernorConfig:
    soft_threshold_pct: Decimal = Decimal("5.0")
    soft_size_scale: Decimal = Decimal("0.5")


@dataclass(frozen=True, slots=True)
class CooldownConfig:
    streak_threshold: int = 5
    soft_size_scale: Decimal = Decimal("0.7")


@dataclass(frozen=True, slots=True)
class MultiSetupBudgetConfig:
    max_concurrent_risk_pct: Decimal = Decimal("8.0")
    soft_size_scale: Decimal = Decimal("0.5")


def _default_point_values() -> dict[str, Decimal]:
    return {
        "MNQ": Decimal("2.0"),
        "NQ": Decimal("20.0"),
        "MES": Decimal("5.0"),
        "ES": Decimal("50.0"),
        "MYM": Decimal("0.5"),
        "YM": Decimal("5.0"),
    }


@dataclass(frozen=True, slots=True)
class RiskV1Config:
    """R1 risk-manager soft-cap config — frozen snapshot."""

    config_version: str = DEFAULT_CONFIG_VERSION
    per_trade_risk_pct: Decimal = Decimal("1.5")
    per_trade_hard_cap_pct: Decimal = Decimal("3.0")
    daily_loss_governor: DailyLossGovernorConfig = field(
        default_factory=DailyLossGovernorConfig
    )
    cooldown: CooldownConfig = field(default_factory=CooldownConfig)
    multi_setup_budget: MultiSetupBudgetConfig = field(default_factory=MultiSetupBudgetConfig)
    point_value_defaults: dict[str, Decimal] = field(default_factory=_default_point_values)

    @classmethod
    def from_yaml(cls, path: Path | str) -> RiskV1Config:
        path = Path(path)
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise RiskV1ConfigError(
                f"{path}: root yaml node must be a mapping; got {type(raw).__name__}"
            )
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> RiskV1Config:
        section = raw.get("risk_v1")
        if not isinstance(section, dict):
            raise RiskV1ConfigError(
                "risk_v1.yaml must have a top-level mapping under key 'risk_v1'"
            )

        version = str(section.get("config_version", "")).strip()
        if version != DEFAULT_CONFIG_VERSION:
            raise RiskV1ConfigVersionMismatch(
                f"config_version={version!r}; expected {DEFAULT_CONFIG_VERSION!r}"
            )

        per_trade = _dec(section.get("per_trade_risk_pct", "1.5"))
        if per_trade <= 0:
            raise RiskV1ConfigError(
                f"per_trade_risk_pct must be > 0; got {per_trade}"
            )

        hard_cap = _dec(section.get("per_trade_hard_cap_pct", "3.0"))
        if hard_cap <= 0:
            raise RiskV1ConfigError(
                f"per_trade_hard_cap_pct must be > 0; got {hard_cap}"
            )
        if hard_cap < per_trade:
            raise RiskV1ConfigError(
                f"per_trade_hard_cap_pct ({hard_cap}) must be >= per_trade_risk_pct ({per_trade})"
            )

        gov_raw = section.get("daily_loss_governor") or {}
        if not isinstance(gov_raw, dict):
            raise RiskV1ConfigError("daily_loss_governor must be a mapping")
        gov = DailyLossGovernorConfig(
            soft_threshold_pct=_dec(gov_raw.get("soft_threshold_pct", "5.0")),
            soft_size_scale=_dec(gov_raw.get("soft_size_scale", "0.5")),
        )
        _validate_scale("daily_loss_governor.soft_size_scale", gov.soft_size_scale)
        if gov.soft_threshold_pct <= 0:
            raise RiskV1ConfigError(
                f"daily_loss_governor.soft_threshold_pct must be > 0; got {gov.soft_threshold_pct}"
            )

        cd_raw = section.get("cooldown") or {}
        if not isinstance(cd_raw, dict):
            raise RiskV1ConfigError("cooldown must be a mapping")
        streak_threshold = int(cd_raw.get("streak_threshold", 5))
        if streak_threshold <= 0:
            raise RiskV1ConfigError(
                f"cooldown.streak_threshold must be > 0; got {streak_threshold}"
            )
        cd = CooldownConfig(
            streak_threshold=streak_threshold,
            soft_size_scale=_dec(cd_raw.get("soft_size_scale", "0.7")),
        )
        _validate_scale("cooldown.soft_size_scale", cd.soft_size_scale)

        ms_raw = section.get("multi_setup_budget") or {}
        if not isinstance(ms_raw, dict):
            raise RiskV1ConfigError("multi_setup_budget must be a mapping")
        ms = MultiSetupBudgetConfig(
            max_concurrent_risk_pct=_dec(ms_raw.get("max_concurrent_risk_pct", "8.0")),
            soft_size_scale=_dec(ms_raw.get("soft_size_scale", "0.5")),
        )
        _validate_scale("multi_setup_budget.soft_size_scale", ms.soft_size_scale)
        if ms.max_concurrent_risk_pct <= 0:
            raise RiskV1ConfigError(
                f"multi_setup_budget.max_concurrent_risk_pct must be > 0;"
                f" got {ms.max_concurrent_risk_pct}"
            )

        pv_raw = section.get("point_value_defaults") or {}
        if not isinstance(pv_raw, dict):
            raise RiskV1ConfigError("point_value_defaults must be a mapping")
        point_values: dict[str, Decimal] = {}
        for sym, val in pv_raw.items():
            pv = _dec(val)
            if pv <= 0:
                raise RiskV1ConfigError(
                    f"point_value_defaults[{sym}] must be > 0; got {pv}"
                )
            point_values[str(sym)] = pv
        if not point_values:
            point_values = _default_point_values()

        return cls(
            config_version=DEFAULT_CONFIG_VERSION,
            per_trade_risk_pct=per_trade,
            per_trade_hard_cap_pct=hard_cap,
            daily_loss_governor=gov,
            cooldown=cd,
            multi_setup_budget=ms,
            point_value_defaults=point_values,
        )


class RiskV1ConfigLoader:
    """Hot-reloadable wrapper around ``RiskV1Config.from_yaml``.

    Callers ask for ``current()`` to get the active immutable snapshot;
    operators (or unit tests) call ``reload()`` to re-read disk and publish
    a new snapshot. Snapshots already captured by callers stay frozen.
    """

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()
        self._snapshot = RiskV1Config.from_yaml(self._path)
        self._loaded_count = 1

    @property
    def path(self) -> Path:
        return self._path

    @property
    def loaded_count(self) -> int:
        """Number of successful loads (initial + reloads). Useful for tests."""
        return self._loaded_count

    def current(self) -> RiskV1Config:
        with self._lock:
            return self._snapshot

    def reload(self) -> RiskV1Config:
        new_snapshot = RiskV1Config.from_yaml(self._path)
        with self._lock:
            self._snapshot = new_snapshot
            self._loaded_count += 1
        logger.info(
            "risk_v1 config reloaded from %s (loaded_count=%d)",
            self._path,
            self._loaded_count,
        )
        return new_snapshot


def _dec(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _validate_scale(label: str, value: Decimal) -> None:
    if value < Decimal("0") or value > Decimal("1"):
        raise RiskV1ConfigError(f"{label} must be in [0, 1]; got {value}")


__all__ = [
    "DEFAULT_CONFIG_VERSION",
    "CooldownConfig",
    "DailyLossGovernorConfig",
    "MultiSetupBudgetConfig",
    "RiskV1Config",
    "RiskV1ConfigError",
    "RiskV1ConfigLoader",
    "RiskV1ConfigVersionMismatch",
]
