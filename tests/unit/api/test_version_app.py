"""Unit tests for ``build_version_app`` / ``resolve_version_payload``.

Per ``docs/m2/cli_layer_contract.md`` §4.4 — covers env-var override,
file-based fallback, and the no-info ``unknown`` fallback.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from ict_trader.api.version_app import (
    VersionPayload,
    build_version_app,
    resolve_version_payload,
)

_ASGI_TRANSPORT_BASE = "http://testserver"


def test_resolve_version_payload_uses_env_git_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ICT_GIT_COMMIT", "abc1234")
    monkeypatch.delenv("ICT_BUILD_TIME", raising=False)
    payload = resolve_version_payload(sha_file=None, build_time_file=None)
    assert payload.git_commit == "abc1234"
    assert payload.build_time is None


def test_resolve_version_payload_falls_back_to_sha_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("ICT_GIT_COMMIT", raising=False)
    monkeypatch.delenv("ICT_BUILD_TIME", raising=False)
    sha_file = tmp_path / "VERSION_GIT_SHA"
    sha_file.write_text("deadbeef\n", encoding="utf-8")
    payload = resolve_version_payload(sha_file=sha_file, build_time_file=None)
    assert payload.git_commit == "deadbeef"


def test_resolve_version_payload_uses_unknown_when_no_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ICT_GIT_COMMIT", raising=False)
    monkeypatch.delenv("ICT_BUILD_TIME", raising=False)
    payload = resolve_version_payload(sha_file=None, build_time_file=None)
    assert payload.git_commit == "unknown"
    assert payload.build_time is None
    # package_version comes from importlib.metadata; either real install
    # version or ``unknown`` fallback when running outside an editable.
    assert payload.package_version


def test_resolve_version_payload_env_overrides_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ICT_GIT_COMMIT", "fromenv")
    monkeypatch.setenv("ICT_BUILD_TIME", "2026-05-07T12:00:00+00:00")
    sha_file = tmp_path / "VERSION_GIT_SHA"
    sha_file.write_text("fromfile\n", encoding="utf-8")
    payload = resolve_version_payload(sha_file=sha_file, build_time_file=None)
    assert payload.git_commit == "fromenv"
    assert payload.build_time == "2026-05-07T12:00:00+00:00"


def test_resolve_version_payload_build_time_file_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("ICT_BUILD_TIME", raising=False)
    monkeypatch.delenv("ICT_GIT_COMMIT", raising=False)
    bt_file = tmp_path / "VERSION_BUILD_TIME"
    bt_file.write_text("2026-05-07T08:30:00+00:00", encoding="utf-8")
    payload = resolve_version_payload(sha_file=None, build_time_file=bt_file)
    assert payload.build_time == "2026-05-07T08:30:00+00:00"


@pytest.mark.asyncio
async def test_version_endpoint_returns_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ICT_GIT_COMMIT", "endpoint-sha")
    monkeypatch.delenv("ICT_BUILD_TIME", raising=False)
    app = build_version_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=_ASGI_TRANSPORT_BASE
    ) as client:
        resp = await client.get("/version")
    assert resp.status_code == 200
    body = resp.json()
    payload = VersionPayload.model_validate(body)
    assert payload.git_commit == "endpoint-sha"
    assert payload.build_time is None
    assert payload.package_version


def test_resolve_version_payload_handles_missing_sha_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("ICT_GIT_COMMIT", raising=False)
    monkeypatch.delenv("ICT_BUILD_TIME", raising=False)
    payload = resolve_version_payload(
        sha_file=tmp_path / "does_not_exist", build_time_file=None
    )
    assert payload.git_commit == "unknown"
