"""``RuntimeConfig`` loader for the daemon and one-shot subcommands.

Per ``docs/m2/cli_layer_contract.md`` §3.6 / §5.2.

Aggregates the slices of ``config/*.yaml`` the CLI actually needs at
runtime. The loader is intentionally narrow: yaml files outside
``StorageConfig`` and ``ScheduleConfig`` (which already have their own
typed loaders in the storage / scheduler packages) are read as raw
mappings + lightly validated, since the corresponding engine specs
ultimately own the schema.

env override precedence: ``os.environ`` > yaml. ``ICT_*`` variables
control the CLI / API runtime (metrics_port / health_port / log_format /
git_commit / build_time); other secrets (PG password, broker keys) come
in through their respective spec loaders' ``!env`` tags.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ict_trader.scheduler.config import ScheduleConfig, SystemContext
from ict_trader.storage.config import StorageConfig

LogFormatLiteral = Literal["json", "text"]


class RuntimeConfig(BaseModel):
    """Runtime configuration aggregated once at daemon startup."""

    model_config = ConfigDict(extra="forbid", frozen=True, arbitrary_types_allowed=True)

    storage: StorageConfig
    schedule: ScheduleConfig
    system: SystemContext
    metrics_port: int = Field(default=9090, ge=1, le=65535)
    health_port: int = Field(default=9091, ge=1, le=65535)
    log_format: LogFormatLiteral = "json"
    git_commit: str | None = None
    build_time: datetime | None = None
    config_dir: Path


def _resolve_log_format(value: str | None) -> LogFormatLiteral:
    if value is None or value == "":
        return "json"
    if value == "json":
        return "json"
    if value == "text":
        return "text"
    raise ValueError(
        f"ICT_LOG_FORMAT must be 'json' or 'text' (got {value!r})",
    )


def _resolve_int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer (got {raw!r})") from exc


def _resolve_build_time(value: str | None) -> datetime | None:
    if value is None or value == "":
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            f"ICT_BUILD_TIME must be ISO 8601 (got {value!r})",
        ) from exc


def load_runtime_config(config_dir: str | Path) -> RuntimeConfig:
    """Load + validate the runtime configuration.

    Reads ``system.yaml`` for storage + system context, ``schedule.yaml``
    for cron entries, and ``ICT_*`` env overrides for the CLI / API
    runtime. Missing yaml files raise ``FileNotFoundError`` immediately
    (caller exits 1; the daemon refuses to start with broken config).
    """

    cfg_path = Path(config_dir)
    if not cfg_path.is_dir():
        raise FileNotFoundError(f"config dir not found: {cfg_path}")

    system_yaml = cfg_path / "system.yaml"
    schedule_yaml = cfg_path / "schedule.yaml"
    if not system_yaml.exists():
        raise FileNotFoundError(f"system.yaml missing: {system_yaml}")
    if not schedule_yaml.exists():
        raise FileNotFoundError(f"schedule.yaml missing: {schedule_yaml}")

    storage = StorageConfig.from_yaml(system_yaml)
    system_context = SystemContext()  # defaults; full system.yaml loader is per-engine
    schedule = ScheduleConfig.from_yaml(schedule_yaml, system_context=system_context)

    metrics_port = _resolve_int_env("ICT_METRICS_PORT", 9090)
    health_port = _resolve_int_env("ICT_HEALTH_PORT", 9091)
    if metrics_port == health_port:
        raise ValueError(
            f"ICT_METRICS_PORT and ICT_HEALTH_PORT must differ (both = {metrics_port})",
        )

    log_format_raw = os.environ.get("ICT_LOG_FORMAT")
    log_format = _resolve_log_format(log_format_raw)

    git_commit = os.environ.get("ICT_GIT_COMMIT") or None
    build_time = _resolve_build_time(os.environ.get("ICT_BUILD_TIME"))

    return RuntimeConfig(
        storage=storage,
        schedule=schedule,
        system=system_context,
        metrics_port=metrics_port,
        health_port=health_port,
        log_format=log_format,
        git_commit=git_commit,
        build_time=build_time,
        config_dir=cfg_path,
    )


__all__ = ["RuntimeConfig", "load_runtime_config"]
