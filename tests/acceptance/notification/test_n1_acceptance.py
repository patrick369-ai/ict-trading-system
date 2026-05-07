"""INN-168 — Notification N1 acceptance scenarios (real PG + real adapter).

Five mandatory scenarios from INN-168 issue body:

1. ``test_worker_crash_mid_process_no_duplicate`` — worker is killed mid
   send, reset is performed via the spec §4.6 manual SQL, the next
   worker re-claims and sends; queue ends up empty, DLQ has zero rows,
   the message is delivered exactly once (no double-fire).
2. ``test_backoff_schedule_matches_60s_5min_30min_2h`` — production
   default ``[60, 300, 1800, 7200]`` is what the yaml ships with **and**
   the worker walks the table per spec §4.5 (capped at the last entry
   when ``retry_count`` exceeds the table length).
3. ``test_feishu_5xx_then_success_retries_to_sent`` — real
   :class:`FeishuWebhookAdapter` against an httpx mock that returns 503
   first and 200 ``{"code": 0}`` second; row ends up ``status='sent'``
   with ``retry_count=1``.
4. ``test_message_dedup_idempotency_key`` — concurrent enqueue of the
   same ``idempotency_key`` collapses to a single queue row, the worker
   sends exactly once, no DLQ residue.
5. ``test_dlq_full_graceful_degrade`` — 30 messages all fail
   permanently, every one lands in the DLQ, the worker keeps polling,
   and a fresh enqueue immediately after still succeeds (the producer
   path is not blocked / corrupted by DLQ pressure).

Plus a real-Feishu smoke that is gated on ``ICT_FEISHU_REAL_SEND=1`` +
``FEISHU_BOT_WEBHOOK`` per the INN-168 DoD ("Feishu 真实发送 message_id
列于 PR body / dev account"). When the env vars are absent the test is
skipped with an actionable reason — see the INN-168 result comment for
the blocker / CCR escalation.

Per spec §1.3.7 the webhook URL must never appear in logs / payload /
error messages; the test fixtures keep webhook URLs out of stdout by
construction (httpx.MockTransport intercepts before any URL is logged).
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import yaml
from sqlalchemy import select, text

from ict_trader.notification.audit import AUDIT_STAGE
from ict_trader.notification.backoff import (
    DEFAULT_BACKOFF_SECONDS_TABLE,
    compute_next_retry_at,
)
from ict_trader.notification.channels.base import (
    NotificationChannelAdapter,
    SendOutcome,
    SendResult,
)
from ict_trader.notification.channels.feishu import FeishuWebhookAdapter
from ict_trader.notification.channels.registry import ChannelAdapterRegistry
from ict_trader.notification.client import NotificationClient
from ict_trader.notification.config import NotificationConfig
from ict_trader.notification.repository import (
    NotificationQueueORM,
    NotificationQueueRepo,
)
from ict_trader.notification.types import (
    NotificationEnqueueRequest,
    NotificationStatus,
    NotificationUrgency,
)
from ict_trader.notification.worker import PgQueueWorker
from ict_trader.storage.db import transactional_session
from ict_trader.storage.models import AuditLogORM

pytestmark = pytest.mark.asyncio


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _request(
    *,
    event_kind: str = "system_error",
    urgency: NotificationUrgency = NotificationUrgency.WARNING,
    idempotency_key: str | None = None,
    payload: dict[str, Any] | None = None,
    max_retry: int | None = None,
    initial_delay_seconds: float = 0.0,
) -> NotificationEnqueueRequest:
    return NotificationEnqueueRequest(
        event_kind=event_kind,
        urgency=urgency,
        channel="feishu",
        payload=payload or {"reason": "acceptance_smoke"},
        idempotency_key=idempotency_key or f"{event_kind}:{uuid.uuid4()}",
        occurred_at=_utc_now(),
        max_retry=max_retry,
        initial_delay_seconds=initial_delay_seconds,
    )


async def _count(storage: Any, table: str) -> int:
    async with storage.session_factory() as session:
        result = await session.execute(text(f"SELECT COUNT(*) FROM {table}"))
        return int(result.scalar_one())


async def _fetch_queue(
    storage: Any,
    *,
    notification_id: uuid.UUID,
) -> NotificationQueueORM | None:
    async with storage.session_factory() as session:
        result = await session.execute(
            select(NotificationQueueORM).where(
                NotificationQueueORM.id == notification_id,
            ),
        )
        row: NotificationQueueORM | None = result.scalar_one_or_none()
        return row


async def _wait_until(
    predicate: Callable[[], Any],
    *,
    timeout: float,
    interval: float = 0.05,
    description: str = "predicate",
) -> None:
    """Poll ``predicate`` until it returns truthy or ``timeout`` expires.

    The acceptance suite cannot use ``await asyncio.sleep(<long>)`` to
    let the worker drain (production backoff is minutes-scale). Instead
    every assertion polls the DB until the worker reaches the expected
    state — bounded by ``timeout`` so a hung worker fails the test
    quickly instead of hanging the suite.
    """

    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        result = predicate()
        if asyncio.iscoroutine(result):
            result = await result
        if result:
            return
        await asyncio.sleep(interval)
    raise AssertionError(f"timeout waiting for {description} after {timeout:.2f}s")


# ---------------------------------------------------------------------------
# Adapter doubles
# ---------------------------------------------------------------------------


class RecordingAdapter(NotificationChannelAdapter):
    """Capture ``send`` invocations + return a scripted outcome.

    ``script`` is consumed in order; once exhausted the adapter keeps
    returning the last entry. ``calls`` records every dispatched
    :class:`NotificationMessage` so scenario assertions can assert on
    send count + ordering without inspecting Prometheus counters.
    """

    channel = "feishu"

    def __init__(self, script: Sequence[SendResult]) -> None:
        self._script: list[SendResult] = list(script)
        self.calls: list[uuid.UUID] = []

    async def send(self, message: Any) -> SendResult:
        self.calls.append(message.id)
        return self._script[min(len(self.calls) - 1, len(self._script) - 1)]

    async def aclose(self) -> None:
        return None


class HangingAdapter(NotificationChannelAdapter):
    """Block on ``send`` forever; resume + return ``OK`` only after release.

    Used by the worker-crash scenario: the worker enters ``send``, the
    test cancels the worker task while the call is in-flight, the row
    stays in ``status='claimed'`` exactly as a real OOM kill would
    leave it (per spec §4.6 stale claim model). Once the test resets
    the claim manually + spawns a fresh worker the adapter is set
    ``release()`` so the second attempt completes successfully.
    """

    channel = "feishu"

    def __init__(self) -> None:
        self._gate = asyncio.Event()
        self.calls: list[uuid.UUID] = []
        self.completed: list[uuid.UUID] = []

    def release(self) -> None:
        self._gate.set()

    async def send(self, message: Any) -> SendResult:
        self.calls.append(message.id)
        await self._gate.wait()
        self.completed.append(message.id)
        return SendResult(outcome=SendOutcome.OK, http_status=200)

    async def aclose(self) -> None:
        self.release()


def _registry_with(adapter: NotificationChannelAdapter) -> ChannelAdapterRegistry:
    registry = ChannelAdapterRegistry()
    registry.register(adapter)
    return registry


# ---------------------------------------------------------------------------
# Scenario 1 — worker crash mid-process: no duplicate, no DLQ residue
# ---------------------------------------------------------------------------


async def test_worker_crash_mid_process_no_duplicate(
    pg_storage: Any,
    notification_config: NotificationConfig,
) -> None:
    """Crash mid-send → reset claim → next worker delivers exactly once."""

    client = NotificationClient(storage=pg_storage, config=notification_config)
    enqueue_result = await client.enqueue(
        _request(
            event_kind="position_sl_hit",
            urgency=NotificationUrgency.CRITICAL,
            idempotency_key=f"position_sl_hit:{uuid.uuid4()}",
            payload={"position_id": "P-1", "sl": 18250.00},
        ),
    )
    assert enqueue_result.accepted is True
    notification_id = enqueue_result.notification_id

    hanging = HangingAdapter()
    worker_a = PgQueueWorker.from_config(
        notification_config,
        storage=pg_storage,
        adapter_registry=_registry_with(hanging),
        worker_id="worker_a",
    )
    await worker_a.start()
    await _wait_until(
        lambda: len(hanging.calls) == 1,
        timeout=5.0,
        description="hanging adapter invoked",
    )

    row = await _fetch_queue(pg_storage, notification_id=notification_id)
    assert row is not None
    assert row.status == NotificationStatus.CLAIMED.value
    assert row.claimed_by == "worker_a"

    # Simulate OOM kill: cancel the in-flight task without draining and
    # leave the row stuck in ``claimed``. ``shutdown(drain=False)`` is
    # the closest real-world analogue — drain=True would await the
    # hanging send forever.
    await worker_a.shutdown(drain=False, timeout=1.0)

    # Spec §4.6: v0 has no automatic stale-claim sweep, the runbook
    # resets stuck rows manually. Replicate that SQL here.
    async with pg_storage.session_factory() as session, session.begin():
        await session.execute(
            text(
                "UPDATE notification_queue "
                "SET status='pending', claimed_at=NULL, claimed_by=NULL "
                "WHERE status='claimed'",
            ),
        )

    second_adapter = RecordingAdapter(
        [SendResult(outcome=SendOutcome.OK, http_status=200)],
    )
    worker_b = PgQueueWorker.from_config(
        notification_config,
        storage=pg_storage,
        adapter_registry=_registry_with(second_adapter),
        worker_id="worker_b",
    )
    await worker_b.start()
    try:
        await _wait_until(
            lambda: len(second_adapter.calls) == 1,
            timeout=5.0,
            description="second worker delivered the message",
        )
        await _wait_until(
            lambda: _is_sent(pg_storage, notification_id),
            timeout=5.0,
            description="row marked sent",
        )
    finally:
        await worker_b.shutdown(drain=True, timeout=5.0)

    # Exactly one successful attempt actually flushed (the cancellation
    # never let the hanging adapter complete).
    assert hanging.completed == []
    assert second_adapter.calls.count(notification_id) == 1

    # No duplicate row, no DLQ entry.
    assert await _count(pg_storage, "notification_queue") == 1
    assert await _count(pg_storage, "notification_dlq") == 0
    final = await _fetch_queue(pg_storage, notification_id=notification_id)
    assert final is not None
    assert final.status == NotificationStatus.SENT.value
    assert final.retry_count == 0


async def _is_sent(
    pg_storage: Any,
    notification_id: uuid.UUID,
) -> bool:
    row = await _fetch_queue(pg_storage, notification_id=notification_id)
    return row is not None and row.status == NotificationStatus.SENT.value


# ---------------------------------------------------------------------------
# Scenario 2 — backoff 60s / 5min / 30min / 2h
# ---------------------------------------------------------------------------


async def test_backoff_table_matches_production_defaults() -> None:
    """The yaml + the in-code default both match the spec §4.5 schedule.

    The seconds-scale table the worker tests use elsewhere in this file
    is a deliberate test override (sub-second poll cadence). The
    production default that ships in ``config/notification.yaml`` —
    ``[60, 300, 1800, 7200]`` — is the one Patrick called out by name
    in the INN-168 issue body and the one a paper-run daemon will load.
    """

    expected = [60.0, 300.0, 1800.0, 7200.0]

    class _IgnoreEnvLoader(yaml.SafeLoader):
        pass

    _IgnoreEnvLoader.add_constructor(
        "!env",
        lambda loader, node: loader.construct_scalar(node),  # type: ignore[arg-type]
    )

    yaml_path = "config/notification.yaml"
    with open(yaml_path, encoding="utf-8") as fh:
        document = yaml.load(fh, Loader=_IgnoreEnvLoader)
    table = document["notification"]["worker"]["backoff_seconds_table"]
    assert [float(v) for v in table] == expected, (
        f"production yaml backoff_seconds_table drift: {table}"
    )

    assert list(DEFAULT_BACKOFF_SECONDS_TABLE) == expected, (
        "DEFAULT_BACKOFF_SECONDS_TABLE drifted from spec §4.5"
    )

    # Confirm the formula: ``next_retry_at - now`` matches table[idx]
    # exactly for retry_count=0..3 and caps at the last entry beyond.
    now = datetime(2026, 5, 7, tzinfo=UTC)
    for retry_count, expected_seconds in enumerate(expected):
        next_at = compute_next_retry_at(now, retry_count, expected)
        assert (next_at - now).total_seconds() == pytest.approx(expected_seconds)
    capped = compute_next_retry_at(now, retry_count=99, table=expected)
    assert (capped - now).total_seconds() == pytest.approx(expected[-1])


async def test_backoff_schedule_advances_through_full_table(
    pg_storage: Any,
    notification_config: NotificationConfig,
) -> None:
    """Worker walks the full back-off table — one independent row per index.

    Spec §4.5: on each transient failure the worker writes
    ``next_retry_at = last_attempted_at + table[min(retry_count, len-1)]``
    where ``retry_count`` is the *pre-bump* count.

    Driving a single row through every table index in sequence races
    the worker (sub-second intervals + 0.1s poll → the second retry
    can fire before the test reads the first). Instead we seed five
    independent rows whose ``retry_count`` already covers
    ``[0, 1, 2, 3, 99]`` — a single dispatch then advances each row
    by exactly one index, and each row's stored
    ``next_retry_at - last_attempted_at`` must equal
    ``table[min(seed_retry_count, len-1)]``. ``retry_count=99`` exercises
    the cap so the table beyond its length stays bounded.

    ``max_retry`` for every seed row is set high enough that none of
    them roll into the DLQ during the test (we are validating the
    advance-and-cap formula, not the DLQ transition — that lives in
    the dedicated DLQ scenario).
    """

    expected_table = list(notification_config.worker.backoff_seconds_table)
    # Seed retry_count covers every table index (0..3) and the cap.
    # ``18`` exercises the ``min(retry_count, len-1)`` cap (table has
    # only 4 entries so any value >= 3 collapses to ``table[3]``) while
    # leaving headroom under ``max_retry=20`` so the cap row stays in
    # ``pending`` after the dispatch instead of rolling into the DLQ
    # (post-bump retry_count = 19 < max_retry = 20).
    seeds: list[tuple[int, float]] = [
        (idx, expected_table[min(idx, len(expected_table) - 1)])
        for idx in (0, 1, 2, 3, 18)
    ]

    seeded_ids: list[uuid.UUID] = []
    base_time = _utc_now() - timedelta(seconds=10)
    async with pg_storage.session_factory() as session, session.begin():
        for retry_count, _expected in seeds:
            new_id = uuid.uuid4()
            seeded_ids.append(new_id)
            session.add(
                NotificationQueueORM(
                    id=new_id,
                    event_kind="setup_armed",
                    urgency=NotificationUrgency.WARNING.value,
                    channel="feishu",
                    payload={"seed_retry_count": retry_count},
                    idempotency_key=f"backoff_seed:{retry_count}:{new_id}",
                    occurred_at=base_time,
                    enqueued_at=base_time,
                    next_retry_at=base_time,
                    retry_count=retry_count,
                    max_retry=20,
                    status=NotificationStatus.PENDING.value,
                ),
            )

    transient = RecordingAdapter(
        [
            SendResult(
                outcome=SendOutcome.TRANSIENT_FAILURE,
                error_class="FeishuTransientHTTP",
                error_message="HTTP 503",
                http_status=503,
            ),
        ],
    )
    worker = PgQueueWorker.from_config(
        notification_config,
        storage=pg_storage,
        adapter_registry=_registry_with(transient),
        worker_id="worker_backoff_seed",
    )

    # Drive a single dispatch cycle deterministically — no run-forever
    # loop, so back-to-back retries cannot race the assertions below.
    claimed = await worker._claim_batch()
    assert {row.id for row in claimed} == set(seeded_ids)
    await worker._dispatch_batch(claimed)

    for (seed_retry_count, expected_delay), seeded_id in zip(
        seeds, seeded_ids, strict=True,
    ):
        row = await _fetch_queue(pg_storage, notification_id=seeded_id)
        assert row is not None, f"seed row {seeded_id} disappeared"
        assert row.status == NotificationStatus.PENDING.value, (
            f"seed retry={seed_retry_count} did not return to pending"
        )
        assert row.retry_count == seed_retry_count + 1, (
            f"seed retry={seed_retry_count}: pre-bump expected, "
            f"observed retry_count={row.retry_count}"
        )
        attempted = row.last_attempted_at
        assert attempted is not None
        actual_delay = (row.next_retry_at - attempted).total_seconds()
        assert actual_delay == pytest.approx(expected_delay, abs=0.05), (
            f"seed retry_count={seed_retry_count}: expected delay "
            f"{expected_delay}s, got {actual_delay}s"
        )

    assert await _count(pg_storage, "notification_dlq") == 0


# ---------------------------------------------------------------------------
# Scenario 3 — Feishu API 5xx → retry → success
# ---------------------------------------------------------------------------


async def test_feishu_5xx_then_success_retries_to_sent(
    pg_storage: Any,
    notification_config: NotificationConfig,
) -> None:
    """Real ``FeishuWebhookAdapter`` survives a 503 and succeeds on retry."""

    call_log: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if not call_log:
            call_log.append(503)
            return httpx.Response(503, json={"msg": "feishu transient"})
        call_log.append(200)
        return httpx.Response(200, json={"code": 0, "msg": "success"})

    transport = httpx.MockTransport(handler)
    http_client = httpx.AsyncClient(transport=transport)
    adapter = FeishuWebhookAdapter(
        webhook_url="https://example.invalid/webhook-test",
        http_client=http_client,
    )

    client = NotificationClient(storage=pg_storage, config=notification_config)
    res = await client.enqueue(
        _request(
            event_kind="position_tp_hit",
            urgency=NotificationUrgency.URGENT,
            payload={"tp_index": 1, "realized_pnl": 90.50},
            max_retry=3,
        ),
    )
    notification_id = res.notification_id

    worker = PgQueueWorker.from_config(
        notification_config,
        storage=pg_storage,
        adapter_registry=_registry_with(adapter),
        worker_id="worker_feishu",
    )
    await worker.start()
    try:
        await _wait_until(
            lambda: len(call_log) >= 2,
            timeout=10.0,
            description="adapter attempted send twice",
        )
        await _wait_until(
            lambda: _is_sent(pg_storage, notification_id),
            timeout=10.0,
            description="row marked sent after retry",
        )
    finally:
        await worker.shutdown(drain=True, timeout=5.0)
        await http_client.aclose()

    assert call_log == [503, 200]
    final = await _fetch_queue(pg_storage, notification_id=notification_id)
    assert final is not None
    assert final.status == NotificationStatus.SENT.value
    assert final.retry_count == 1
    assert final.last_error_class is None  # cleared by ``mark_sent``
    assert await _count(pg_storage, "notification_dlq") == 0


# ---------------------------------------------------------------------------
# Scenario 4 — message dedup via ``idempotency_key``
# ---------------------------------------------------------------------------


async def test_message_dedup_idempotency_key(
    pg_storage: Any,
    notification_config: NotificationConfig,
) -> None:
    """Concurrent enqueue of one ``idempotency_key`` collapses to one row."""

    idempotency_key = f"daily_pnl_summary:{uuid.uuid4()}"

    def _build_request() -> NotificationEnqueueRequest:
        return _request(
            event_kind="daily_pnl_summary",
            urgency=NotificationUrgency.INFO,
            idempotency_key=idempotency_key,
            payload={"date": "2026-05-07", "pnl": 250.00},
        )

    client = NotificationClient(storage=pg_storage, config=notification_config)
    results = await asyncio.gather(
        *(client.enqueue(_build_request()) for _ in range(5)),
    )

    accepted = [r for r in results if r.accepted]
    deduped = [r for r in results if r.dedup]
    assert len(accepted) == 1, (
        f"expected exactly one accepted enqueue, got {len(accepted)}"
    )
    assert len(deduped) == 4
    assert all(r.notification_id == accepted[0].notification_id for r in results)

    # Repo view: still one row, one idempotency_key.
    async with pg_storage.session_factory() as session:
        repo = NotificationQueueRepo(session)
        msg = await repo.fetch_by_idempotency_key(idempotency_key)
    assert msg is not None
    assert msg.id == accepted[0].notification_id

    # Worker should send exactly once.
    adapter = RecordingAdapter(
        [SendResult(outcome=SendOutcome.OK, http_status=200)],
    )
    worker = PgQueueWorker.from_config(
        notification_config,
        storage=pg_storage,
        adapter_registry=_registry_with(adapter),
        worker_id="worker_dedup",
    )
    await worker.start()
    try:
        await _wait_until(
            lambda: _is_sent(pg_storage, accepted[0].notification_id),
            timeout=5.0,
            description="dedup row sent",
        )
    finally:
        await worker.shutdown(drain=True, timeout=5.0)

    assert len(adapter.calls) == 1
    assert adapter.calls[0] == accepted[0].notification_id
    assert await _count(pg_storage, "notification_queue") == 1
    assert await _count(pg_storage, "notification_dlq") == 0


# ---------------------------------------------------------------------------
# Scenario 5 — DLQ pressure: graceful degrade, producer remains healthy
# ---------------------------------------------------------------------------


async def test_dlq_full_graceful_degrade(
    pg_storage: Any,
    notification_config: NotificationConfig,
) -> None:
    """30 messages permanent-fail → all DLQ'd, queue drains, producer OK.

    "DLQ full" in this contract has no fixed cap (``notification_dlq``
    is a regular PG table per spec §2.3). The acceptance behaviour the
    INN-168 issue body asks for is *graceful degrade*: the worker
    keeps polling, every failure is captured, and a fresh enqueue
    after the wave still lands in the queue + sends.
    """

    n_failures = 30

    client = NotificationClient(storage=pg_storage, config=notification_config)
    failure_ids: list[uuid.UUID] = []
    for index in range(n_failures):
        res = await client.enqueue(
            _request(
                event_kind="system_error",
                urgency=NotificationUrgency.WARNING,
                idempotency_key=f"system_error:dlq_wave:{index}",
                payload={"index": index},
                max_retry=0,  # any failure → straight to DLQ via the
                # ``retry_count + 1 >= max_retry`` branch in
                # ``PgQueueWorker._finalize``.
            ),
        )
        assert res.accepted is True
        failure_ids.append(res.notification_id)

    permanent = RecordingAdapter(
        [
            SendResult(
                outcome=SendOutcome.PERMANENT_FAILURE,
                error_class="FeishuClientHTTP",
                error_message="HTTP 400",
                http_status=400,
            ),
        ],
    )
    worker = PgQueueWorker.from_config(
        notification_config,
        storage=pg_storage,
        adapter_registry=_registry_with(permanent),
        worker_id="worker_dlq",
    )
    await worker.start()
    try:
        await _wait_until(
            lambda: _wave_drained(pg_storage, n_failures),
            timeout=20.0,
            description="all messages drained to DLQ",
        )
    finally:
        await worker.shutdown(drain=True, timeout=10.0)

    assert await _count(pg_storage, "notification_queue") == 0
    assert await _count(pg_storage, "notification_dlq") == n_failures
    assert len(permanent.calls) == n_failures

    # Audit trail records every DLQ transition exactly once with
    # ``failure_reason='permanent_failure'``.
    async with pg_storage.session_factory() as session:
        result = await session.execute(
            select(AuditLogORM).where(
                AuditLogORM.stage == AUDIT_STAGE,
                AuditLogORM.subject_kind == "notification_dlq",
            ),
        )
        rows = result.scalars().all()
    assert len(rows) == n_failures
    assert all(row.failure_reason == "permanent_failure" for row in rows)

    # Producer is still healthy: a brand-new enqueue lands in the
    # queue + a fresh worker sends it successfully.
    fresh_res = await client.enqueue(
        _request(
            event_kind="setup_filled",
            urgency=NotificationUrgency.INFO,
            idempotency_key=f"setup_filled:graceful:{uuid.uuid4()}",
            payload={"after": "dlq_wave"},
        ),
    )
    assert fresh_res.accepted is True

    success_adapter = RecordingAdapter(
        [SendResult(outcome=SendOutcome.OK, http_status=200)],
    )
    success_worker = PgQueueWorker.from_config(
        notification_config,
        storage=pg_storage,
        adapter_registry=_registry_with(success_adapter),
        worker_id="worker_post_dlq",
    )
    await success_worker.start()
    try:
        await _wait_until(
            lambda: _is_sent(pg_storage, fresh_res.notification_id),
            timeout=5.0,
            description="post-DLQ enqueue sent",
        )
    finally:
        await success_worker.shutdown(drain=True, timeout=5.0)

    assert success_adapter.calls == [fresh_res.notification_id]
    assert await _count(pg_storage, "notification_dlq") == n_failures


async def _wave_drained(
    pg_storage: Any,
    n_failures: int,
) -> bool:
    queue_depth = await _count(pg_storage, "notification_queue")
    dlq_depth = await _count(pg_storage, "notification_dlq")
    return queue_depth == 0 and dlq_depth >= n_failures


# ---------------------------------------------------------------------------
# Real Feishu send (gated): captures message_id for the PR body
# ---------------------------------------------------------------------------


REAL_SEND_FLAG = "ICT_FEISHU_REAL_SEND"
REAL_SEND_WEBHOOK = "FEISHU_BOT_WEBHOOK"
REAL_SEND_RECIPIENT_HINT = "ICT_FEISHU_REAL_SEND_LABEL"


async def test_real_feishu_send_smoke(
    pg_storage: Any,
    notification_config: NotificationConfig,
    tmp_path: Any,
) -> None:
    """Live-fire one message into a dev Feishu chat (gated).

    Activation requires both env vars:

    - ``ICT_FEISHU_REAL_SEND=1`` — explicit opt-in (so accidental CI
      runs do not blast a real chat).
    - ``FEISHU_BOT_WEBHOOK=<dev URL>`` — incoming-webhook URL bound to
      a *dev* chat (per INN-168 the dev account, never Patrick's main
      open_id).

    On success the response payload is written to ``tmp_path`` and the
    Feishu echo body is asserted to contain the success code; the
    response body / ``message_id`` ends up in the pytest captured
    output so PR review can verify the dev send went through.
    """

    if os.environ.get(REAL_SEND_FLAG) != "1":
        pytest.skip(
            f"{REAL_SEND_FLAG}!=1; real Feishu send is opt-in. "
            "Set ICT_FEISHU_REAL_SEND=1 + FEISHU_BOT_WEBHOOK=<dev URL> "
            "to capture a live message_id for the PR body.",
        )
    webhook = os.environ.get(REAL_SEND_WEBHOOK, "").strip()
    if not webhook:
        pytest.skip(
            f"{REAL_SEND_WEBHOOK} is unset; cannot live-fire. "
            "Provide a dev Feishu incoming-webhook URL (NOT Patrick's main "
            "chat) per the INN-168 acceptance DoD.",
        )
    label = os.environ.get(REAL_SEND_RECIPIENT_HINT, "ict-qa-replay-dev")

    http_client = httpx.AsyncClient()
    real_responses: list[dict[str, Any]] = []

    class CapturingAdapter(FeishuWebhookAdapter):
        async def send(self, message: Any) -> SendResult:
            response = await self._http.post(
                self._webhook_url,
                json={
                    "msg_type": "text",
                    "content": {
                        "text": (
                            f"[INN-168 acceptance] {label} "
                            f"correlation_id={message.id} "
                            f"payload={message.payload}"
                        ),
                    },
                },
            )
            with contextlib.suppress(Exception):
                real_responses.append(response.json())
            return self._classify_response(response)

    adapter = CapturingAdapter(webhook_url=webhook, http_client=http_client)
    client = NotificationClient(storage=pg_storage, config=notification_config)
    res = await client.enqueue(
        _request(
            event_kind="system_error",
            urgency=NotificationUrgency.INFO,
            idempotency_key=f"inn168_real_send:{uuid.uuid4()}",
            payload={
                "label": label,
                "context": "INN-168 acceptance live-fire smoke",
            },
        ),
    )
    notification_id = res.notification_id

    worker = PgQueueWorker.from_config(
        notification_config,
        storage=pg_storage,
        adapter_registry=_registry_with(adapter),
        worker_id="worker_real_feishu",
    )
    await worker.start()
    try:
        await _wait_until(
            lambda: _is_sent(pg_storage, notification_id),
            timeout=15.0,
            description="real Feishu webhook returned 200 / code=0",
        )
    finally:
        await worker.shutdown(drain=True, timeout=10.0)
        await http_client.aclose()

    assert real_responses, "no Feishu response captured"
    summary = real_responses[-1]
    assert summary.get("code") == 0, f"feishu rejected payload: {summary}"
    artifact = tmp_path / "feishu_real_send_response.json"
    artifact.write_text(repr(real_responses), encoding="utf-8")
    print(f"FEISHU_REAL_SEND_RESPONSE notification_id={notification_id} body={summary}")


# ---------------------------------------------------------------------------
# Storage-layer sanity: confirm ``transactional_session`` reaches the right DB
# ---------------------------------------------------------------------------


async def test_transactional_session_round_trip(
    pg_storage: Any,
    notification_config: NotificationConfig,
) -> None:
    """Sanity: producer → repo → DLQ-pre-state matches the contract shapes."""

    client = NotificationClient(storage=pg_storage, config=notification_config)
    res = await client.enqueue(
        _request(
            event_kind="setup_filled",
            urgency=NotificationUrgency.INFO,
            payload={"executor": "acceptance"},
        ),
    )
    assert res.accepted

    async with transactional_session(pg_storage) as session:
        result = await session.execute(
            select(NotificationQueueORM).where(
                NotificationQueueORM.id == res.notification_id,
            ),
        )
        row = result.scalar_one()
    assert row.status == NotificationStatus.PENDING.value
    assert row.next_retry_at - row.enqueued_at < timedelta(seconds=1)

    # ``notification_dlq`` rows the storage layer owns are reachable
    # via the same engine.
    dlq_count = await _count(pg_storage, "notification_dlq")
    assert dlq_count == 0

    # ``audit_log`` got the enqueue row.
    async with pg_storage.session_factory() as session:
        log_rows = (
            await session.execute(
                select(AuditLogORM).where(
                    AuditLogORM.subject_id == res.notification_id,
                ),
            )
        ).scalars().all()
    assert any(row.outcome == "info" for row in log_rows)
    assert any(row.subject_kind == "notification_queue" for row in log_rows)


__all__: list[str] = []
