"""CalendarConfig — yaml load + validation + instrument classification."""

from __future__ import annotations

from datetime import time
from pathlib import Path

import pytest

from ict_trader.time_engine import (
    CalendarConfig,
    InstrumentClass,
    KillzoneTier,
    TimeEngineError,
)


def test_calendar_config_loads_project_yaml(calendar: CalendarConfig) -> None:
    """`config/calendar.yaml` parses cleanly and produces all 5 KZ tiers."""
    tiers = {kz.tier for kz in calendar.killzones}
    assert KillzoneTier.ASIA in tiers
    assert KillzoneTier.LONDON_OPEN in tiers
    assert KillzoneTier.LONDON_CLOSE in tiers
    assert KillzoneTier.NY_AM in tiers
    assert KillzoneTier.NY_PM in tiers
    assert calendar.timezone.key == "America/New_York"


def test_calendar_config_macros_include_950_silver_bullet(calendar: CalendarConfig) -> None:
    """9:50 Macro is the highest-importance NY-AM precision window."""
    macro_950 = next(m for m in calendar.macros if m.id == "MACRO_950")
    assert macro_950.start_local == time(9, 50)
    assert macro_950.end_local == time(10, 10)
    assert macro_950.importance == "highest"


def test_calendar_config_classify_known_instrument(calendar: CalendarConfig) -> None:
    assert calendar.classify_instrument("MNQ") is InstrumentClass.INDEX
    assert calendar.classify_instrument("EURUSD") is InstrumentClass.FX
    assert calendar.classify_instrument("GC") is InstrumentClass.METALS


def test_calendar_config_unknown_instrument_falls_back_to_default(
    calendar: CalendarConfig,
) -> None:
    """Unknown symbol returns the configured default (index for this project)."""
    assert calendar.classify_instrument("UNKNOWNSYM") is InstrumentClass.INDEX


def test_calendar_config_empty_instrument_raises(calendar: CalendarConfig) -> None:
    with pytest.raises(TimeEngineError):
        calendar.classify_instrument("   ")


def test_calendar_config_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(TimeEngineError):
        CalendarConfig.from_yaml(tmp_path / "no-such-file.yaml")


def test_calendar_config_top_level_must_be_mapping(tmp_path: Path) -> None:
    f = tmp_path / "bad.yaml"
    f.write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(TimeEngineError):
        CalendarConfig.from_yaml(f)


def test_calendar_config_no_killzones_raises(tmp_path: Path) -> None:
    f = tmp_path / "empty_kz.yaml"
    f.write_text(
        "timezone: America/New_York\n"
        "killzones: []\n"
        "time_anchors:\n"
        "  - id: NMO\n"
        "    local_time: '00:00'\n",
        encoding="utf-8",
    )
    with pytest.raises(TimeEngineError):
        CalendarConfig.from_yaml(f)


def test_calendar_config_no_time_anchors_raises(tmp_path: Path) -> None:
    f = tmp_path / "empty_anchors.yaml"
    f.write_text(
        "timezone: America/New_York\n"
        "killzones:\n"
        "  - id: KZ_ONE\n"
        "    tier: ny_am\n"
        "    start: '08:30'\n"
        "    end: '11:30'\n"
        "time_anchors: []\n",
        encoding="utf-8",
    )
    with pytest.raises(TimeEngineError):
        CalendarConfig.from_yaml(f)


def test_calendar_config_duplicate_killzone_id_raises(tmp_path: Path) -> None:
    f = tmp_path / "dup.yaml"
    f.write_text(
        "timezone: America/New_York\n"
        "killzones:\n"
        "  - id: NY_AM_KZ_INDEX\n"
        "    tier: ny_am\n"
        "    start: '08:30'\n"
        "    end: '11:30'\n"
        "  - id: NY_AM_KZ_INDEX\n"
        "    tier: ny_am\n"
        "    start: '07:00'\n"
        "    end: '10:00'\n"
        "time_anchors:\n"
        "  - id: NMO\n"
        "    local_time: '00:00'\n",
        encoding="utf-8",
    )
    with pytest.raises(TimeEngineError) as exc:
        CalendarConfig.from_yaml(f)
    assert "duplicate" in str(exc.value).lower()


def test_calendar_config_invalid_killzone_tier_raises(tmp_path: Path) -> None:
    f = tmp_path / "bad_tier.yaml"
    f.write_text(
        "timezone: America/New_York\n"
        "killzones:\n"
        "  - id: BAD\n"
        "    tier: not_a_real_tier\n"
        "    start: '08:30'\n"
        "    end: '11:30'\n"
        "time_anchors:\n"
        "  - id: NMO\n"
        "    local_time: '00:00'\n",
        encoding="utf-8",
    )
    # Pydantic ValidationError or TimeEngineError both indicate bad enum.
    with pytest.raises((TimeEngineError, ValueError)):
        CalendarConfig.from_yaml(f)


def test_calendar_config_invalid_time_format_raises(tmp_path: Path) -> None:
    f = tmp_path / "bad_time.yaml"
    f.write_text(
        "timezone: America/New_York\n"
        "killzones:\n"
        "  - id: BAD\n"
        "    tier: ny_am\n"
        "    start: '08-30'\n"
        "    end: '11:30'\n"
        "time_anchors:\n"
        "  - id: NMO\n"
        "    local_time: '00:00'\n",
        encoding="utf-8",
    )
    with pytest.raises(TimeEngineError):
        CalendarConfig.from_yaml(f)


def test_calendar_config_ipda_default_is_20_days(calendar: CalendarConfig) -> None:
    assert calendar.ipda.default_lookback_trading_days == 20


def test_calendar_config_avoid_window_lunch_present(calendar: CalendarConfig) -> None:
    aw = next(a for a in calendar.avoid_windows if a.id == "NY_LUNCH_BLACKOUT")
    assert aw.kind == "lunch"
    assert aw.start_local == time(12, 0)
    assert aw.end_local == time(13, 30)
