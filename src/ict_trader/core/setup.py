"""Shared setup primitives used across M1 bounded contexts."""

from __future__ import annotations

from enum import StrEnum


class SetupModel(StrEnum):
    """Supported setup families in the M1 contracts."""

    UNICORN = "UNICORN"
    OTE = "OTE"


__all__ = ["SetupModel"]
