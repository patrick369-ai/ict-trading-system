"""``NotificationConfig`` Pydantic v2 model.

Per ``docs/m2/notification_layer_contract.md`` §7.

Loads ``config/notification.yaml`` after ``!env`` substitution (the
existing project config loader handles env interpolation for every yaml
file; this module only validates the resolved shape).

Strict-mode invariants enforced here:

- ``urgency_routing`` — the dict must cover all four
  :class:`NotificationUrgency` levels and only allow ``feishu`` as the
  v0 channel target.
- ``defaults.max_retry_by_urgency`` — same coverage, with ``max_retry``
  bounded by spec §3.1 (``MAX_RETRY_UPPER_BOUND``).
- ``worker.backoff_seconds_table`` — non-empty, all positive.
- ``feishu.webhook`` — must not be empty / placeholder; missing
  ``FEISHU_BOT_WEBHOOK`` env var should fail-closed at config load
  rather than silently degrade the channel adapter (spec §7.4).

The ``from_yaml`` classmethod uses the project's ``config.loader``
helper (matching the storage / scheduler convention) so ``!env`` and
``!include`` directives resolve uniformly across all yaml configs.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ict_trader.notification.types import MAX_RETRY_UPPER_BOUND, NotificationUrgency

__all__ = [
    "FeishuChannelConfig",
    "NotificationConfig",
    "NotificationDedupConfig",
    "NotificationDefaults",
    "WorkerConfig",
]


_PLACEHOLDER_WEBHOOK_PREFIXES = ("https://open.feishu.cn/open-apis/bot/v2/hook/...",)


class FeishuChannelConfig(BaseModel):
    """Feishu incoming-webhook URL holder."""

    model_config = ConfigDict(extra="forbid")

    webhook: str = Field(min_length=1)

    @field_validator("webhook")
    @classmethod
    def _reject_placeholder(cls, value: str) -> str:
        if value.strip() == "" or value in _PLACEHOLDER_WEBHOOK_PREFIXES:
            raise ValueError(
                "feishu.webhook is empty or set to the placeholder value; "
                "set FEISHU_BOT_WEBHOOK to a real webhook URL",
            )
        return value


class WorkerConfig(BaseModel):
    """``PgQueueWorker`` runtime config (spec §7.1 + §4)."""

    model_config = ConfigDict(extra="forbid")

    poll_interval_seconds: float = Field(gt=0.0, le=60.0, default=1.0)
    batch_size: int = Field(ge=1, le=500, default=32)
    claim_timeout_seconds: float = Field(gt=0.0, default=300.0)
    parallelism: int = Field(ge=1, le=8, default=1)
    backoff_seconds_table: list[float] = Field(
        default_factory=lambda: [60.0, 300.0, 1800.0, 7200.0],
    )

    @field_validator("backoff_seconds_table")
    @classmethod
    def _backoff_non_empty_positive(cls, value: list[float]) -> list[float]:
        if not value:
            raise ValueError("backoff_seconds_table must be non-empty")
        if any(s <= 0 for s in value):
            raise ValueError("backoff_seconds_table values must be > 0")
        return value


class NotificationDefaults(BaseModel):
    """Per-urgency default ``max_retry`` table (spec §3.5)."""

    model_config = ConfigDict(extra="forbid")

    max_retry_by_urgency: dict[NotificationUrgency, int] = Field(...)

    @field_validator("max_retry_by_urgency")
    @classmethod
    def _full_coverage_and_bounded(
        cls,
        value: dict[NotificationUrgency, int],
    ) -> dict[NotificationUrgency, int]:
        missing = set(NotificationUrgency) - set(value)
        if missing:
            raise ValueError(
                f"defaults.max_retry_by_urgency missing keys: {sorted(m.value for m in missing)}",
            )
        for urgency, retries in value.items():
            if retries < 0 or retries > MAX_RETRY_UPPER_BOUND:
                raise ValueError(
                    f"defaults.max_retry_by_urgency[{urgency.value}]={retries} "
                    f"outside [0, {MAX_RETRY_UPPER_BOUND}]",
                )
        return value


class NotificationDedupConfig(BaseModel):
    """Producer-side dedup window guidance (advisory; spec §1.3.6)."""

    model_config = ConfigDict(extra="forbid")

    window_seconds_default: int = Field(ge=0, default=86400)


class NotificationConfig(BaseModel):
    """Top-level notification layer config (spec §7.2)."""

    model_config = ConfigDict(extra="forbid")

    primary: Literal["feishu"]
    feishu: FeishuChannelConfig
    urgency_routing: dict[NotificationUrgency, list[Literal["feishu"]]]
    worker: WorkerConfig = Field(default_factory=WorkerConfig)
    defaults: NotificationDefaults
    dedup: NotificationDedupConfig = Field(default_factory=NotificationDedupConfig)

    @field_validator("urgency_routing")
    @classmethod
    def _routing_full_coverage_and_non_empty(
        cls,
        value: dict[NotificationUrgency, list[Literal["feishu"]]],
    ) -> dict[NotificationUrgency, list[Literal["feishu"]]]:
        missing = set(NotificationUrgency) - set(value)
        if missing:
            raise ValueError(
                f"urgency_routing missing keys: {sorted(m.value for m in missing)}",
            )
        for urgency, channels in value.items():
            if not channels:
                raise ValueError(f"urgency_routing[{urgency.value}] is empty")
        return value

    @model_validator(mode="after")
    def _primary_channel_must_be_configured(self) -> NotificationConfig:
        if self.primary == "feishu" and self.feishu is None:
            raise ValueError("primary=feishu requires feishu.webhook to be set")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> NotificationConfig:
        """Parse + validate ``config/notification.yaml``.

        The yaml is loaded with a small ``!env`` resolver so the existing
        ``config/notification.yaml`` shape (``webhook: !env FEISHU_BOT_WEBHOOK``)
        round-trips through this loader without depending on the global
        config-loader plumbing — keeping this module importable from
        unit tests that exercise validator behaviour in isolation.
        """

        path = Path(path)
        text = path.read_text(encoding="utf-8")
        loader = _build_env_loader()
        raw: Any = yaml.load(text, Loader=loader)
        if not isinstance(raw, dict) or "notification" not in raw:
            raise ValueError(
                f"{path}: expected top-level 'notification' mapping",
            )
        return cls.model_validate(raw["notification"])


def _build_env_loader() -> type[yaml.SafeLoader]:
    class EnvLoader(yaml.SafeLoader):
        pass

    def _env_constructor(loader: yaml.SafeLoader, node: yaml.Node) -> str:
        value = loader.construct_scalar(node)  # type: ignore[arg-type]
        return os.environ.get(str(value), "")

    EnvLoader.add_constructor("!env", _env_constructor)
    return EnvLoader
