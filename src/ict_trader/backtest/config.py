"""Backtest harness configuration contract.

``BacktestConfig`` is a Pydantic model that captures every user-facing knob
needed to drive ``BacktestRunner``. It carries no runtime state and is
serializable so the produced HTML report can embed it for reproducibility.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..core import SetupModel
from ..data_pipeline.models import Timeframe


class BacktestConfig(BaseModel):
    """User-facing backtest configuration."""

    model_config = ConfigDict(frozen=True)

    start_date: date
    end_date: date
    instrument: str
    timeframe: Timeframe = Timeframe.M1
    setup_models: list[SetupModel] = Field(default_factory=lambda: [SetupModel.UNICORN])
    account_equity: Decimal = Decimal("100000")
    risk_per_trade_pct: Decimal = Decimal("0.5")
    max_open_positions: int = 1
    max_daily_loss_pct: Decimal | None = Decimal("3")
    point_value: Decimal | None = None
    recent_candle_limit: int = 500

    @field_validator("instrument")
    @classmethod
    def _validate_instrument(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("BacktestConfig.instrument must be non-empty")
        return stripped

    @field_validator("setup_models")
    @classmethod
    def _validate_setup_models(cls, value: list[SetupModel]) -> list[SetupModel]:
        if not value:
            raise ValueError("BacktestConfig.setup_models must be non-empty")
        return value

    @field_validator("max_open_positions")
    @classmethod
    def _validate_max_open_positions(cls, value: int) -> int:
        if value < 1:
            raise ValueError("BacktestConfig.max_open_positions must be >= 1")
        return value

    @field_validator("recent_candle_limit")
    @classmethod
    def _validate_recent_candle_limit(cls, value: int) -> int:
        if value < 1:
            raise ValueError("BacktestConfig.recent_candle_limit must be >= 1")
        return value

    @field_validator(
        "account_equity",
        "risk_per_trade_pct",
        "max_daily_loss_pct",
        "point_value",
    )
    @classmethod
    def _validate_non_negative_decimal(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and value < 0:
            raise ValueError("BacktestConfig decimal fields must be >= 0")
        return value

    @model_validator(mode="after")
    def _validate_date_window(self) -> BacktestConfig:
        if self.end_date < self.start_date:
            raise ValueError("BacktestConfig.end_date must be on or after start_date")
        return self


__all__ = ["BacktestConfig"]
