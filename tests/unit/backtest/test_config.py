"""Validation tests for ``BacktestConfig``."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ict_trader.backtest import BacktestConfig
from ict_trader.core import SetupModel
from ict_trader.data_pipeline.models import Timeframe


def test_config_defaults_are_minimal_and_valid() -> None:
    config = BacktestConfig(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
        instrument="MNQ",
    )
    assert config.timeframe == Timeframe.M1
    assert config.setup_models == [SetupModel.UNICORN]
    assert config.account_equity == Decimal("100000")
    assert config.max_open_positions == 1


def test_config_rejects_end_before_start() -> None:
    with pytest.raises(ValueError, match="end_date must be on or after start_date"):
        BacktestConfig(
            start_date=date(2025, 6, 1),
            end_date=date(2025, 5, 31),
            instrument="MNQ",
        )


def test_config_rejects_blank_instrument() -> None:
    with pytest.raises(ValueError, match="instrument must be non-empty"):
        BacktestConfig(
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 1),
            instrument="   ",
        )


def test_config_rejects_empty_setup_models() -> None:
    with pytest.raises(ValueError, match="setup_models must be non-empty"):
        BacktestConfig(
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 1),
            instrument="MNQ",
            setup_models=[],
        )


def test_config_rejects_zero_max_open_positions() -> None:
    with pytest.raises(ValueError, match="max_open_positions must be >= 1"):
        BacktestConfig(
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 1),
            instrument="MNQ",
            max_open_positions=0,
        )


def test_config_rejects_negative_decimal() -> None:
    with pytest.raises(ValueError, match="must be >= 0"):
        BacktestConfig(
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 1),
            instrument="MNQ",
            risk_per_trade_pct=Decimal("-1"),
        )


def test_config_is_frozen() -> None:
    config = BacktestConfig(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
        instrument="MNQ",
    )
    with pytest.raises(ValueError):
        config.account_equity = Decimal("1")  # type: ignore[misc]
