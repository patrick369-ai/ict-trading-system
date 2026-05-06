"""Recorded-live capture file format (Parquet primary + JSONL fallback).

Per ``docs/m2/recorded_live_data_contract.md`` §2 / §10.1: this package owns
the on-disk capture format that vendor live-feed recordings persist to and that
the import_tool (RL2) reads back. Schema invariants live in :mod:`schema`;
binary writer/reader in :mod:`parquet_io`; debug writer/reader in :mod:`jsonl_io`.

The package is intentionally narrow: no PG, no replay, no source adapter —
those belong to RL2 (import_tool) and RL3 (replay adapter) respectively.
"""

from .jsonl_io import read_capture_jsonl, write_capture_jsonl
from .parquet_io import read_capture_parquet, write_capture_parquet
from .schema import CaptureFormatError, CaptureMonotonicityError, RecordedLiveCaptureRow

__all__ = [
    "CaptureFormatError",
    "CaptureMonotonicityError",
    "RecordedLiveCaptureRow",
    "read_capture_jsonl",
    "read_capture_parquet",
    "write_capture_jsonl",
    "write_capture_parquet",
]
