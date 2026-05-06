"""Scheduler S1 types.

Per ``docs/m2/scheduler_layer_contract.md`` §3.1 / §3.2 / §3.3, with the
v4 drop-Redis drift cleanup folded in:

- ``JobHandler`` Protocol — async ``run(context) -> JobResult``.
- ``JobContext`` Pydantic envelope — ``deps`` is the v4 ``SchedulerDeps``
  envelope (no Redis fields; in-process ``engine_event_callback`` instead
  of pubsub, ``notification_client`` instead of redis_queue).
- ``JobResult`` Pydantic envelope — frozen, ``extra=forbid``, four
  ``status`` literals (``ok`` / ``skipped`` / ``no_op`` / ``pending_skip``).
- ``JobInfo`` — listing shape used by the S2 lifecycle service.
- ``JobNotReadyError`` — sentinel raised by ``PendingHandler`` and
  translated to ``status="pending_skip"`` by the S2 listener.
- ``EngineEventCallback`` / ``PositionManagerProtocol`` /
  ``DailyBiasRunner`` Protocols — handler-side dependencies that the v4
  ``SchedulerDeps`` envelope wires up. Defining them here keeps the deps
  envelope free of import cycles into business engines.
"""

from __future__ import annotations

from collections.abc import Awaitable, Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal, Protocol, runtime_checkable
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

if TYPE_CHECKING:
    from ict_trader.scheduler.deps import SchedulerDeps


__all__ = [
    "DailyBiasRunner",
    "EngineEventCallback",
    "JobContext",
    "JobHandler",
    "JobInfo",
    "JobNotReadyError",
    "JobResult",
    "JobResultStatus",
    "PositionManagerProtocol",
]


JobResultStatus = Literal["ok", "skipped", "no_op", "pending_skip"]


class JobNotReadyError(RuntimeError):
    """Raised by ``PendingHandler`` when a v0 job has no real handler yet.

    The S2 listener catches this exception and records it as a
    ``status="pending_skip"`` (per scheduler spec §3.3 + §2.2 ``PendingHandler``)
    rather than ``status="error"``. Subclasses ``RuntimeError`` so that a
    handler that genuinely is pending does not surface as a fatal alert.
    """


@runtime_checkable
class JobHandler(Protocol):
    """Async callable invoked by the scheduler at trigger time.

    Per spec §3.1: ``run`` must be ``async def`` and return ``JobResult``;
    ``None`` / business-defined dicts are not permitted. Handlers must be
    idempotent (spec §1.3.2): ``coalesce=True`` + APScheduler restart
    recovery can both replay the same trigger; each handler declares its
    idempotency strategy in spec §3.5.
    """

    async def run(self, context: JobContext) -> JobResult: ...


@runtime_checkable
class EngineEventCallback(Protocol):
    """In-process async callback for cross-engine events.

    v4 replacement for ``redis_pubsub.publish``. The scheduler invokes
    this callback when a handler needs to nudge another engine (e.g.
    ``ny_flatten`` falling back to ``flatten_request`` event when the
    real ``position_manager`` interface is not yet wired). Callbacks are
    fire-and-forget from the scheduler's perspective: exceptions are
    surfaced to the listener via the handler that raised them.

    Payload shape is caller-defined; the convention is a JSON-serializable
    dict carrying at least an ``event`` key (e.g. ``"ny_flatten_requested"``).
    """

    async def __call__(self, event: Mapping[str, Any]) -> None: ...


@runtime_checkable
class PositionManagerProtocol(Protocol):
    """Optional flatten interface consumed by the ``ny_flatten`` handler.

    Real implementation lives in ``trade_manager`` scope and is not yet
    wired in M2 S1. When ``deps.position_manager`` is ``None`` the
    handler falls back to ``engine_event_callback`` (§3.5.3 fallback path).
    """

    async def flatten_all_open_positions(self, *, reason: str) -> int: ...


@runtime_checkable
class DailyBiasRunner(Protocol):
    """Wires the scheduler ``daily_bias`` handler to the daily bias engine.

    The handler does not import ``bias_engine.daily.DailyBiasEngine``
    directly: doing so would force every test fixture to construct the
    real engine. Instead the deps envelope injects a runner callable
    that returns a JSON-serializable summary dict (e.g. direction +
    confidence + warnings) plus latency + provider telemetry.

    Returned ``metrics`` mapping is merged verbatim into
    ``JobResult.metrics``; the runner is responsible for any LLM
    telemetry (provider, model, latency_ms, cost, fallback_index, ...)
    that the handler should surface.
    """

    async def run(self, *, correlation_id: UUID) -> DailyBiasRunResult: ...


class DailyBiasRunResult(BaseModel):
    """Lightweight envelope returned by ``DailyBiasRunner.run``.

    Exists alongside ``DailyBiasRunner`` so that test doubles can return
    a stable shape without depending on the full ``DailyBiasOutput`` of
    ``bias_engine.daily``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    summary: str = Field(min_length=1, max_length=512)
    metrics: dict[str, int | float | str] = Field(default_factory=dict)


class JobContext(BaseModel):
    """Per-invocation context passed by the scheduler to the handler."""

    model_config = ConfigDict(
        arbitrary_types_allowed=True,
        extra="forbid",
        frozen=True,
    )

    job_name: str = Field(min_length=1)
    job_id: str = Field(min_length=1)
    scheduled_run_time: datetime
    invoked_at: datetime
    correlation_id: UUID
    misfire_grace_time_seconds: float = Field(ge=0.0)
    is_misfire_recovery: bool = False
    deps: SchedulerDeps

    @field_validator("scheduled_run_time", "invoked_at")
    @classmethod
    def _ensure_utc_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "scheduler datetime fields must be timezone-aware",
            )
        return value


class JobResult(BaseModel):
    """Handler return shape; recorded into Prometheus + audit_log by S2."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    job_name: str = Field(min_length=1)
    correlation_id: UUID
    started_at: datetime
    finished_at: datetime
    status: JobResultStatus
    summary: str | None = None
    metrics: dict[str, int | float | str] = Field(default_factory=dict)

    @field_validator("started_at", "finished_at")
    @classmethod
    def _ensure_utc_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "scheduler datetime fields must be timezone-aware",
            )
        return value


class JobInfo(BaseModel):
    """Read-only listing shape; produced by ``AsyncIOSchedulerService.list_jobs``.

    S1 ships only the type. S2 wires the lifecycle service that builds
    instances from APScheduler ``Job`` objects + the registry.
    """

    model_config = ConfigDict(frozen=True)

    job_id: str
    job_name: str
    handler_class: str
    next_run_time: datetime | None = None
    is_pending_handler: bool = False


# Re-export awaitable helper type for callers that want to type their own
# fakes without importing ``Awaitable`` from ``collections.abc`` directly.
_AwaitableNone = Awaitable[None]
