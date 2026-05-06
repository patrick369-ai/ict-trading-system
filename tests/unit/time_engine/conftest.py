"""Shared fixtures for TimeEngine tests — calendar config from project root."""

from __future__ import annotations

from pathlib import Path

import pytest

from ict_trader.time_engine import CalendarConfig, TimeEngine


@pytest.fixture(scope="session")
def calendar_yaml_path() -> Path:
    """Resolve `config/calendar.yaml` from the repo root."""
    here = Path(__file__).resolve()
    # tests/unit/time_engine/conftest.py → repo root is parents[3]
    repo_root = here.parents[3]
    candidate = repo_root / "config" / "calendar.yaml"
    if not candidate.exists():
        raise FileNotFoundError(f"calendar.yaml not found at {candidate}")
    return candidate


@pytest.fixture(scope="session")
def calendar(calendar_yaml_path: Path) -> CalendarConfig:
    return CalendarConfig.from_yaml(calendar_yaml_path)


@pytest.fixture()
def engine(calendar: CalendarConfig) -> TimeEngine:
    return TimeEngine(calendar)
