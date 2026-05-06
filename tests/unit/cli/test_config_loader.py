"""Tests for :mod:`ict_trader.cli.config_loader`.

Per ``docs/m2/cli_layer_contract.md`` §3.6 / §6.1.

The loader is exercised against a tmp config dir with a minimal
``system.yaml`` (PG storage block) + ``schedule.yaml`` (single cron
entry). Env overrides for the ``ICT_*`` namespace are toggled via
``monkeypatch``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from ict_trader.cli.config_loader import RuntimeConfig, load_runtime_config

SCHEDULE_YAML = {
    "schedule": {
        "daily_bias": "0 0 * * *",
        "health_check": "* * * * *",
        "ny_flatten": "55 15 * * 1-5",
    },
}

SYSTEM_YAML_PG_PASSWORD = """
system:
  storage:
    type: postgresql
    host: localhost
    port: 5432
    database: ict_trader
    user: ict_trader
    password: !env POSTGRES_PASSWORD
    pool:
      pool_size: 5
      max_overflow: 10
      pool_timeout: 30
      pool_recycle: 1800
    alembic:
      head_revision_required: true
"""


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("POSTGRES_PASSWORD", "test-password")
    (tmp_path / "system.yaml").write_text(SYSTEM_YAML_PG_PASSWORD)
    (tmp_path / "schedule.yaml").write_text(yaml.safe_dump(SCHEDULE_YAML))
    return tmp_path


def test_load_runtime_config_defaults(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for var in ("ICT_METRICS_PORT", "ICT_HEALTH_PORT", "ICT_LOG_FORMAT", "ICT_GIT_COMMIT", "ICT_BUILD_TIME"):
        monkeypatch.delenv(var, raising=False)

    cfg = load_runtime_config(config_dir)

    assert isinstance(cfg, RuntimeConfig)
    assert cfg.metrics_port == 9090
    assert cfg.health_port == 9091
    assert cfg.log_format == "json"
    assert cfg.git_commit is None
    assert cfg.build_time is None
    assert cfg.config_dir == config_dir
    assert cfg.schedule.job_names() == ("daily_bias", "health_check", "ny_flatten")


def test_load_runtime_config_env_override(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ICT_METRICS_PORT", "9190")
    monkeypatch.setenv("ICT_HEALTH_PORT", "9191")
    monkeypatch.setenv("ICT_LOG_FORMAT", "text")
    monkeypatch.setenv("ICT_GIT_COMMIT", "abc1234")
    monkeypatch.setenv("ICT_BUILD_TIME", "2026-05-06T10:00:00+00:00")

    cfg = load_runtime_config(config_dir)

    assert cfg.metrics_port == 9190
    assert cfg.health_port == 9191
    assert cfg.log_format == "text"
    assert cfg.git_commit == "abc1234"
    assert cfg.build_time is not None
    assert cfg.build_time.year == 2026


def test_metrics_and_health_must_differ(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ICT_METRICS_PORT", "9090")
    monkeypatch.setenv("ICT_HEALTH_PORT", "9090")

    with pytest.raises(ValueError, match="must differ"):
        load_runtime_config(config_dir)


def test_invalid_log_format_rejected(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ICT_LOG_FORMAT", "yaml")
    with pytest.raises(ValueError, match="ICT_LOG_FORMAT"):
        load_runtime_config(config_dir)


def test_invalid_build_time_rejected(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ICT_BUILD_TIME", "not-a-timestamp")
    with pytest.raises(ValueError, match="ICT_BUILD_TIME"):
        load_runtime_config(config_dir)


def test_missing_config_dir_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="config dir not found"):
        load_runtime_config(tmp_path / "missing")


def test_missing_yaml_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "x")
    with pytest.raises(FileNotFoundError, match=r"system\.yaml"):
        load_runtime_config(tmp_path)


def test_runtime_config_extra_forbidden(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = load_runtime_config(config_dir)
    with pytest.raises(ValidationError):
        RuntimeConfig.model_validate({**cfg.model_dump(), "extra": "field"})
