"""Shared scheduler handler plumbing (placeholders, base helpers).

Per ``docs/m2/scheduler_layer_contract.md`` §2.2 — the ``handlers``
package is a small home for cross-job utilities like the ``PendingHandler``
placeholder. Per-job business handlers live in ``scheduler.jobs.<name>``.
"""

from __future__ import annotations

from ict_trader.scheduler.handlers._pending import PendingHandler

__all__ = ["PendingHandler"]
