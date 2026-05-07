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

import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ict_trader.notification.config import (
    FeishuChannelConfig,
    NotificationConfig,
)
from ict_trader.scheduler.config import ScheduleConfig, SystemContext
from ict_trader.storage.config import StorageConfig

LogFormatLiteral = Literal["json", "text"]

_logger = logging.getLogger(__name__)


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
    # ``notification`` / ``feishu`` are loaded from ``config/notification.yaml``
    # at boot.  ``None`` means "no notification.yaml present, env vars unset,
    # or yaml validation failed" — the daemon proceeds without the worker
    # (graceful degradation per cli_layer_contract.md §1.2.10).  ``feishu``
    # is exposed alongside ``notification.feishu`` so the call sites in
    # ``_try_build_notification_worker`` can probe the field directly without
    # walking the nested config (M2 INN-196 Bug 4).
    notification: NotificationConfig | None = None
    feishu: FeishuChannelConfig | None = None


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

    notification, feishu = _try_load_notification_config(cfg_path)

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
        notification=notification,
        feishu=feishu,
    )


def _try_load_notification_config(
    cfg_path: Path,
) -> tuple[NotificationConfig | None, FeishuChannelConfig | None]:
    """Load ``notification.yaml`` if present and valid; otherwise return ``(None, None)``.

    Notification config is optional at boot — the daemon must still come up
    when ``FEISHU_BOT_WEBHOOK`` is unset (dev / smoke runs) or when the
    notification yaml itself is missing / malformed.  We surface the
    validation result via a structured warning so operators can spot a real
    misconfiguration without the daemon refusing to start.
    """

    notification_yaml = cfg_path / "notification.yaml"
    if not notification_yaml.exists():
        _logger.info(
            "notification_yaml_missing path=%s — daemon will skip queue worker",
            notification_yaml,
        )
        return None, None
    try:
        notification = NotificationConfig.from_yaml(notification_yaml)
    except (ValidationError, ValueError) as exc:
        _logger.warning(
            "notification_yaml_invalid path=%s reason=%s — daemon will skip "
            "queue worker (graceful degradation per spec §1.2.10)",
            notification_yaml,
            exc.__class__.__name__,
        )
        return None, None
    return notification, notification.feishu


__all__ = ["RuntimeConfig", "load_runtime_config"]
