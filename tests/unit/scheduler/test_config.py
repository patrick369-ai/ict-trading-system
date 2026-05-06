"""Unit tests for ``ScheduleConfig.from_yaml`` (spec §2.2 + §5.1)."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from ict_trader.scheduler.config import (
    DEFAULT_TIMEZONE,
    JobScheduleEntry,
    ScheduleConfig,
    SystemContext,
    TriggerSpec,
)


def _write(path: Path, body: str) -> Path:
    path.write_text(textwrap.dedent(body))
    return path


def test_loads_canonical_schedule_yaml() -> None:
    """Real ``config/schedule.yaml`` from the repo loads with all 8 jobs."""

    repo_yaml = Path(__file__).resolve().parents[3] / "config" / "schedule.yaml"
    config = ScheduleConfig.from_yaml(repo_yaml)

    assert config.timezone == DEFAULT_TIMEZONE
    assert config.job_names() == (
        "daily_bias",
        "session_bias",
        "orderflow",
        "ny_flatten",
        "daily_review",
        "weekly_review",
        "health_check",
        "cost_report",
    )

    daily_bias = config.get("daily_bias")
    assert daily_bias.trigger.kind == "cron"
    assert daily_bias.trigger.cron_expressions == ("0 0 * * *",)
    assert daily_bias.misfire_grace_time_seconds == 1800
    assert daily_bias.coalesce is True
    assert daily_bias.max_instances == 1

    session_bias = config.get("session_bias")
    assert session_bias.trigger.kind == "or_cron"
    assert session_bias.trigger.cron_expressions == (
        "0 2 * * *",
        "0 7 * * *",
        "0 13 * * *",
    )

    ny_flatten = config.get("ny_flatten")
    assert ny_flatten.coalesce is False
    assert ny_flatten.misfire_grace_time_seconds == 60

    health_check = config.get("health_check")
    assert health_check.coalesce is False


def test_passes_timezone_through_system_context(tmp_path: Path) -> None:
    yaml_path = _write(
        tmp_path / "schedule.yaml",
        """
        schedule:
          health_check: "* * * * *"
        """,
    )
    config = ScheduleConfig.from_yaml(
        yaml_path, system_context=SystemContext(timezone="UTC")
    )
    assert config.timezone == "UTC"
    assert config.get("health_check").trigger.timezone == "UTC"


def test_invalid_cron_fails_fast(tmp_path: Path) -> None:
    yaml_path = _write(
        tmp_path / "schedule.yaml",
        """
        schedule:
          daily_bias: "this-is-not-cron"
        """,
    )
    with pytest.raises(ValidationError):
        ScheduleConfig.from_yaml(yaml_path)


def test_missing_top_level_schedule_block(tmp_path: Path) -> None:
    yaml_path = tmp_path / "schedule.yaml"
    yaml_path.write_text(yaml.safe_dump({"unrelated": {}}))
    with pytest.raises(ValueError, match="missing 'schedule' mapping"):
        ScheduleConfig.from_yaml(yaml_path)


def test_empty_schedule_rejected(tmp_path: Path) -> None:
    yaml_path = tmp_path / "schedule.yaml"
    yaml_path.write_text(yaml.safe_dump({"schedule": {}}))
    with pytest.raises(ValidationError):
        ScheduleConfig.from_yaml(yaml_path)


def test_trigger_spec_rejects_empty_list(tmp_path: Path) -> None:
    yaml_path = _write(
        tmp_path / "schedule.yaml",
        """
        schedule:
          orderflow: []
        """,
    )
    with pytest.raises(ValueError, match="cron list cannot be empty"):
        ScheduleConfig.from_yaml(yaml_path)


def test_trigger_spec_rejects_unsupported_shape(tmp_path: Path) -> None:
    yaml_path = _write(
        tmp_path / "schedule.yaml",
        """
        schedule:
          orderflow:
            cron: "*/15 * * * *"
        """,
    )
    with pytest.raises(ValueError, match="trigger must be string or list-of-strings"):
        ScheduleConfig.from_yaml(yaml_path)


def test_trigger_spec_extra_forbid() -> None:
    with pytest.raises(ValidationError):
        TriggerSpec(  # type: ignore[call-arg]
            kind="cron",
            cron_expressions=("0 0 * * *",),
            timezone="America/New_York",
            unknown=True,
        )


def test_job_schedule_entry_invalid_name() -> None:
    with pytest.raises(ValidationError, match="must match"):
        JobScheduleEntry(
            job_name="Daily-Bias",
            trigger=TriggerSpec(kind="cron", cron_expressions=("0 0 * * *",)),
            misfire_grace_time_seconds=60,
        )


def test_unknown_job_falls_back_to_defaults(tmp_path: Path) -> None:
    """Future yaml entries without a defaults override get the fallback table."""

    yaml_path = _write(
        tmp_path / "schedule.yaml",
        """
        schedule:
          experimental_job: "*/30 * * * *"
        """,
    )
    config = ScheduleConfig.from_yaml(yaml_path)
    entry = config.get("experimental_job")
    assert entry.misfire_grace_time_seconds == 600
    assert entry.coalesce is True
    assert entry.max_instances == 1


def test_get_unknown_job_raises_key_error() -> None:
    config = ScheduleConfig(
        timezone=DEFAULT_TIMEZONE,
        jobs=(
            JobScheduleEntry(
                job_name="health_check",
                trigger=TriggerSpec(kind="cron", cron_expressions=("* * * * *",)),
                misfire_grace_time_seconds=30,
                coalesce=False,
            ),
        ),
    )
    with pytest.raises(KeyError):
        config.get("daily_bias")
