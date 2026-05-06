"""JSONL writer / reader for recorded-live capture files (debug / fallback format).

Per ``docs/m2/recorded_live_data_contract.md`` §2.6: each line is one JSON
object with Decimal values serialized as strings (avoid IEEE-754 drift) and
``ts_utc`` / ``received_at_utc`` as RFC3339 with the ``Z`` suffix.

JSONL is for git-tracked fixture / schema reference / small-capture debugging;
production capture should use Parquet (§2.5). Empty / single-line / schema-
mismatch behavior is fail-closed:

- empty file → reader yields nothing, writer writes nothing
- single line → handled identically to N lines
- malformed JSON or schema-violating row → :class:`CaptureFormatError`
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .schema import CaptureFormatError, RecordedLiveCaptureRow


def write_capture_jsonl(rows: Iterable[RecordedLiveCaptureRow], path: Path) -> int:
    """Persist capture rows to ``path`` as JSONL. Returns the row count.

    One JSON object per line; trailing newline after every line so an empty
    capture is a zero-byte file (no trailing blank line).
    """

    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(_row_to_json_dict(row), separators=(",", ":")))
            handle.write("\n")
            count += 1
    return count


def read_capture_jsonl(path: Path) -> Iterator[RecordedLiveCaptureRow]:
    """Yield capture rows from ``path``.

    Empty file yields nothing. Blank lines are skipped (but trailing-only
    whitespace is tolerated). Malformed JSON or schema-violating rows raise
    :class:`CaptureFormatError`.
    """

    if not path.exists():
        raise FileNotFoundError(f"Capture jsonl not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                raise CaptureFormatError(
                    f"{path}:{line_no} is not valid JSON: {exc}"
                ) from exc
            if not isinstance(payload, dict):
                raise CaptureFormatError(
                    f"{path}:{line_no} JSONL row must be a JSON object, got {type(payload).__name__}"
                )
            try:
                yield RecordedLiveCaptureRow.model_validate(payload)
            except ValidationError as exc:
                raise CaptureFormatError(
                    f"{path}:{line_no} failed schema validation: {exc}"
                ) from exc


def _row_to_json_dict(row: RecordedLiveCaptureRow) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "symbol": row.symbol,
        "timeframe": row.timeframe.value,
        "ts_utc": _format_rfc3339_utc(row.ts_utc),
        "open": str(row.open),
        "high": str(row.high),
        "low": str(row.low),
        "close": str(row.close),
        "volume": str(row.volume) if row.volume is not None else None,
        "is_closed": row.is_closed,
        "sequence_number": row.sequence_number,
        "source_id": row.source_id,
    }
    if row.received_at_utc is not None:
        payload["received_at_utc"] = _format_rfc3339_utc(row.received_at_utc)
    if row.capture_run_id is not None:
        payload["capture_run_id"] = row.capture_run_id
    if row.vendor_raw_ref is not None:
        payload["vendor_raw_ref"] = row.vendor_raw_ref
    if row.dataset_id is not None:
        payload["dataset_id"] = row.dataset_id
    return payload


def _format_rfc3339_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")
