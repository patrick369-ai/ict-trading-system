"""v0 logging bootstrap placeholder.

Per ``docs/m2/cli_layer_contract.md`` §5.3.

The real ``structlog.configure`` + JSON formatter + contextvars wiring
lands in INN-LEAD-Observability batch. This v0 placeholder keeps the
callable signature stable so the daemon startup sequence does not have
to change when the real implementation lands.
"""

from __future__ import annotations

import logging
from typing import Literal

LogFormat = Literal["json", "text"]

_BOOTSTRAPPED = False


def bootstrap_logging(*, log_format: LogFormat = "json") -> None:
    """Configure stdlib logging once per process.

    Idempotent: subsequent calls log the second invocation but do not
    re-add handlers. The callable signature is locked; the real
    structlog wiring will replace the body without touching the
    daemon-side caller.
    """

    global _BOOTSTRAPPED
    log = logging.getLogger("ict_trader.cli")
    if _BOOTSTRAPPED:
        log.debug("bootstrap_logging_called_again log_format=%s", log_format)
        return

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    _BOOTSTRAPPED = True
    log.info("logging_bootstrap_placeholder log_format=%s", log_format)


def _reset_for_test() -> None:
    """Test helper: drop the idempotency latch so a fresh bootstrap can run."""

    global _BOOTSTRAPPED
    _BOOTSTRAPPED = False


__all__ = ["LogFormat", "bootstrap_logging"]
