"""Pydantic v2 boundary checks for ``notification.types`` (spec §3.1)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from ict_trader.notification.types import (
    EVENT_KIND_MAX_LENGTH,
    IDEMPOTENCY_KEY_MAX_LENGTH,
    MAX_RETRY_UPPER_BOUND,
    NotificationEnqueueRequest,
    NotificationEnqueueResult,
    NotificationMessage,
    NotificationStatus,
    NotificationUrgency,
)


def _utc(seconds: int = 0) -> datetime:
    return datetime(2026, 5, 6, 12, 0, tzinfo=UTC) + timedelta(seconds=seconds)


def _valid_message_kwargs() -> dict[str, object]:
    return {
        "id": uuid4(),
        "event_kind": "setup_armed",
        "urgency": NotificationUrgency.WARNING,
        "channel": "feishu",
        "payload": {"setup_id": "abc"},
        "idempotency_key": "setup_armed:abc",
        "occurred_at": _utc(),
        "enqueued_at": _utc(1),
        "next_retry_at": _utc(2),
        "retry_count": 0,
        "max_retry": 3,
        "status": NotificationStatus.PENDING,
    }


class TestEnums:
    def test_urgency_values(self) -> None:
        assert {u.value for u in NotificationUrgency} == {
            "info",
            "warning",
            "urgent",
            "critical",
        }

    def test_status_values(self) -> None:
        assert {s.value for s in NotificationStatus} == {
            "pending",
            "claimed",
            "sent",
            "failed",
        }


class TestNotificationMessage:
    def test_round_trip(self) -> None:
        msg = NotificationMessage(**_valid_message_kwargs())  # type: ignore[arg-type]
        assert msg.event_kind == "setup_armed"
        assert msg.urgency is NotificationUrgency.WARNING

    def test_extra_field_is_forbidden(self) -> None:
        kwargs = _valid_message_kwargs()
        kwargs["unexpected"] = "boom"
        with pytest.raises(ValidationError):
            NotificationMessage(**kwargs)  # type: ignore[arg-type]

    def test_message_is_frozen(self) -> None:
        msg = NotificationMessage(**_valid_message_kwargs())  # type: ignore[arg-type]
        with pytest.raises(ValidationError):
            msg.event_kind = "mutated"  # type: ignore[misc]

    def test_event_kind_pattern_rejects_uppercase(self) -> None:
        kwargs = _valid_message_kwargs()
        kwargs["event_kind"] = "Setup_Armed"
        with pytest.raises(ValidationError):
            NotificationMessage(**kwargs)  # type: ignore[arg-type]

    def test_event_kind_max_length_enforced(self) -> None:
        kwargs = _valid_message_kwargs()
        kwargs["event_kind"] = "a" * (EVENT_KIND_MAX_LENGTH + 1)
        with pytest.raises(ValidationError):
            NotificationMessage(**kwargs)  # type: ignore[arg-type]

    def test_idempotency_key_max_length_enforced(self) -> None:
        kwargs = _valid_message_kwargs()
        kwargs["idempotency_key"] = "x" * (IDEMPOTENCY_KEY_MAX_LENGTH + 1)
        with pytest.raises(ValidationError):
            NotificationMessage(**kwargs)  # type: ignore[arg-type]

    def test_max_retry_upper_bound_enforced(self) -> None:
        kwargs = _valid_message_kwargs()
        kwargs["max_retry"] = MAX_RETRY_UPPER_BOUND + 1
        with pytest.raises(ValidationError):
            NotificationMessage(**kwargs)  # type: ignore[arg-type]

    def test_naive_datetime_is_rejected(self) -> None:
        kwargs = _valid_message_kwargs()
        kwargs["occurred_at"] = datetime(2026, 5, 6, 12, 0)
        with pytest.raises(ValidationError):
            NotificationMessage(**kwargs)  # type: ignore[arg-type]

    def test_non_utc_datetime_is_rejected(self) -> None:
        kwargs = _valid_message_kwargs()
        kwargs["occurred_at"] = datetime(
            2026,
            5,
            6,
            12,
            0,
            tzinfo=timezone(timedelta(hours=8)),
        )
        with pytest.raises(ValidationError):
            NotificationMessage(**kwargs)  # type: ignore[arg-type]


class TestNotificationEnqueueRequest:
    def test_default_channel_is_feishu(self) -> None:
        req = NotificationEnqueueRequest(
            event_kind="position_sl_hit",
            urgency=NotificationUrgency.CRITICAL,
            payload={"position_id": "p1"},
            idempotency_key="position_sl_hit:p1",
            occurred_at=_utc(),
        )
        assert req.channel == "feishu"
        assert req.max_retry is None
        assert req.initial_delay_seconds == 0.0

    def test_initial_delay_must_be_non_negative(self) -> None:
        with pytest.raises(ValidationError):
            NotificationEnqueueRequest(
                event_kind="setup_armed",
                urgency=NotificationUrgency.INFO,
                payload={},
                idempotency_key="setup_armed:abc",
                occurred_at=_utc(),
                initial_delay_seconds=-1.0,
            )

    def test_max_retry_bounds_enforced(self) -> None:
        with pytest.raises(ValidationError):
            NotificationEnqueueRequest(
                event_kind="setup_armed",
                urgency=NotificationUrgency.INFO,
                payload={},
                idempotency_key="setup_armed:abc",
                occurred_at=_utc(),
                max_retry=MAX_RETRY_UPPER_BOUND + 1,
            )


class TestNotificationEnqueueResult:
    def test_dedup_default_false(self) -> None:
        result = NotificationEnqueueResult(notification_id=uuid4(), accepted=True)
        assert result.dedup is False
        assert result.failure_reason is None
