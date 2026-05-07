"""``ict-trader replay-import`` — RL2 capture file → TimescaleDB importer.

Per ``docs/m2/recorded_live_data_contract.md`` §3 (RL2 import_tool) +
INN-181 issue scope. The subcommand walks ``<fixture-dir>`` recursively,
imports every Parquet / JSONL capture file under it into the
``market_data_candles`` hypertable via :class:`MarketDataCandlesRepo`,
and writes one ``audit_log`` capture-run-summary entry per file.

Same fail-closed contract as spec §3.2:

- File rows must validate against :class:`RecordedLiveCaptureRow`
  (``is_closed=True`` / OHLC sanity / UTC ts / non-negative volume).
- ``ts_utc`` must be strictly increasing across the file.
- ``sequence_number`` must be strictly increasing across the file.
- All rows in a file must share one ``(symbol, timeframe, source_id)``
  triple — operator can override with explicit flags but the file
  itself cannot mix triples.
- Already-present ``(symbol, timeframe, ts_utc, source_id)`` rows must
  match OHLCV exactly — divergent OHLCV (revised closed bars) is
  fail-closed (exit code 2 + ``revised_closed_bar_conflict`` audit).
- ``--dry-run`` must not write to ``market_data_candles`` *or*
  ``audit_log``.

Subcommand exit codes:

- ``0``  — every file imported / dry-run validated cleanly.
- ``1``  — schema / fail-closed / DB / config error.
- ``2``  — revised-closed-bar conflict detected (some files imported
  cleanly, but at least one file had divergent OHLCV vs existing PG
  rows; failure_reason recorded in audit).
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import typer

from ict_trader.data_pipeline.capture import (
    CaptureFormatError,
    RecordedLiveCaptureRow,
    read_capture_jsonl,
    read_capture_parquet,
)
from ict_trader.data_pipeline.models import Candle

logger = logging.getLogger("ict_trader.cli.import_tool")


CAPTURE_FILE_EXTENSIONS: tuple[str, ...] = (".parquet", ".jsonl")


@dataclass(frozen=True)
class ImportRunSummary:
    """One file's import outcome — emitted to stdout + ``audit_log`` context.

    ``inserted`` counts rows actually appended to ``market_data_candles``;
    ``skipped_idempotent`` counts rows already present with identical
    OHLCV; ``rejected`` counts rows skipped under
    ``--allow-skip-rejected``; ``revised_conflicts`` counts rows where
    OHLCV diverged vs the existing PG row (always fail-closed).
    """

    file_path: str
    source_id: str
    symbol: str
    timeframe: str
    capture_run_id: str
    total_rows: int
    inserted: int
    skipped_idempotent: int
    rejected: int
    revised_conflicts: int
    first_ts: str | None
    last_ts: str | None
    outcome: str
    failure_reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "file_path": self.file_path,
            "source_id": self.source_id,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "capture_run_id": self.capture_run_id,
            "total_rows": self.total_rows,
            "inserted": self.inserted,
            "skipped_idempotent": self.skipped_idempotent,
            "rejected": self.rejected,
            "revised_conflicts": self.revised_conflicts,
            "first_ts": self.first_ts,
            "last_ts": self.last_ts,
            "outcome": self.outcome,
            "failure_reason": self.failure_reason,
        }


@dataclass
class ImportRunReport:
    """Aggregated report across an entire ``replay-import`` invocation.

    The report flows back to the Typer callback which emits it as JSON
    on stdout (success) / stderr (any failure) and exits with the
    appropriate status code.
    """

    files: list[ImportRunSummary] = field(default_factory=list)
    exit_code: int = 0
    error: str | None = None

    @property
    def total_inserted(self) -> int:
        return sum(s.inserted for s in self.files)

    @property
    def total_skipped(self) -> int:
        return sum(s.skipped_idempotent for s in self.files)

    @property
    def total_rejected(self) -> int:
        return sum(s.rejected for s in self.files)

    @property
    def total_conflicts(self) -> int:
        return sum(s.revised_conflicts for s in self.files)

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": "ok" if self.exit_code == 0 else "error",
            "exit_code": self.exit_code,
            "files_processed": len(self.files),
            "total_inserted": self.total_inserted,
            "total_skipped_idempotent": self.total_skipped,
            "total_rejected": self.total_rejected,
            "total_revised_conflicts": self.total_conflicts,
            "files": [s.as_dict() for s in self.files],
            "error": self.error,
        }


# ---------------------------------------------------------------------------
# File discovery + parsing
# ---------------------------------------------------------------------------


def discover_capture_files(fixture_dir: Path) -> list[Path]:
    """Return capture files under ``fixture_dir`` sorted by relative path.

    Recursive; both ``.parquet`` and ``.jsonl`` are picked up. Sorting
    ensures the import order is deterministic across hosts so audit /
    integration tests can compare directly.
    """

    if not fixture_dir.exists():
        raise FileNotFoundError(f"fixture-dir does not exist: {fixture_dir}")
    if not fixture_dir.is_dir():
        raise NotADirectoryError(f"fixture-dir is not a directory: {fixture_dir}")

    matches: list[Path] = []
    for ext in CAPTURE_FILE_EXTENSIONS:
        matches.extend(fixture_dir.rglob(f"*{ext}"))
    matches.sort()
    return matches


def read_capture_file(path: Path) -> Iterator[RecordedLiveCaptureRow]:
    """Read one capture file regardless of suffix, yielding validated rows."""

    suffix = path.suffix.lower()
    if suffix == ".parquet":
        yield from read_capture_parquet(path)
    elif suffix == ".jsonl":
        yield from read_capture_jsonl(path)
    else:
        raise CaptureFormatError(
            f"unsupported capture file extension {suffix!r}; expected one of "
            f"{CAPTURE_FILE_EXTENSIONS}"
        )


# ---------------------------------------------------------------------------
# Per-file validation + import
# ---------------------------------------------------------------------------


@dataclass
class _FileBuckets:
    """Materialized rows for one file, grouped by ``(symbol, timeframe, source_id)``.

    A correctly-formed capture file has exactly one bucket. Multi-bucket
    files (the importer encounters > 1 triple) are fail-closed because
    spec §2.1 ties one file to one (source_id, symbol, timeframe) — the
    file path itself encodes the triple in §2.1.
    """

    rows: list[RecordedLiveCaptureRow] = field(default_factory=list)
    triples: set[tuple[str, str, str]] = field(default_factory=set)

    def add(self, row: RecordedLiveCaptureRow) -> None:
        self.rows.append(row)
        self.triples.add((row.symbol, row.timeframe.value, row.source_id))

    @property
    def is_uniform(self) -> bool:
        return len(self.triples) == 1

    @property
    def triple(self) -> tuple[str, str, str]:
        if not self.is_uniform:
            raise ValueError(
                "file does not have a uniform (symbol, timeframe, source_id) triple"
            )
        return next(iter(self.triples))


def _check_cross_row_invariants(rows: list[RecordedLiveCaptureRow]) -> None:
    """Strict ``ts_utc`` + ``sequence_number`` monotonicity per spec §3.2.3."""

    previous_ts: datetime | None = None
    previous_seq: int | None = None
    for index, row in enumerate(rows):
        if previous_ts is not None and row.ts_utc <= previous_ts:
            raise CaptureFormatError(
                f"row {index} ts_utc {row.ts_utc.isoformat()} is not strictly "
                f"increasing after {previous_ts.isoformat()}"
            )
        if previous_seq is not None and row.sequence_number <= previous_seq:
            raise CaptureFormatError(
                f"row {index} sequence_number {row.sequence_number} is not "
                f"strictly increasing after {previous_seq}"
            )
        previous_ts = row.ts_utc
        previous_seq = row.sequence_number


def _check_continuity(rows: list[RecordedLiveCaptureRow]) -> None:
    """No-gap continuity check — adjacent rows must be exactly one timeframe apart."""

    if len(rows) < 2:
        return
    timeframe_seconds = rows[0].timeframe.seconds()
    for index in range(1, len(rows)):
        gap = (rows[index].ts_utc - rows[index - 1].ts_utc).total_seconds()
        if int(gap) != timeframe_seconds:
            raise CaptureFormatError(
                f"row {index} ts gap {gap}s != timeframe {timeframe_seconds}s "
                f"between {rows[index - 1].ts_utc.isoformat()} and "
                f"{rows[index].ts_utc.isoformat()}; session-calendar override "
                "is not supported in v0"
            )


def _row_to_candle(row: RecordedLiveCaptureRow) -> Candle:
    return Candle(
        symbol=row.symbol,
        timeframe=row.timeframe,
        ts_utc=row.ts_utc,
        open=row.open,
        high=row.high,
        low=row.low,
        close=row.close,
        volume=row.volume if row.volume is not None else Decimal(0),
        is_closed=True,
        source=f"recorded_live:{row.source_id}",
    )


def _ohlcv_equal(left: Candle, right: Candle) -> bool:
    return (
        left.open == right.open
        and left.high == right.high
        and left.low == right.low
        and left.close == right.close
        and left.volume == right.volume
    )


# ---------------------------------------------------------------------------
# Async import driver — repo + audit Protocols keep the unit tests fast
# ---------------------------------------------------------------------------


async def import_capture_file(
    *,
    path: Path,
    rows: list[RecordedLiveCaptureRow],
    candles_repo: Any,
    audit_repo: Any | None,
    dry_run: bool,
    capture_run_id: UUID,
    clock: Any | None = None,
) -> ImportRunSummary:
    """Import a fully-validated single-bucket file into the repo.

    Caller has already run schema / monotonicity / continuity checks.
    This function performs the conflict pre-check + bulk insert + audit
    write.
    """

    bucket_triple = (rows[0].symbol, rows[0].timeframe.value, rows[0].source_id)
    candles = [_row_to_candle(r) for r in rows]
    first_ts = rows[0].ts_utc.isoformat()
    last_ts = rows[-1].ts_utc.isoformat()

    skipped_idempotent = 0
    revised_conflicts = 0
    revised_examples: list[str] = []

    for candle in candles:
        existing = await candles_repo.fetch_range(
            symbol=candle.symbol,
            timeframe=candle.timeframe,
            start=candle.ts_utc,
            end=candle.ts_utc,
            source_id=rows[0].source_id,
        )
        if not existing:
            existing = await candles_repo.fetch_range(
                symbol=candle.symbol,
                timeframe=candle.timeframe,
                start=candle.ts_utc,
                end=_plus_one_microsecond(candle.ts_utc),
                source_id=rows[0].source_id,
            )
            existing = [c for c in existing if c.ts_utc == candle.ts_utc]
        if not existing:
            continue
        if _ohlcv_equal(existing[0], candle):
            skipped_idempotent += 1
        else:
            revised_conflicts += 1
            revised_examples.append(candle.ts_utc.isoformat())

    outcome: str
    failure_reason: str | None = None
    inserted = 0

    if revised_conflicts:
        outcome = "fail"
        failure_reason = (
            f"revised_closed_bar_conflict at {revised_examples[:5]} "
            f"({revised_conflicts} total)"
        )
    elif dry_run:
        outcome = "pass"
    else:
        try:
            inserted = await candles_repo.insert_many(
                candles,
                source_id=rows[0].source_id,
                dataset_id=rows[0].dataset_id,
            )
        except Exception as exc:
            outcome = "fail"
            failure_reason = f"insert_many_failed: {exc}"
        else:
            outcome = "pass"

    summary = ImportRunSummary(
        file_path=str(path),
        source_id=bucket_triple[2],
        symbol=bucket_triple[0],
        timeframe=bucket_triple[1],
        capture_run_id=str(capture_run_id),
        total_rows=len(rows),
        inserted=inserted,
        skipped_idempotent=skipped_idempotent,
        rejected=0,
        revised_conflicts=revised_conflicts,
        first_ts=first_ts,
        last_ts=last_ts,
        outcome=outcome,
        failure_reason=failure_reason,
    )

    if audit_repo is not None and not dry_run:
        await _write_audit(
            audit_repo=audit_repo,
            summary=summary,
            capture_run_id=capture_run_id,
            clock=clock,
        )

    return summary


def _plus_one_microsecond(ts: datetime) -> datetime:
    from datetime import timedelta as _td

    return ts + _td(microseconds=1)


async def _write_audit(
    *,
    audit_repo: Any,
    summary: ImportRunSummary,
    capture_run_id: UUID,
    clock: Any | None,
) -> None:
    from ict_trader.storage.types import AuditLogEntry

    now = clock() if clock is not None else datetime.now(UTC)
    context = {
        "file_path": summary.file_path,
        "total_rows": summary.total_rows,
        "inserted": summary.inserted,
        "skipped_idempotent": summary.skipped_idempotent,
        "rejected": summary.rejected,
        "revised_conflicts": summary.revised_conflicts,
        "first_ts": summary.first_ts,
        "last_ts": summary.last_ts,
        "source_id": summary.source_id,
        "symbol": summary.symbol,
        "timeframe": summary.timeframe,
    }
    entry = AuditLogEntry(
        stage="data",
        subject_kind="recorded_live_capture_run",
        outcome=summary.outcome,
        failure_reason=summary.failure_reason,
        context=context,
        correlation_id=capture_run_id,
        recorded_at=now,
    )
    await audit_repo.append(entry)


# ---------------------------------------------------------------------------
# Top-level driver
# ---------------------------------------------------------------------------


async def run_replay_import_async(
    *,
    fixture_dir: Path,
    candles_repo: Any,
    audit_repo: Any | None,
    dry_run: bool = False,
    capture_run_id: UUID | None = None,
    clock: Any | None = None,
) -> ImportRunReport:
    """Drive the full ``replay-import`` flow over ``fixture_dir`` and return a report.

    The function is decoupled from Typer so unit tests can call it
    directly with in-memory SQLite-backed repos.
    """

    report = ImportRunReport()
    try:
        files = discover_capture_files(fixture_dir)
    except (FileNotFoundError, NotADirectoryError) as exc:
        report.exit_code = 1
        report.error = f"fixture_dir_invalid: {exc}"
        return report

    if not files:
        report.exit_code = 1
        report.error = (
            f"no capture files found under {fixture_dir} "
            f"(expected suffix in {list(CAPTURE_FILE_EXTENSIONS)})"
        )
        return report

    overall_run_id = capture_run_id or uuid4()

    for path in files:
        try:
            rows = list(read_capture_file(path))
        except CaptureFormatError as exc:
            report.exit_code = 1
            report.error = f"schema_error in {path}: {exc}"
            report.files.append(
                _failed_summary(path, str(overall_run_id), str(exc))
            )
            return report

        if not rows:
            report.exit_code = 1
            report.error = f"empty_capture_file: {path}"
            report.files.append(
                _failed_summary(path, str(overall_run_id), "empty file")
            )
            return report

        buckets = _FileBuckets()
        for row in rows:
            buckets.add(row)
        if not buckets.is_uniform:
            report.exit_code = 1
            report.error = (
                f"non_uniform_triple in {path}: rows mixed "
                f"{sorted(buckets.triples)}"
            )
            report.files.append(
                _failed_summary(path, str(overall_run_id), "non-uniform triple")
            )
            return report

        try:
            _check_cross_row_invariants(rows)
            _check_continuity(rows)
        except CaptureFormatError as exc:
            report.exit_code = 1
            report.error = f"cross_row_invariant in {path}: {exc}"
            report.files.append(
                _failed_summary(path, str(overall_run_id), str(exc))
            )
            return report

        per_file_run_id = uuid4()
        try:
            summary = await import_capture_file(
                path=path,
                rows=rows,
                candles_repo=candles_repo,
                audit_repo=audit_repo,
                dry_run=dry_run,
                capture_run_id=per_file_run_id,
                clock=clock,
            )
        except Exception as exc:
            report.exit_code = 1
            report.error = f"import_failed in {path}: {exc}"
            report.files.append(
                _failed_summary(path, str(per_file_run_id), str(exc))
            )
            return report

        report.files.append(summary)
        if summary.revised_conflicts > 0:
            report.exit_code = max(report.exit_code, 2)

    return report


def _failed_summary(
    path: Path, run_id: str, failure_reason: str
) -> ImportRunSummary:
    return ImportRunSummary(
        file_path=str(path),
        source_id="",
        symbol="",
        timeframe="",
        capture_run_id=run_id,
        total_rows=0,
        inserted=0,
        skipped_idempotent=0,
        rejected=0,
        revised_conflicts=0,
        first_ts=None,
        last_ts=None,
        outcome="fail",
        failure_reason=failure_reason,
    )


# ---------------------------------------------------------------------------
# Typer surface
# ---------------------------------------------------------------------------


def _resolve_runner() -> Any:
    """Late-import indirection so unit tests can monkey-patch the driver."""

    return run_replay_import_async


def _build_repos(config_dir: Path) -> tuple[Any, Any, Any]:
    """Construct ``(candles_repo, audit_repo, async_disposer)`` from ``system.yaml``.

    The disposer is an async callable that closes the engine after the
    import run completes.
    """

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from ict_trader.storage import StorageConfig
    from ict_trader.storage.repositories import AuditLogRepo, MarketDataCandlesRepo

    storage_cfg = StorageConfig.from_yaml(config_dir / "system.yaml")
    engine = create_async_engine(storage_cfg.resolved_database_url(), future=True)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False)

    session_holder: dict[str, Any] = {}

    async def _open_session() -> tuple[Any, Any]:
        session = factory()
        await session.begin()
        session_holder["session"] = session
        candles = MarketDataCandlesRepo(session)
        audit = AuditLogRepo(session)
        return candles, audit

    async def _dispose() -> None:
        session = session_holder.get("session")
        if session is not None:
            try:
                await session.commit()
            finally:
                await session.close()
        await engine.dispose()

    return _open_session, _dispose, storage_cfg


async def _run_with_real_storage(
    *, fixture_dir: Path, dry_run: bool, config_dir: Path
) -> ImportRunReport:
    open_session, dispose, _cfg = _build_repos(config_dir)
    try:
        candles_repo, audit_repo = await open_session()
        report = await run_replay_import_async(
            fixture_dir=fixture_dir,
            candles_repo=candles_repo,
            audit_repo=None if dry_run else audit_repo,
            dry_run=dry_run,
        )
    finally:
        await dispose()
    return report


def run(
    fixture_dir: Path = typer.Argument(
        ...,
        help="Directory containing recorded-live capture files (.parquet / .jsonl).",
        exists=False,
        file_okay=False,
        dir_okay=True,
        resolve_path=True,
    ),
    config_dir: Path = typer.Option(
        Path("config"),
        "--config-dir",
        help="Config directory containing system.yaml.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help=(
            "Validate + conflict-check only; do not write to "
            "market_data_candles or audit_log."
        ),
    ),
) -> None:
    """Import recorded-live capture files into ``market_data_candles`` (RL2)."""

    runner = _resolve_runner()
    if runner is run_replay_import_async:
        report = asyncio.run(
            _run_with_real_storage(
                fixture_dir=fixture_dir,
                dry_run=dry_run,
                config_dir=config_dir,
            )
        )
    else:  # pragma: no cover — exercised in unit tests via monkeypatch
        report = asyncio.run(
            runner(
                fixture_dir=fixture_dir,
                candles_repo=None,
                audit_repo=None,
                dry_run=dry_run,
            )
        )

    out = sys.stdout if report.exit_code == 0 else sys.stderr
    json.dump(report.as_dict(), out, sort_keys=True, default=str)
    out.write("\n")
    raise typer.Exit(code=report.exit_code)


def iter_audit_contexts(report: ImportRunReport) -> Iterable[dict[str, Any]]:
    """Helper for tests / observability — yield per-file audit contexts."""

    for summary in report.files:
        yield summary.as_dict()


__all__ = [
    "CAPTURE_FILE_EXTENSIONS",
    "ImportRunReport",
    "ImportRunSummary",
    "discover_capture_files",
    "import_capture_file",
    "iter_audit_contexts",
    "read_capture_file",
    "run",
    "run_replay_import_async",
]
