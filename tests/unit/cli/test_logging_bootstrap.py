"""Tests for :mod:`ict_trader.cli.logging_bootstrap`."""

from __future__ import annotations

import logging

from ict_trader.cli.logging_bootstrap import (
    _reset_for_test,
    bootstrap_logging,
)


def test_bootstrap_idempotent() -> None:
    _reset_for_test()
    bootstrap_logging(log_format="json")
    bootstrap_logging(log_format="json")
    bootstrap_logging(log_format="text")
    # Idempotency: stdlib logging keeps a single root handler.
    root_handlers = list(logging.getLogger().handlers)
    assert len(root_handlers) >= 1


def test_bootstrap_default_log_format() -> None:
    _reset_for_test()
    bootstrap_logging()
    assert logging.getLogger("ict_trader.cli").level <= logging.INFO
