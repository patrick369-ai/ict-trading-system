"""``/version`` endpoint shell.

Per ``docs/m2/cli_layer_contract.md`` §4.4. Returns the running daemon
identity for ops dashboards / smoke checks: ``package_version`` from
``importlib.metadata``, ``git_commit`` from the ``ICT_GIT_COMMIT`` env
var or build-time ``VERSION_GIT_SHA`` file, ``build_time`` from
``ICT_BUILD_TIME`` env var or build-time ``VERSION_BUILD_TIME`` file.

The endpoint never shells out to ``git`` at runtime — production
deployments must inject the commit sha + build timestamp via env or a
build-time file so the daemon does not depend on a git binary on the
target host (spec §4.4 invariant).
"""

from __future__ import annotations

import os
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _metadata_version
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict

_PACKAGE_NAME = "ict-trader"
_DEFAULT_VERSION_FALLBACK = "unknown"
_DEFAULT_GIT_COMMIT_FALLBACK = "unknown"


class VersionPayload(BaseModel):
    """``/version`` response shape. Schema locked per spec §4.4."""

    model_config = ConfigDict(frozen=True)

    package_version: str
    git_commit: str
    build_time: str | None


def _resolve_package_version() -> str:
    try:
        return _metadata_version(_PACKAGE_NAME)
    except PackageNotFoundError:
        return _DEFAULT_VERSION_FALLBACK


def _read_optional_file(path: Path | None) -> str | None:
    if path is None:
        return None
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text or None


def _resolve_git_commit(*, sha_file: Path | None) -> str:
    env_value = os.environ.get("ICT_GIT_COMMIT")
    if env_value:
        return env_value
    file_value = _read_optional_file(sha_file)
    if file_value:
        return file_value
    return _DEFAULT_GIT_COMMIT_FALLBACK


def _resolve_build_time(*, build_time_file: Path | None) -> str | None:
    env_value = os.environ.get("ICT_BUILD_TIME")
    if env_value:
        return env_value
    return _read_optional_file(build_time_file)


def resolve_version_payload(
    *,
    sha_file: Path | None = None,
    build_time_file: Path | None = None,
) -> VersionPayload:
    """Resolve the ``/version`` payload from env + optional fallback files.

    The endpoint runs this on every request — the resolution is cheap
    (env lookup + at most two small file reads) and keeps the response
    fresh when ops mutates the build-time files between probes.
    """

    return VersionPayload(
        package_version=_resolve_package_version(),
        git_commit=_resolve_git_commit(sha_file=sha_file),
        build_time=_resolve_build_time(build_time_file=build_time_file),
    )


def build_version_app(
    *,
    sha_file: Path | None = None,
    build_time_file: Path | None = None,
) -> FastAPI:
    """Return a FastAPI app exposing ``GET /version``.

    The factory takes optional fallback paths the daemon writes during
    install (``VERSION_GIT_SHA`` / ``VERSION_BUILD_TIME`` next to the
    venv) so production deployments without env-managed values still
    return a stable response.
    """

    app = FastAPI(
        title="ICT Trader Version",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.get("/version", response_model=VersionPayload)
    def _get_version() -> VersionPayload:
        return resolve_version_payload(
            sha_file=sha_file, build_time_file=build_time_file
        )

    return app


__all__ = [
    "VersionPayload",
    "build_version_app",
    "resolve_version_payload",
]
