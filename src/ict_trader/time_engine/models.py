"""TimeEngine v1 — per-bar TimingContext + calendar atom models.

`TimingContext` is the single contract entity emitted by `TimeEngine.evaluate`.
Patrick 弹性原则 (per `docs/m2/confluence_layer_contract.md` §2B.2):
the engine produces *quality-flag* signal only — no entry hard-gate. Asia /
London / NY 任何时段都可 ARMED; killzone 仅 quality flag。

The static calendar atoms (`KillzoneWindow`, `MacroWindow`, `AvoidWindow`,
`TimeAnchor`) are loaded from `config/calendar.yaml` at engine init time and
held immutable thereafter.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class KillzoneTier(StrEnum):
    """Active killzone tier — feeds confluence `timing_context.killzone_tier`.

    Mirrors the 5 variants in `knowledge/concepts/time/killzone.yaml`. Window
    overlap (e.g. London Close 10:00-12:00 ∩ NY AM Index 08:30-11:30) is
    resolved by importance: see `_KILLZONE_IMPORTANCE_RANK` in `engine.py`.
    """

    ASIA = "asia"
    LONDON_OPEN = "london_open"
    LONDON_CLOSE = "london_close"
    NY_AM = "ny_am"
    NY_PM = "ny_pm"


class InstrumentClass(StrEnum):
    """Coarse instrument class — drives Killzone variant selection.

    Per killzone.yaml conflict #008: NY AM is 07:00-10:00 ET for FX vs
    08:30-11:30 ET for Index; metals trade roughly with the index window.
    """

    INDEX = "index"
    METALS = "metals"
    FX = "fx"


class KillzoneWindow(BaseModel):
    """Static killzone window definition (loaded from `config/calendar.yaml`)."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    tier: KillzoneTier
    start_local: time
    end_local: time
    instrument_class: Literal["all", "index", "metals", "fx"] = "all"
    importance: Literal["lowest", "low", "medium", "high", "highest"] = "medium"

    @model_validator(mode="after")
    def _validate_window(self) -> KillzoneWindow:
        if self.start_local == self.end_local:
            raise ValueError(f"killzone {self.id}: start_local == end_local")
        return self


class MacroWindow(BaseModel):
    """Static macro time-window (per `knowledge/concepts/time/macro_window.yaml`)."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    start_local: time
    end_local: time
    instrument_class: Literal["all", "index", "metals", "fx"] = "all"
    importance: Literal["lowest", "low", "medium", "high", "highest"] = "medium"

    @model_validator(mode="after")
    def _validate_window(self) -> MacroWindow:
        if self.start_local == self.end_local:
            raise ValueError(f"macro {self.id}: start_local == end_local")
        return self


class AvoidWindow(BaseModel):
    """Static avoid-window (e.g. NY Lunch 12:00-13:30)."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    kind: Literal["lunch", "news"] = "lunch"
    start_local: time
    end_local: time

    @model_validator(mode="after")
    def _validate_window(self) -> AvoidWindow:
        if self.start_local == self.end_local:
            raise ValueError(f"avoid_window {self.id}: start_local == end_local")
        return self


class TimeAnchor(BaseModel):
    """Static time-anchor (NMO / TRUE_DAY_OPEN / RTH_OPEN)."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    local_time: time
    weekday_only: bool = False
    instrument_class: Literal["all", "index", "metals", "fx"] = "all"


class IpdaLookbackConfig(BaseModel):
    """IPDA lookback parameters (per `knowledge/concepts/key_level/ipda_lookback.yaml`)."""

    model_config = ConfigDict(frozen=True)

    default_lookback_trading_days: int = Field(default=20, ge=1, le=200)
    cast_forward_max_days: int = Field(default=60, ge=1, le=200)


class TimingContext(BaseModel):
    """Per-bar timing snapshot — confluence `timing_context` calculator input.

    Fields populated by `TimeEngine.evaluate(ts, instrument)`:

    Time-domain (always non-None when input ts is tz-aware):
        - `in_killzone` — active KZ tier or None (None = dead zone)
        - `active_killzone_id` — yaml variant id (`NY_AM_KZ_INDEX`, etc.)
        - `in_macro` / `active_macro_id` — most-important active macro
        - `in_lunch_blackout` — NY Lunch 12:00-13:30 ET
        - `distance_to_*` — `timedelta` from ts to most-recent anchor occurrence

    Price-domain (None unless caller passes `anchor_prices` + `current_price`):
        - `distance_to_*_ticks` — abs(current_price - anchor_price) / tick_size

    Quality-flag tags consumable by ConfluenceEngine (`htf_aligned` style):
        - `quality_flags` — list of `in_<id>` / `kz_<tier>` / `lunch_blackout`
          string tags; deterministic, sorted.
    """

    model_config = ConfigDict(frozen=True)

    ts: datetime
    instrument: str
    instrument_class: InstrumentClass

    # Killzone
    in_killzone: KillzoneTier | None = None
    active_killzone_id: str | None = None

    # Macro
    in_macro: bool = False
    active_macro_id: str | None = None

    # Avoid windows
    in_lunch_blackout: bool = False

    # Time-anchor distances (timedelta from ts to most recent prior occurrence)
    distance_to_nmo: timedelta | None = None
    distance_to_true_day_open: timedelta | None = None
    distance_to_rth_open: timedelta | None = None

    # Price-anchor distances (None unless engine called with anchor_prices)
    distance_to_nmo_ticks: Decimal | None = None
    distance_to_true_day_open_ticks: Decimal | None = None
    distance_to_rth_open_ticks: Decimal | None = None

    # IPDA lookback marker (config-driven; doesn't compute the range itself —
    # bias engine owns lookback_high/low computation per ipda_lookback.yaml)
    ipda_lookback_trading_days: int = Field(default=20, ge=1, le=200)

    # Confluence-consumable string tags (deterministic, sorted)
    quality_flags: list[str] = Field(default_factory=list)

    @field_validator("ts")
    @classmethod
    def _require_aware_ts(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("TimingContext.ts must be timezone-aware")
        return value

    @field_validator("instrument")
    @classmethod
    def _validate_instrument(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("TimingContext.instrument must be non-empty")
        return stripped

    @model_validator(mode="after")
    def _validate_killzone_consistency(self) -> TimingContext:
        if (self.in_killzone is None) != (self.active_killzone_id is None):
            raise ValueError(
                "TimingContext.in_killzone and active_killzone_id must agree on None-ness",
            )
        if self.in_macro != (self.active_macro_id is not None):
            raise ValueError(
                "TimingContext.in_macro must match active_macro_id presence",
            )
        return self

    @property
    def killzone_active(self) -> bool:
        """Convenience flag: True if any killzone tier is active."""
        return self.in_killzone is not None


__all__ = [
    "AvoidWindow",
    "InstrumentClass",
    "IpdaLookbackConfig",
    "KillzoneTier",
    "KillzoneWindow",
    "MacroWindow",
    "TimeAnchor",
    "TimingContext",
]
