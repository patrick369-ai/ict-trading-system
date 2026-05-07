"""Lint the production systemd unit file with ``systemd-analyze verify``.

Per ``docs/m2/systemd_and_paper_live_acceptance_contract.md`` §9.1 SD1
acceptance:

- ``systemd-analyze verify systemd/ict-trader.service`` must report 0
  syntactic / semantic warnings on the unit body (i.e. no "Unknown key
  name", no "Failed to parse", no "ignoring").
- ``systemd-analyze security ict-trader.service`` must produce a
  parseable exposure score; we surface the number as evidence (the spec
  records < 4.0 as the v0 expectation but does not gate on a precise
  threshold).

Two classes of message that ``systemd-analyze verify`` will always emit
in a non-deployed environment are explicitly tolerated by the spec:

  * ``Unit postgresql.service not found`` — the unit file declares
    ``Requires=postgresql.service`` per spec §2.2, which only resolves on
    a host where PostgreSQL is installed.
  * ``Command /opt/ict-trader/.venv/bin/ict-trader is not executable: No
    such file or directory`` — the unit ExecStart path is the production
    deploy target; the binary is not present in the test sandbox.

Both are stripped before the warning assertion.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
UNIT_FILE = REPO_ROOT / "systemd" / "ict-trader.service"

_TOLERATED_PATTERNS = (
    re.compile(r"Unit postgresql\.service not found"),
    re.compile(
        r"Command /opt/ict-trader/\.venv/bin/ict-trader is not executable"
    ),
    # systemd-analyze emits the "Failed to create ict-trader.service/start"
    # umbrella line when one of its referenced units is unavailable; that
    # is a downstream side effect of the postgresql.service not-found
    # message, not a unit syntax problem.
    re.compile(r"Failed to create ict-trader\.service/start"),
)

_SYSTEMD_ANALYZE = shutil.which("systemd-analyze")
pytestmark = pytest.mark.skipif(
    _SYSTEMD_ANALYZE is None,
    reason="systemd-analyze not on PATH (install systemd or run on Linux host)",
)


def _strip_tolerated(stderr: str) -> list[str]:
    out: list[str] = []
    for line in stderr.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if any(pat.search(stripped) for pat in _TOLERATED_PATTERNS):
            continue
        out.append(stripped)
    return out


def test_unit_file_present() -> None:
    assert UNIT_FILE.is_file(), f"unit file missing at {UNIT_FILE}"


def test_systemd_analyze_verify_no_unit_warnings() -> None:
    result = subprocess.run(
        [str(_SYSTEMD_ANALYZE), "verify", str(UNIT_FILE)],
        capture_output=True,
        text=True,
        check=False,
    )
    residual = _strip_tolerated(result.stderr) + _strip_tolerated(result.stdout)
    assert not residual, (
        "systemd-analyze verify emitted unexpected warnings:\n"
        + "\n".join(residual)
        + f"\n(returncode={result.returncode})"
    )


def test_unit_required_fields_present() -> None:
    body = UNIT_FILE.read_text(encoding="utf-8")

    # Spec §2.2 locked field set — assert each line appears exactly as the
    # contract expects, so an accidental drift in placement / value gets
    # caught here before the install script ships.
    locked = (
        "Description=ICT Trading System paper-run daemon (M2 v0)",
        "After=network-online.target postgresql.service",
        "Wants=network-online.target",
        "Requires=postgresql.service",
        "StartLimitBurst=5",
        "StartLimitIntervalSec=600",
        "Type=simple",
        "User=ict-trader",
        "Group=ict-trader",
        "WorkingDirectory=/opt/ict-trader",
        "EnvironmentFile=/etc/ict-trader/env",
        "ExecStart=/opt/ict-trader/.venv/bin/ict-trader paper-run "
        "--config-dir /opt/ict-trader/config",
        "ExecStop=/bin/kill -SIGTERM $MAINPID",
        "KillMode=mixed",
        "KillSignal=SIGTERM",
        "TimeoutStopSec=30s",
        "Restart=on-failure",
        "RestartSec=5",
        "SuccessExitStatus=0",
        "StandardOutput=journal",
        "StandardError=journal",
        "SyslogIdentifier=ict-trader",
        "NoNewPrivileges=true",
        "ProtectSystem=full",
        "ProtectHome=true",
        "PrivateTmp=true",
        "ProtectKernelTunables=true",
        "ProtectKernelModules=true",
        "ProtectControlGroups=true",
        "RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX",
        "RestrictNamespaces=true",
        "LockPersonality=true",
        "MemoryDenyWriteExecute=true",
        "RestrictRealtime=true",
        "RestrictSUIDSGID=true",
        "SystemCallFilter=@system-service",
        "SystemCallErrorNumber=EPERM",
        "LimitNOFILE=65536",
        "LimitNPROC=4096",
        "MemoryMax=2G",
        "TasksMax=512",
        "ReadWritePaths=/var/log/ict-trader /var/lib/ict-trader "
        "/opt/ict-trader/data",
        "ReadOnlyPaths=/opt/ict-trader/config /etc/ict-trader",
        "WantedBy=multi-user.target",
    )
    missing = [line for line in locked if line not in body]
    assert not missing, "spec §2.2 locked lines missing from unit:\n" + "\n".join(missing)


def test_unit_systemcallfilter_uses_eperm_not_sigsys() -> None:
    """Spec §2.5: ``SystemCallErrorNumber=EPERM`` so that filtered syscalls
    return -EPERM instead of killing the daemon with SIGSYS, which would
    otherwise turn into a hard daemon crash and trigger Restart=on-failure
    cascade restart."""
    body = UNIT_FILE.read_text(encoding="utf-8")
    assert "SystemCallErrorNumber=EPERM" in body
    assert "SystemCallErrorNumber=SIGSYS" not in body


def test_unit_protectsystem_full_not_strict() -> None:
    """Spec §2.5 explanation: ``ProtectSystem=strict`` would also lock
    ``/etc`` read-only, but the daemon needs ``EnvironmentFile=/etc/ict-trader/env``
    readable (which it would still be at strict, but the spec rationale is
    explicit) and ``ProtectSystem=full`` is the locked value."""
    body = UNIT_FILE.read_text(encoding="utf-8")
    assert "ProtectSystem=full" in body
    assert "ProtectSystem=strict" not in body


def test_systemd_analyze_security_score_parseable() -> None:
    """Capture the exposure score for evidence (spec §9.1).

    ``systemd-analyze security`` only resolves a unit by name from the
    runtime systemd state, so analysing a bare file requires the
    ``--offline=true`` flag. Older systemd builds do not accept that flag
    in this combination — skip there and rely on the CI container for
    the authoritative score.
    """
    result = subprocess.run(
        [str(_SYSTEMD_ANALYZE), "security", "--offline=true", str(UNIT_FILE)],
        capture_output=True,
        text=True,
        check=False,
    )
    if "Unknown command" in result.stderr or "unrecognized" in result.stderr:
        pytest.skip("systemd-analyze does not support --offline on this host")

    # Output tail: "→ Overall exposure level for ict-trader.service: <N.N> <label>"
    match = re.search(
        r"Overall exposure level for ict-trader\.service:\s*(\d+\.\d+)",
        result.stdout,
    )
    assert match is not None, (
        "could not parse exposure score from systemd-analyze security output:\n"
        f"{result.stdout}\n---STDERR---\n{result.stderr}"
    )
    score = float(match.group(1))
    # Spec §9.1: "evidence; predicted < 4.0 high-secure"; we record the
    # value but do not fail the test on it (the threshold is documented
    # as informational, not contractual).
    assert 0.0 <= score <= 10.0
