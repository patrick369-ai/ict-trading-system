"""``ScheduleConfig`` Pydantic v2 loader for ``config/schedule.yaml``.

Per ``docs/m2/scheduler_layer_contract.md`` §2.2 + §5.1 + §5.2:

- Cron expressions are 5-field standard cron; single string OR list of
  strings. List form maps to ``OrTrigger`` metadata at S2 wiring time.
- Cron is parsed using ``apscheduler.triggers.cron.CronTrigger.from_crontab``
  — same path the production scheduler uses, so a yaml typo fails fast at
  load time rather than at first trigger fire.
- ``misfire_grace_time`` / ``coalesce`` / ``max_instances`` defaults come
  from spec §5.2 default table; per-job override in yaml is allowed and
  validated against the same shape.
- Timezone defaults to ``America/New_York`` (per ``config/system.yaml``);
  ``SystemContext`` is the lightweight projection of system.yaml that the
  scheduler needs (timezone + bar freshness threshold), kept here so that
  scheduler code does not import the full ``StorageConfig`` machinery.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from apscheduler.triggers.cron import CronTrigger
from pydantic import BaseModel, ConfigDict, Field, field_validator

__all__ = [
    "DEFAULT_BAR_FRESHNESS_THRESHOLD_SECONDS",
    "DEFAULT_TIMEZONE",
    "JOB_NAME_REGEX",
    "JobScheduleEntry",
    "ScheduleConfig",
    "SystemContext",
    "TriggerSpec",
]


DEFAULT_TIMEZONE = "America/New_York"
DEFAULT_BAR_FRESHNESS_THRESHOLD_SECONDS = 180

JOB_NAME_REGEX = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


# Spec §2.2 default table — applied when yaml omits per-job override.
_JOB_DEFAULTS: dict[str, dict[str, Any]] = {
    "daily_bias": {"misfire_grace_time_seconds": 1800, "coalesce": True, "max_instances": 1},
    "session_bias": {"misfire_grace_time_seconds": 600, "coalesce": True, "max_instances": 1},
    "orderflow": {"misfire_grace_time_seconds": 120, "coalesce": True, "max_instances": 1},
    "ny_flatten": {"misfire_grace_time_seconds": 60, "coalesce": False, "max_instances": 1},
    "daily_review": {"misfire_grace_time_seconds": 1800, "coalesce": True, "max_instances": 1},
    "weekly_review": {"misfire_grace_time_seconds": 3600, "coalesce": True, "max_instances": 1},
    "health_check": {"misfire_grace_time_seconds": 30, "coalesce": False, "max_instances": 1},
    "cost_report": {"misfire_grace_time_seconds": 7200, "coalesce": True, "max_instances": 1},
}

# Catch-all defaults if a future job is added to yaml without a defaults entry.
_FALLBACK_DEFAULTS = {
    "misfire_grace_time_seconds": 600,
    "coalesce": True,
    "max_instances": 1,
}


class SystemContext(BaseModel):
    """Lightweight projection of ``config/system.yaml`` consumed by the scheduler.

    The scheduler does not need the storage / logging / health blocks of
    system.yaml — only the timezone (drives cron parsing) and the bar
    pipeline freshness threshold (drives ``health_check`` decision). Kept
    here so handler code does not depend on the full system config loader.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    timezone: str = DEFAULT_TIMEZONE
    bar_freshness_threshold_seconds: int = Field(
        default=DEFAULT_BAR_FRESHNESS_THRESHOLD_SECONDS, ge=1
    )


class TriggerSpec(BaseModel):
    """Parsed trigger description for one job.

    S1 stores the parsed cron text; S2 maps ``kind`` to APScheduler
    ``CronTrigger`` / ``OrTrigger`` instances at wiring time. Validation
    happens here at yaml load time so a typo fails fast.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["cron", "or_cron"]
    cron_expressions: tuple[str, ...] = Field(min_length=1)
    timezone: str = DEFAULT_TIMEZONE

    @field_validator("cron_expressions")
    @classmethod
    def _validate_each_cron(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for expr in value:
            if not isinstance(expr, str) or not expr.strip():
                raise ValueError("cron expression must be a non-empty string")
            try:
                CronTrigger.from_crontab(expr)
            except (ValueError, TypeError) as exc:
                raise ValueError(
                    f"invalid cron expression {expr!r}: {exc}",
                ) from exc
        return value


class JobScheduleEntry(BaseModel):
    """One row of ``config/schedule.yaml`` parsed into typed shape."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    job_name: str
    trigger: TriggerSpec
    misfire_grace_time_seconds: int = Field(ge=0)
    coalesce: bool = True
    max_instances: int = Field(ge=1, le=16, default=1)

    @field_validator("job_name")
    @classmethod
    def _validate_job_name(cls, value: str) -> str:
        if not JOB_NAME_REGEX.fullmatch(value):
            raise ValueError(
                f"job_name {value!r} must match {JOB_NAME_REGEX.pattern}",
            )
        return value


class ScheduleConfig(BaseModel):
    """Full schedule config loaded from ``config/schedule.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    timezone: str = DEFAULT_TIMEZONE
    jobs: tuple[JobScheduleEntry, ...] = Field(min_length=1)

    def job_names(self) -> tuple[str, ...]:
        return tuple(job.job_name for job in self.jobs)

    def get(self, job_name: str) -> JobScheduleEntry:
        for job in self.jobs:
            if job.job_name == job_name:
                return job
        raise KeyError(f"job {job_name!r} not present in schedule config")

    @classmethod
    def from_yaml(
        cls,
        path: Path | str,
        *,
        system_context: SystemContext | None = None,
    ) -> ScheduleConfig:
        """Load + validate the yaml at ``path``.

        ``system_context`` is optional; when omitted the loader uses the
        default timezone (``America/New_York``). The CLI / daemon will
        always supply a real ``SystemContext`` derived from
        ``config/system.yaml``.
        """

        yaml_path = Path(path)
        if not yaml_path.exists():
            raise FileNotFoundError(f"schedule config not found: {yaml_path}")

        with yaml_path.open(encoding="utf-8") as fh:
            document = yaml.safe_load(fh)

        if not isinstance(document, Mapping):
            raise ValueError(
                f"{yaml_path}: expected a mapping at the top level",
            )

        block = document.get("schedule")
        if not isinstance(block, Mapping):
            raise ValueError(
                f"{yaml_path}: missing 'schedule' mapping at top level",
            )

        ctx = system_context or SystemContext()
        timezone = ctx.timezone

        jobs: list[JobScheduleEntry] = []
        for raw_name, raw_trigger in block.items():
            if not isinstance(raw_name, str):
                raise ValueError(
                    f"{yaml_path}: job names must be strings (got {raw_name!r})",
                )
            trigger = _build_trigger_spec(raw_trigger, timezone=timezone, source=str(yaml_path))
            defaults = _JOB_DEFAULTS.get(raw_name, _FALLBACK_DEFAULTS)
            jobs.append(
                JobScheduleEntry(
                    job_name=raw_name,
                    trigger=trigger,
                    misfire_grace_time_seconds=int(defaults["misfire_grace_time_seconds"]),
                    coalesce=bool(defaults["coalesce"]),
                    max_instances=int(defaults["max_instances"]),
                ),
            )

        return cls(timezone=timezone, jobs=tuple(jobs))


def _build_trigger_spec(
    raw: Any,
    *,
    timezone: str,
    source: str,
) -> TriggerSpec:
    """Coerce a yaml value into a ``TriggerSpec``.

    Accepts a single string (cron) or a list of strings (or_cron). Other
    shapes (dict / nested mapping) are reserved for future trigger kinds
    and rejected fast here.
    """

    if isinstance(raw, str):
        return TriggerSpec(kind="cron", cron_expressions=(raw,), timezone=timezone)
    if isinstance(raw, list):
        if not raw:
            raise ValueError(f"{source}: cron list cannot be empty")
        if not all(isinstance(item, str) for item in raw):
            raise ValueError(f"{source}: cron list must contain only strings")
        if len(raw) == 1:
            return TriggerSpec(kind="cron", cron_expressions=(raw[0],), timezone=timezone)
        return TriggerSpec(
            kind="or_cron",
            cron_expressions=tuple(raw),
            timezone=timezone,
        )
    raise ValueError(
        f"{source}: trigger must be string or list-of-strings, got {type(raw).__name__}",
    )
