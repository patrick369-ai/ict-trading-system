"""``JobRegistry`` — process-local mapping of ``job_name`` → ``JobHandler``.

Per ``docs/m2/scheduler_layer_contract.md`` §2.1.

The registry is the **single source of truth** for which handler the
S2 lifecycle service dispatches when ``run_job_by_name(job_name)`` is
called. It is intentionally process-local: APScheduler jobstore rows
never carry a Class reference, only the ``job_name`` string (per spec
§4.3 deserialization rule). Handlers are reconstructed at process
startup via ``build_registry(deps)`` (see ``scheduler.jobs.__init__``).
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from ict_trader.scheduler.config import JOB_NAME_REGEX
from ict_trader.scheduler.types import JobHandler

__all__ = ["JobRegistry"]


class JobRegistry:
    """Process-local registry mapping ``job_name`` → ``JobHandler`` instance."""

    def __init__(self) -> None:
        self._handlers: dict[str, JobHandler] = {}

    def register(self, name: str, handler: JobHandler) -> None:
        """Register a handler under ``name``.

        Raises:
            ValueError: ``name`` does not match ``JOB_NAME_REGEX`` /
                ``handler`` is missing the ``run`` coroutine /
                ``name`` is already registered.
        """

        if not isinstance(name, str) or not JOB_NAME_REGEX.fullmatch(name):
            raise ValueError(
                f"job_name {name!r} must match {JOB_NAME_REGEX.pattern}",
            )
        if not callable(getattr(handler, "run", None)):
            raise ValueError(
                f"handler for job {name!r} must implement async run(context)",
            )
        if name in self._handlers:
            raise ValueError(
                f"job {name!r} already registered (re-registration forbidden)",
            )
        self._handlers[name] = handler

    def get(self, name: str) -> JobHandler:
        """Return the registered handler for ``name``.

        Raises:
            KeyError: when ``name`` was never registered.
        """

        if name not in self._handlers:
            raise KeyError(f"job {name!r} not registered")
        return self._handlers[name]

    def all(self) -> Mapping[str, JobHandler]:
        """Return a read-only view of the registry."""

        return MappingProxyType(self._handlers)

    def reset(self) -> None:
        """Drop all registered handlers. Test helper."""

        self._handlers.clear()
