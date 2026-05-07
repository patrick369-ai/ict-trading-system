"""SchedulerDeps envelope (v4 drop-Redis form).

Per ``docs/m2/scheduler_layer_contract.md`` §3.2 ``SchedulerDeps``, with
the v4 drop-Redis drift cleanup folded in (per
``docs/m2/production_tech_stack.md`` v4 §2.8 + §1):

- v3 had ``redis_client`` / ``redis_queue`` / ``redis_pubsub`` here.
  v4 drops Redis from MVP. This envelope replaces those three slots
  with:

  - ``notification_client`` (per ``notification_layer_contract.md`` §3.4)
    — durable PG-backed queue replaces ``redis_queue``. v0 type stub
    OK; real wiring lands in INN-EXEC-N1.
  - ``engine_event_callback`` — in-process asyncio callback that
    replaces ``redis_pubsub`` for cross-engine event nudges (e.g.
    ``ny_flatten`` falling back to a ``flatten_request`` event). v0
    optional; real consumers land per-engine.

- ``daily_bias_runner`` is also injected here so the ``daily_bias``
  handler does not have to wire the LLM client + bias engine itself
  (testability, separation of concerns).

- ``position_manager`` is injected for ``ny_flatten``; ``None`` means
  the handler falls back to ``engine_event_callback`` (per spec
  §3.5.3 fallback path).

The envelope is a frozen dataclass rather than a Pydantic model: it is
process-internal dependency injection plumbing, never persisted or sent
across a wire, so Pydantic field validation buys nothing here while
forcing ``arbitrary_types_allowed=True`` config + ``model_rebuild()``
chasing for the ``StorageEngine`` non-Pydantic class. Frozen dataclass
gets us immutability at the same cost as a frozen ``BaseModel``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ict_trader.scheduler.config import ScheduleConfig, SystemContext
from ict_trader.scheduler.types import (
    DailyBiasRunner,
    EngineEventCallback,
    PositionManagerProtocol,
)
from ict_trader.storage.db import StorageEngine

__all__ = ["NotificationClientProtocol", "SchedulerDeps"]


class NotificationClientProtocol:
    """v0 placeholder for ``notification.client.NotificationClient``.

    The real type lands in INN-EXEC-N1 (per
    ``notification_layer_contract.md`` §3.4). Until then the scheduler
    handlers only need a structural ``enqueue`` + ``aclose`` surface.
    Once N1 ships, this stub gets deleted in favour of importing the
    real ``NotificationClient``.
    """

    async def enqueue(self, request: Any) -> Any:
        raise NotImplementedError("notification client not yet wired (INN-EXEC-N1)")

    async def aclose(self) -> None:
        raise NotImplementedError("notification client not yet wired (INN-EXEC-N1)")


@dataclass(frozen=True, slots=True)
class SchedulerDeps:
    """Process-startup dependency envelope passed to every handler.

    Constructed once by the CLI / daemon entry point (per spec §9.2 hook).
    Handlers receive it via ``JobContext.deps`` and read fields by name;
    handlers must NOT keep references to mutable engines beyond the
    invocation boundary.
    """

    storage_engine: StorageEngine
    schedule_config: ScheduleConfig
    system_context: SystemContext

    # v4 replacements for v3 Redis triad:
    notification_client: NotificationClientProtocol | None = None
    engine_event_callback: EngineEventCallback | None = None

    # Optional per-job runners / managers; absent values trigger
    # documented fallback paths in each handler.
    daily_bias_runner: DailyBiasRunner | None = None
    position_manager: PositionManagerProtocol | None = None

    # INN-189 promoted optional runners — each handler treats ``None`` as
    # the documented "audit-only" fallback path (see the corresponding
    # ``scheduler/jobs/<name>.py``). Real Protocol shapes will land with
    # their owner engines (INN-bias-session / INN-trade-review /
    # INN-llm-cost); until then ``Any | None`` keeps the deps envelope
    # decoupled from the engine import graph.
    session_bias_runner: Any | None = None
    review_runner: Any | None = None
    llm_cost_runner: Any | None = None


def _rebuild_job_context_forward_refs() -> None:
    """Resolve the ``JobContext.deps`` ForwardRef once both modules are loaded.

    ``JobContext`` (in ``scheduler.types``) annotates its ``deps`` field
    as ``SchedulerDeps``, which is only imported under ``TYPE_CHECKING``
    there to break the import cycle. Pydantic v2 captures the annotation
    as a ForwardRef and needs ``model_rebuild`` once the real symbol is
    available — that is exactly here, at the bottom of ``deps.py`` after
    ``SchedulerDeps`` is defined and ``types`` has finished initializing.
    """

    from ict_trader.scheduler.types import JobContext

    JobContext.model_rebuild(
        _types_namespace={
            "SchedulerDeps": SchedulerDeps,
            "StorageEngine": StorageEngine,
            "ScheduleConfig": ScheduleConfig,
            "SystemContext": SystemContext,
            "NotificationClientProtocol": NotificationClientProtocol,
            "DailyBiasRunner": DailyBiasRunner,
            "EngineEventCallback": EngineEventCallback,
            "PositionManagerProtocol": PositionManagerProtocol,
        },
    )


_rebuild_job_context_forward_refs()
