"""Unit tests for ``ict-trader replay-import`` (RL2 — INN-181).

The driver (:func:`run_replay_import_async`) is exercised against an
in-memory ``CandleRangeFetcher``-conforming fake + a recording audit
repo; no SQLite, no PostgreSQL. Behaviour mirrors spec §3.2 line by line.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from ict_trader.cli.import_tool import (
    CAPTURE_FILE_EXTENSIONS,
    discover_capture_files,
    run_replay_import_async,
)
from ict_trader.data_pipeline.capture import (
    RecordedLiveCaptureRow,
    write_capture_jsonl,
    write_capture_parquet,
)
from ict_trader.data_pipeline.models import Candle, Timeframe


@pytest.fixture()
def base_ts() -> datetime:
    return datetime(2026, 3, 20, 13, 30, tzinfo=UTC)


def _row(
    *,
    base_ts: datetime,
    index: int,
    symbol: str = "MNQ 06-26",
    timeframe: Timeframe = Timeframe.M1,
    source_id: str = "test_source_v1",
    open_p: str = "20000.0",
) -> RecordedLiveCaptureRow:
    return RecordedLiveCaptureRow(
        symbol=symbol,
        timeframe=timeframe,
        ts_utc=base_ts + timedelta(seconds=timeframe.seconds() * index),
        open=Decimal(open_p),
        high=Decimal(open_p) + Decimal("3"),
        low=Decimal(open_p) - Decimal("3"),
        close=Decimal(open_p) + Decimal("1"),
        volume=Decimal("100"),
        is_closed=True,
        sequence_number=index,
        source_id=source_id,
    )


class FakeCandlesRepo:
    """Tiny in-memory repo that mimics ``MarketDataCandlesRepo`` API surface."""

    def __init__(self) -> None:
        self._store: dict[
            tuple[str, Timeframe, datetime, str], Candle
        ] = {}

    async def fetch_range(
        self,
        *,
        symbol: str,
        timeframe: Timeframe,
        start: datetime,
        end: datetime,
        source_id: str | None = None,
    ) -> list[Candle]:
        rows: list[Candle] = []
        for (sym, tf, ts, sid), candle in self._store.items():
            if sym != symbol or tf != timeframe:
                continue
            if source_id is not None and sid != source_id:
                continue
            if start <= ts <= end:
                rows.append(candle)
        rows.sort(key=lambda c: c.ts_utc)
        return rows

    async def insert_many(
        self,
        candles: list[Candle],
        *,
        source_id: str,
        dataset_id: str | None = None,
    ) -> int:
        added = 0
        for c in candles:
            key = (c.symbol, c.timeframe, c.ts_utc, source_id)
            if key in self._store:
                continue
            self._store[key] = c
            added += 1
        return added

    @property
    def total_rows(self) -> int:
        return len(self._store)


class FakeAuditRepo:
    """Append-only audit recorder."""

    def __init__(self) -> None:
        from ict_trader.storage.types import AuditLogEntry

        self.entries: list[AuditLogEntry] = []

    async def append(self, entry: object) -> None:
        # entry is AuditLogEntry; typed as object for Protocol-loose binding.
        self.entries.append(entry)  # type: ignore[arg-type]


@pytest.fixture()
def candles_repo() -> FakeCandlesRepo:
    return FakeCandlesRepo()


@pytest.fixture()
def audit_repo() -> FakeAuditRepo:
    return FakeAuditRepo()


def _write_jsonl(tmp: Path, rows: list[RecordedLiveCaptureRow]) -> Path:
    path = tmp / "capture.jsonl"
    write_capture_jsonl(rows, path)
    return path


def _write_parquet(tmp: Path, rows: list[RecordedLiveCaptureRow]) -> Path:
    path = tmp / "capture.parquet"
    write_capture_parquet(rows, path)
    return path


# ---------------------------------------------------------------------------
# discover_capture_files
# ---------------------------------------------------------------------------


def test_discover_capture_files_picks_jsonl_and_parquet(
    tmp_path: Path, base_ts: datetime
) -> None:
    rows = [_row(base_ts=base_ts, index=0)]
    a = tmp_path / "a"
    a.mkdir()
    p_a = _write_jsonl(a, rows)
    p_b = _write_parquet(a, rows)
    found = discover_capture_files(tmp_path)
    assert sorted(found) == sorted([p_a, p_b])


def test_discover_capture_files_recursive(
    tmp_path: Path, base_ts: datetime
) -> None:
    rows = [_row(base_ts=base_ts, index=0)]
    sub = tmp_path / "src" / "MNQ" / "1m"
    sub.mkdir(parents=True)
    p = _write_jsonl(sub, rows)
    found = discover_capture_files(tmp_path)
    assert found == [p]


def test_discover_capture_files_unknown_extension_ignored(
    tmp_path: Path,
) -> None:
    (tmp_path / "x.csv").write_text("noise")
    (tmp_path / "y.txt").write_text("noise")
    assert discover_capture_files(tmp_path) == []


def test_discover_capture_files_missing_dir_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        discover_capture_files(tmp_path / "no-such-dir")


def test_discover_capture_files_not_a_dir_raises(tmp_path: Path) -> None:
    f = tmp_path / "foo.txt"
    f.write_text("x")
    with pytest.raises(NotADirectoryError):
        discover_capture_files(f)


def test_capture_file_extensions_constant() -> None:
    assert ".jsonl" in CAPTURE_FILE_EXTENSIONS
    assert ".parquet" in CAPTURE_FILE_EXTENSIONS


# ---------------------------------------------------------------------------
# run_replay_import_async (driver)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_import_jsonl_round_trip(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    rows = [_row(base_ts=base_ts, index=i) for i in range(4)]
    _write_jsonl(tmp_path, rows)
    report = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert report.exit_code == 0
    assert report.total_inserted == 4
    assert report.total_skipped == 0
    assert candles_repo.total_rows == 4
    assert len(audit_repo.entries) == 1


@pytest.mark.asyncio
async def test_import_parquet_round_trip(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    rows = [_row(base_ts=base_ts, index=i) for i in range(3)]
    _write_parquet(tmp_path, rows)
    report = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert report.exit_code == 0
    assert report.total_inserted == 3
    assert candles_repo.total_rows == 3


@pytest.mark.asyncio
async def test_import_idempotent_second_run_zero_inserts(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    rows = [_row(base_ts=base_ts, index=i) for i in range(3)]
    _write_jsonl(tmp_path, rows)
    first = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    second = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert first.exit_code == 0
    assert second.exit_code == 0
    assert second.total_inserted == 0
    assert second.total_skipped == 3
    assert candles_repo.total_rows == 3


@pytest.mark.asyncio
async def test_import_revised_bar_conflict_returns_exit_code_2(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    initial = [_row(base_ts=base_ts, index=i, open_p="20000") for i in range(3)]
    _write_jsonl(tmp_path, initial)
    first = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert first.exit_code == 0

    # rewrite same file with divergent OHLC
    revised = [_row(base_ts=base_ts, index=i, open_p="22000") for i in range(3)]
    (tmp_path / "capture.jsonl").unlink()
    _write_jsonl(tmp_path, revised)
    second = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert second.exit_code == 2
    assert second.total_conflicts == 3
    failure_reasons = [s.failure_reason for s in second.files]
    assert any(
        r is not None and "revised_closed_bar_conflict" in r for r in failure_reasons
    )


@pytest.mark.asyncio
async def test_import_dry_run_does_not_touch_repos(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    rows = [_row(base_ts=base_ts, index=i) for i in range(5)]
    _write_jsonl(tmp_path, rows)
    report = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
        dry_run=True,
    )
    assert report.exit_code == 0
    assert candles_repo.total_rows == 0
    assert audit_repo.entries == []


@pytest.mark.asyncio
async def test_import_empty_dir_fails_closed(
    tmp_path: Path,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    report = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert report.exit_code == 1
    assert "no capture files" in (report.error or "")


@pytest.mark.asyncio
async def test_import_missing_dir_fails_closed(
    tmp_path: Path,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    report = await run_replay_import_async(
        fixture_dir=tmp_path / "nope",
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert report.exit_code == 1
    assert "fixture_dir_invalid" in (report.error or "")


@pytest.mark.asyncio
async def test_import_non_uniform_triple_fails_closed(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    rows = [
        _row(base_ts=base_ts, index=0, source_id="src-A"),
        _row(base_ts=base_ts, index=1, source_id="src-B"),
    ]
    _write_jsonl(tmp_path, rows)
    report = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert report.exit_code == 1
    assert "non_uniform_triple" in (report.error or "")


@pytest.mark.asyncio
async def test_import_ts_gap_fails_closed(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    rows = [_row(base_ts=base_ts, index=i) for i in (0, 1, 3, 4)]
    # patch sequence_number so monotonicity passes; ts gap should still fail
    fixed = []
    for i, r in enumerate(rows):
        fixed.append(r.model_copy(update={"sequence_number": i}))
    _write_jsonl(tmp_path, fixed)
    report = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert report.exit_code == 1
    assert "cross_row_invariant" in (report.error or "")


@pytest.mark.asyncio
async def test_import_non_monotonic_seq_fails_closed(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    rows = [_row(base_ts=base_ts, index=i) for i in range(3)]
    rows[2] = rows[2].model_copy(update={"sequence_number": 1})
    # bypass writer monotonicity check by writing manually
    path = tmp_path / "capture.jsonl"
    with path.open("w") as f:
        for r in rows:
            payload = {
                "symbol": r.symbol,
                "timeframe": r.timeframe.value,
                "ts_utc": r.ts_utc.isoformat().replace("+00:00", "Z"),
                "open": str(r.open),
                "high": str(r.high),
                "low": str(r.low),
                "close": str(r.close),
                "volume": str(r.volume),
                "is_closed": True,
                "sequence_number": r.sequence_number,
                "source_id": r.source_id,
            }
            f.write(json.dumps(payload) + "\n")

    report = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert report.exit_code == 1
    assert "cross_row_invariant" in (report.error or "")


@pytest.mark.asyncio
async def test_import_two_files_in_sequence_aggregates_summary(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    a_rows = [_row(base_ts=base_ts, index=i) for i in range(3)]
    b_rows = [
        _row(
            base_ts=base_ts + timedelta(minutes=10),
            index=i,
            source_id="src-2",
        )
        for i in range(2)
    ]
    a_dir = tmp_path / "a"
    a_dir.mkdir()
    b_dir = tmp_path / "b"
    b_dir.mkdir()
    write_capture_jsonl(a_rows, a_dir / "a.jsonl")
    write_capture_jsonl(b_rows, b_dir / "b.jsonl")
    report = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert report.exit_code == 0
    assert len(report.files) == 2
    assert report.total_inserted == 5
    assert len(audit_repo.entries) == 2


@pytest.mark.asyncio
async def test_import_audit_entry_has_summary_context(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    rows = [_row(base_ts=base_ts, index=i) for i in range(2)]
    _write_jsonl(tmp_path, rows)
    report = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert report.exit_code == 0
    entry = audit_repo.entries[0]
    assert entry.stage == "data"
    assert entry.subject_kind == "recorded_live_capture_run"
    assert entry.outcome == "pass"
    assert entry.context["inserted"] == 2
    assert entry.context["total_rows"] == 2
    assert entry.context["source_id"] == "test_source_v1"


@pytest.mark.asyncio
async def test_import_run_report_as_dict_serializable(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    rows = [_row(base_ts=base_ts, index=i) for i in range(2)]
    _write_jsonl(tmp_path, rows)
    report = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    payload = json.dumps(report.as_dict(), default=str)
    decoded = json.loads(payload)
    assert decoded["status"] == "ok"
    assert decoded["files_processed"] == 1


@pytest.mark.asyncio
async def test_import_skips_audit_when_dry_run_even_with_repo(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    rows = [_row(base_ts=base_ts, index=i) for i in range(2)]
    _write_jsonl(tmp_path, rows)
    await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
        dry_run=True,
    )
    assert audit_repo.entries == []


@pytest.mark.asyncio
async def test_import_unknown_extension_skipped_in_directory_walk(
    tmp_path: Path,
    base_ts: datetime,
    candles_repo: FakeCandlesRepo,
    audit_repo: FakeAuditRepo,
) -> None:
    rows = [_row(base_ts=base_ts, index=i) for i in range(2)]
    _write_jsonl(tmp_path, rows)
    (tmp_path / "noise.csv").write_text("not a capture file")
    report = await run_replay_import_async(
        fixture_dir=tmp_path,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    assert report.exit_code == 0
    assert len(report.files) == 1
