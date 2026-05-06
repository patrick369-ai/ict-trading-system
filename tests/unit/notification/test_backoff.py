"""``compute_next_retry_at`` table sanity (spec §4.5)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from ict_trader.notification.backoff import (
    DEFAULT_BACKOFF_SECONDS_TABLE,
    compute_next_retry_at,
)

_NOW = datetime(2026, 5, 6, 12, 0, tzinfo=UTC)


def test_retry_count_indexes_table_directly() -> None:
    table = [60.0, 300.0, 1800.0, 7200.0]
    for idx, expected_seconds in enumerate(table):
        delta = compute_next_retry_at(_NOW, idx, table) - _NOW
        assert delta == timedelta(seconds=expected_seconds)


def test_retry_count_caps_at_last_index() -> None:
    table = [60.0, 300.0, 1800.0, 7200.0]
    capped = compute_next_retry_at(_NOW, len(table) + 5, table) - _NOW
    assert capped == timedelta(seconds=table[-1])


def test_default_table_matches_spec() -> None:
    assert DEFAULT_BACKOFF_SECONDS_TABLE == (60.0, 300.0, 1800.0, 7200.0)


def test_empty_table_raises() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        compute_next_retry_at(_NOW, 0, [])


def test_negative_retry_count_raises() -> None:
    with pytest.raises(ValueError, match="retry_count"):
        compute_next_retry_at(_NOW, -1, [60.0])


def test_first_retry_uses_first_table_entry() -> None:
    table = [42.0, 999.0]
    next_at = compute_next_retry_at(_NOW, 0, table)
    assert next_at == _NOW + timedelta(seconds=42.0)
