"""Exponential backoff helper for the notification worker.

Per ``docs/m2/notification_layer_contract.md`` §4.5:

```
next_retry_at = now + backoff_seconds_table[min(retry_count, len-1)]
```

The default table ``[60, 300, 1800, 7200]`` lives in
``WorkerConfig.backoff_seconds_table`` (``config.py``); this helper
operates on whatever table it is handed, so yaml overrides (spec §7.1)
and per-test fixtures share the same code path.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

__all__ = ["DEFAULT_BACKOFF_SECONDS_TABLE", "compute_next_retry_at"]


DEFAULT_BACKOFF_SECONDS_TABLE: tuple[float, ...] = (60.0, 300.0, 1800.0, 7200.0)


def compute_next_retry_at(
    now: datetime,
    retry_count: int,
    table: Sequence[float],
) -> datetime:
    """Return ``now + table[min(retry_count, len-1)]``.

    Per spec §4.5 ``retry_count`` is the number of failed sends already
    persisted (i.e. the next attempt's index). The table is capped at
    its last element so subsequent failures plateau instead of looping
    off the end.

    Raises:
        ValueError: ``table`` is empty or ``retry_count`` is negative.
    """

    if not table:
        raise ValueError("backoff_seconds_table must be non-empty")
    if retry_count < 0:
        raise ValueError("retry_count must be >= 0")
    idx = min(retry_count, len(table) - 1)
    delta_seconds = float(table[idx])
    return now + timedelta(seconds=delta_seconds)
