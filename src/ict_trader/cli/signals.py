"""Signal handler installation for the ``paper-run`` daemon.

Per ``docs/m2/cli_layer_contract.md`` §3.5.

First SIGTERM / SIGINT triggers ``shutdown_event.set()`` so the
``AsyncExitStack`` in ``paper_run`` reverses its component lifespans.
A repeated signal short-circuits to ``sys.exit(...)`` (143 / 130) so
operators can force-exit when graceful shutdown stalls beyond
``TimeoutStopSec``.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from collections.abc import Callable
from types import FrameType

logger = logging.getLogger("ict_trader.cli.signals")


def _on_signal(sig: signal.Signals, shutdown_event: asyncio.Event) -> None:
    if not shutdown_event.is_set():
        logger.info("shutdown_signal received signal=%s", sig.name)
        shutdown_event.set()
        return
    logger.warning(
        "shutdown_signal_repeated_force_exit signal=%s — exiting immediately",
        sig.name,
    )
    sys.exit(143 if sig == signal.SIGTERM else 130)


def install_signal_handlers(shutdown_event: asyncio.Event) -> None:
    """Wire SIGTERM and SIGINT to ``shutdown_event``.

    Must be called from inside the running event loop. On platforms that
    do not support ``loop.add_signal_handler`` (Windows under
    ``ProactorEventLoop``) the function falls back to ``signal.signal``
    so the daemon at least gets a synchronous interrupt; production
    deployment is Linux + systemd so the fallback is best-effort only.
    """

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(
                sig, _signal_callback_factory(sig, shutdown_event)
            )
        except NotImplementedError:
            signal.signal(
                sig, _sync_signal_handler_factory(sig, shutdown_event)
            )


def _signal_callback_factory(
    sig: signal.Signals, shutdown_event: asyncio.Event
) -> Callable[[], None]:
    def _callback() -> None:
        _on_signal(sig, shutdown_event)

    return _callback


def _sync_signal_handler_factory(
    sig: signal.Signals, shutdown_event: asyncio.Event
) -> Callable[[int, FrameType | None], None]:
    def _handler(_signum: int, _frame: FrameType | None) -> None:
        # Best-effort cross-platform fallback — schedule the set onto the loop.
        loop = asyncio.get_event_loop()
        loop.call_soon_threadsafe(_on_signal, sig, shutdown_event)

    return _handler


__all__ = ["install_signal_handlers"]
