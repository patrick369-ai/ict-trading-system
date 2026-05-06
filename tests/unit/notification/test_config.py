"""``NotificationConfig`` validation (spec §7)."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest
from pydantic import ValidationError

from ict_trader.notification.config import NotificationConfig
from ict_trader.notification.types import NotificationUrgency


def _full_payload(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "primary": "feishu",
        "feishu": {"webhook": "https://example.invalid/webhook"},
        "urgency_routing": {
            NotificationUrgency.INFO: ["feishu"],
            NotificationUrgency.WARNING: ["feishu"],
            NotificationUrgency.URGENT: ["feishu"],
            NotificationUrgency.CRITICAL: ["feishu"],
        },
        "defaults": {
            "max_retry_by_urgency": {
                NotificationUrgency.INFO: 1,
                NotificationUrgency.WARNING: 3,
                NotificationUrgency.URGENT: 4,
                NotificationUrgency.CRITICAL: 6,
            },
        },
    }
    base.update(overrides)
    return base


class TestValidate:
    def test_valid_payload(self) -> None:
        cfg = NotificationConfig.model_validate(_full_payload())
        assert cfg.primary == "feishu"
        assert cfg.worker.batch_size == 32
        assert cfg.worker.poll_interval_seconds == 1.0
        assert cfg.dedup.window_seconds_default == 86400

    def test_extra_field_rejected(self) -> None:
        payload = _full_payload(extra_field="boom")
        with pytest.raises(ValidationError):
            NotificationConfig.model_validate(payload)

    def test_urgency_routing_must_cover_all_levels(self) -> None:
        payload = _full_payload()
        payload["urgency_routing"] = {NotificationUrgency.INFO: ["feishu"]}
        with pytest.raises(ValidationError, match="missing"):
            NotificationConfig.model_validate(payload)

    def test_defaults_must_cover_all_levels(self) -> None:
        payload = _full_payload()
        payload["defaults"] = {
            "max_retry_by_urgency": {NotificationUrgency.INFO: 1},
        }
        with pytest.raises(ValidationError, match="missing"):
            NotificationConfig.model_validate(payload)

    def test_defaults_max_retry_upper_bound_enforced(self) -> None:
        payload = _full_payload()
        payload["defaults"] = {
            "max_retry_by_urgency": {
                NotificationUrgency.INFO: 1,
                NotificationUrgency.WARNING: 3,
                NotificationUrgency.URGENT: 4,
                NotificationUrgency.CRITICAL: 999,
            },
        }
        with pytest.raises(ValidationError, match="outside"):
            NotificationConfig.model_validate(payload)

    def test_empty_routing_list_rejected(self) -> None:
        payload = _full_payload()
        payload["urgency_routing"] = {
            NotificationUrgency.INFO: ["feishu"],
            NotificationUrgency.WARNING: ["feishu"],
            NotificationUrgency.URGENT: ["feishu"],
            NotificationUrgency.CRITICAL: [],
        }
        with pytest.raises(ValidationError):
            NotificationConfig.model_validate(payload)

    def test_empty_webhook_rejected(self) -> None:
        payload = _full_payload(feishu={"webhook": ""})
        with pytest.raises(ValidationError):
            NotificationConfig.model_validate(payload)

    def test_placeholder_webhook_rejected(self) -> None:
        payload = _full_payload(
            feishu={"webhook": "https://open.feishu.cn/open-apis/bot/v2/hook/..."},
        )
        with pytest.raises(ValidationError, match="placeholder"):
            NotificationConfig.model_validate(payload)


class TestWorkerConfig:
    def test_backoff_table_must_be_non_empty(self) -> None:
        payload = _full_payload(worker={"backoff_seconds_table": []})
        with pytest.raises(ValidationError, match="non-empty"):
            NotificationConfig.model_validate(payload)

    def test_backoff_table_rejects_non_positive(self) -> None:
        payload = _full_payload(worker={"backoff_seconds_table": [60, -1, 7200]})
        with pytest.raises(ValidationError, match="> 0"):
            NotificationConfig.model_validate(payload)

    def test_poll_interval_upper_bound_enforced(self) -> None:
        payload = _full_payload(worker={"poll_interval_seconds": 999})
        with pytest.raises(ValidationError):
            NotificationConfig.model_validate(payload)

    def test_parallelism_upper_bound_enforced(self) -> None:
        payload = _full_payload(worker={"parallelism": 99})
        with pytest.raises(ValidationError):
            NotificationConfig.model_validate(payload)


class TestFromYaml:
    def test_loads_repo_config_with_env(self, tmp_path: Path) -> None:
        yaml_path = tmp_path / "notification.yaml"
        yaml_path.write_text(
            dedent(
                """
                notification:
                  primary: feishu
                  feishu:
                    webhook: https://hooks.example.invalid/abc
                  urgency_routing:
                    info:     [feishu]
                    warning:  [feishu]
                    urgent:   [feishu]
                    critical: [feishu]
                  worker:
                    poll_interval_seconds: 0.5
                    batch_size: 16
                    claim_timeout_seconds: 60
                    parallelism: 1
                    backoff_seconds_table: [60, 300, 1800, 7200]
                  defaults:
                    max_retry_by_urgency:
                      info: 1
                      warning: 3
                      urgent: 4
                      critical: 6
                """
            ),
            encoding="utf-8",
        )
        cfg = NotificationConfig.from_yaml(yaml_path)
        assert cfg.worker.batch_size == 16
        assert cfg.worker.backoff_seconds_table == [60, 300, 1800, 7200]

    def test_env_substitution_resolves_known_var(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("FEISHU_BOT_WEBHOOK", "https://hooks.example.invalid/secret")
        yaml_path = tmp_path / "notification.yaml"
        yaml_path.write_text(
            dedent(
                """
                notification:
                  primary: feishu
                  feishu:
                    webhook: !env FEISHU_BOT_WEBHOOK
                  urgency_routing:
                    info:     [feishu]
                    warning:  [feishu]
                    urgent:   [feishu]
                    critical: [feishu]
                  defaults:
                    max_retry_by_urgency:
                      info: 1
                      warning: 3
                      urgent: 4
                      critical: 6
                """
            ),
            encoding="utf-8",
        )
        cfg = NotificationConfig.from_yaml(yaml_path)
        assert cfg.feishu.webhook.endswith("/secret")

    def test_env_unset_fails_closed(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.delenv("FEISHU_BOT_WEBHOOK", raising=False)
        yaml_path = tmp_path / "notification.yaml"
        yaml_path.write_text(
            dedent(
                """
                notification:
                  primary: feishu
                  feishu:
                    webhook: !env FEISHU_BOT_WEBHOOK
                  urgency_routing:
                    info:     [feishu]
                    warning:  [feishu]
                    urgent:   [feishu]
                    critical: [feishu]
                  defaults:
                    max_retry_by_urgency:
                      info: 1
                      warning: 3
                      urgent: 4
                      critical: 6
                """
            ),
            encoding="utf-8",
        )
        with pytest.raises(ValidationError):
            NotificationConfig.from_yaml(yaml_path)
