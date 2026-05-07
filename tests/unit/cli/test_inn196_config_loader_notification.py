"""INN-196 Bug 4 — ``RuntimeConfig`` exposes notification config + graceful skip.

PM 60s smoke crashed with ``AttributeError: 'RuntimeConfig' object has no
attribute 'feishu'`` because ``_try_build_notification_worker`` passed the
wrong type to the queue worker.  These tests cover the loader's new
optional ``notification`` / ``feishu`` fields and the worker factory's
graceful-skip path when the env-driven webhook URL is absent.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from ict_trader.cli.commands.paper_run import _try_build_notification_worker
from ict_trader.cli.config_loader import RuntimeConfig, load_runtime_config

SCHEDULE_YAML = {
    "schedule": {
        "daily_bias": "0 0 * * *",
        "health_check": "* * * * *",
        "ny_flatten": "55 15 * * 1-5",
    },
}

SYSTEM_YAML = """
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

NOTIFICATION_YAML = """
notification:
  primary: feishu

  feishu:
    webhook: !env FEISHU_BOT_WEBHOOK

  urgency_routing:
    info:     [feishu]
    warning:  [feishu]
    urgent:   [feishu]
    critical: [feishu]

  worker:
    poll_interval_seconds: 1.0
    batch_size: 32
    claim_timeout_seconds: 300
    parallelism: 1
    backoff_seconds_table: [60, 300, 1800, 7200]

  defaults:
    max_retry_by_urgency:
      info: 1
      warning: 3
      urgent: 4
      critical: 6

  dedup:
    window_seconds_default: 86400
"""


@pytest.fixture
def base_config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("POSTGRES_PASSWORD", "test-password")
    (tmp_path / "system.yaml").write_text(SYSTEM_YAML)
    (tmp_path / "schedule.yaml").write_text(yaml.safe_dump(SCHEDULE_YAML))
    return tmp_path


def test_runtime_config_notification_none_when_yaml_missing(
    base_config_dir: Path,
) -> None:
    """No notification.yaml → daemon proceeds without queue worker, no crash."""

    cfg = load_runtime_config(base_config_dir)
    assert isinstance(cfg, RuntimeConfig)
    assert cfg.notification is None
    assert cfg.feishu is None


def test_runtime_config_notification_none_when_env_unset(
    base_config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """notification.yaml present but FEISHU_BOT_WEBHOOK unset → graceful skip."""

    monkeypatch.delenv("FEISHU_BOT_WEBHOOK", raising=False)
    (base_config_dir / "notification.yaml").write_text(NOTIFICATION_YAML)
    cfg = load_runtime_config(base_config_dir)
    assert cfg.notification is None
    assert cfg.feishu is None


def test_runtime_config_notification_loads_when_env_set(
    base_config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Webhook env var present + valid yaml → both ``notification`` and
    ``feishu`` populate so the queue worker can be wired without
    re-loading the yaml.
    """

    monkeypatch.setenv(
        "FEISHU_BOT_WEBHOOK",
        "https://open.feishu.cn/open-apis/bot/v2/hook/abc123",
    )
    (base_config_dir / "notification.yaml").write_text(NOTIFICATION_YAML)
    cfg = load_runtime_config(base_config_dir)
    assert cfg.notification is not None
    assert cfg.feishu is not None
    assert cfg.feishu.webhook.endswith("/abc123")
    assert cfg.notification.feishu.webhook == cfg.feishu.webhook


def test_try_build_notification_worker_skips_when_notification_missing(
    base_config_dir: Path,
) -> None:
    """Notification config missing → factory returns None, no AttributeError."""

    cfg = load_runtime_config(base_config_dir)

    class _StubStorage:
        pass

    worker = _try_build_notification_worker(cfg, _StubStorage())
    assert worker is None


def test_runtime_config_with_notification_no_feishu_attr_error(
    base_config_dir: Path,
) -> None:
    """The exact regression: dotted access ``cfg.feishu`` must work even when
    ``None`` — not raise ``AttributeError``."""

    cfg = load_runtime_config(base_config_dir)
    # Should not raise — that was the original PM smoke crash.
    assert cfg.feishu is None
