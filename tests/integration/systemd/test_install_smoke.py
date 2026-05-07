"""End-to-end smoke test for ``scripts/install_systemd.sh``.

Per ``docs/m2/systemd_and_paper_live_acceptance_contract.md`` §9.1 SD1
acceptance the install script must:

  1. Run to completion as root (``EUID==0``) on a systemd host.
  2. Create the ``ict-trader`` system user/group (idempotent).
  3. Lay down ``/etc/ict-trader/`` (mode 0750), the env file (mode
     0640, ``root:ict-trader``), and the runtime dirs
     ``/opt/ict-trader/data``, ``/var/log/ict-trader``,
     ``/var/lib/ict-trader``.
  4. Install ``ict-trader.service`` under ``/etc/systemd/system/`` and
     leave systemd in ``daemon-reload``-ed + ``enabled`` state, **without
     auto-starting** the daemon (start is the operator's call).

The test then drives the spec's "smoke test:install → start → status →
stop" cycle by dropping a stub ``ict-trader`` binary at the spec-locked
ExecStart path so ``systemctl start`` can transition the unit through
``activating → active → inactive`` without a full deployment.

Mutates real system state under ``/etc/systemd/system/``,
``/etc/ict-trader``, ``/opt/ict-trader``, ``/var/log/ict-trader``,
``/var/lib/ict-trader`` and the ``ict-trader`` user/group. Gated behind
``SYSTEMD_INTEGRATION_AVAILABLE=1`` + ``EUID==0`` so a developer machine
without an explicit opt-in never gets touched. The fixture cleans up
on teardown regardless of test outcome.

Designed to run inside a clean Debian/Ubuntu/RHEL container (spec §9.1)
or a dedicated CI VM where ``ict-trader`` is guaranteed to not pre-exist.
"""

from __future__ import annotations

import os
import pwd
import shutil
import stat
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install_systemd.sh"
UNIT_FILE_SRC = REPO_ROOT / "systemd" / "ict-trader.service"

UNIT_DST = Path("/etc/systemd/system/ict-trader.service")
ENV_DIR = Path("/etc/ict-trader")
ENV_FILE = ENV_DIR / "env"
INSTALL_DIR = Path("/opt/ict-trader")
DATA_DIR = INSTALL_DIR / "data"
VENV_BIN = INSTALL_DIR / ".venv" / "bin"
STUB_BIN = VENV_BIN / "ict-trader"
LOG_DIR = Path("/var/log/ict-trader")
STATE_DIR = Path("/var/lib/ict-trader")
SERVICE_USER = "ict-trader"
SERVICE_GROUP = "ict-trader"

_SKIP_REASON = (
    "set SYSTEMD_INTEGRATION_AVAILABLE=1 and run as root (EUID=0) on a "
    "systemd-managed host to enable end-to-end install smoke tests"
)
pytestmark = pytest.mark.skipif(
    os.environ.get("SYSTEMD_INTEGRATION_AVAILABLE", "") != "1"
    or os.geteuid() != 0
    or shutil.which("systemctl") is None,
    reason=_SKIP_REASON,
)


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def _user_exists(name: str) -> bool:
    try:
        pwd.getpwnam(name)
    except KeyError:
        return False
    return True


def _stop_disable_remove() -> None:
    if UNIT_DST.exists():
        _run(["systemctl", "stop", "ict-trader.service"])
        _run(["systemctl", "disable", "ict-trader.service"])
        UNIT_DST.unlink(missing_ok=True)
    _run(["systemctl", "daemon-reload"])
    _run(["systemctl", "reset-failed", "ict-trader.service"])


def _full_cleanup() -> None:
    _stop_disable_remove()

    for path in (ENV_FILE, ENV_DIR):
        if path.exists():
            if path.is_file() or path.is_symlink():
                path.unlink(missing_ok=True)
            else:
                shutil.rmtree(path, ignore_errors=True)

    for path in (LOG_DIR, STATE_DIR, INSTALL_DIR):
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)

    if _user_exists(SERVICE_USER):
        _run(["userdel", SERVICE_USER])
    _run(["groupdel", SERVICE_GROUP])


@pytest.fixture(scope="module")
def installed_unit() -> Iterator[None]:
    # Defensive teardown: if a previous run aborted mid-flight we want a
    # clean slate before exercising the script.
    _full_cleanup()

    result = _run(["bash", str(INSTALL_SCRIPT)])
    if result.returncode != 0:
        _full_cleanup()
        pytest.fail(
            "install_systemd.sh exited "
            f"{result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )

    try:
        yield
    finally:
        _full_cleanup()


@pytest.fixture()
def stub_binary(installed_unit: None) -> Iterator[Path]:
    VENV_BIN.mkdir(parents=True, exist_ok=True)
    STUB_BIN.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        '_done=0\n'
        "_handle_term() { _done=1; }\n"
        "trap _handle_term TERM INT\n"
        # Emit a single JSON log line so journalctl --grep can find it
        # — mirrors the spec §4.1 daemon shape.
        'printf \'{"event":"daemon_started","level":"info","logger":"ict_trader.tests.smoke"}\\n\'\n'
        "while [ $_done -eq 0 ]; do\n"
        "    sleep 0.2\n"
        "done\n"
        'printf \'{"event":"daemon_exit","level":"info","logger":"ict_trader.tests.smoke"}\\n\'\n'
        "exit 0\n",
        encoding="utf-8",
    )
    os.chmod(STUB_BIN, 0o755)
    os.chown(STUB_BIN, pwd.getpwnam(SERVICE_USER).pw_uid, -1)

    # Spec §3.2 step 4 already daemon-reload'd, but the stub binary going
    # in after that does not need a reload — only ExecStart's path content
    # changed, not unit metadata.

    try:
        yield STUB_BIN
    finally:
        if STUB_BIN.exists():
            STUB_BIN.unlink()


# --- Phase 1: install state assertions (spec §3.2 / §3.3) ---


def test_service_user_and_group_created(installed_unit: None) -> None:
    assert _user_exists(SERVICE_USER), "ict-trader service user not created"
    pw = pwd.getpwnam(SERVICE_USER)
    assert pw.pw_shell == "/usr/sbin/nologin", (
        f"service user shell should be nologin, got {pw.pw_shell}"
    )
    # System users get UID < 1000 on Debian/Ubuntu (per spec §1.3.8)
    assert pw.pw_uid < 1000, f"service user UID should be system-range, got {pw.pw_uid}"


def test_env_dir_and_file_layout(installed_unit: None) -> None:
    assert ENV_DIR.is_dir()
    env_dir_mode = stat.S_IMODE(ENV_DIR.stat().st_mode)
    assert env_dir_mode == 0o750, f"/etc/ict-trader mode {oct(env_dir_mode)} != 0o750"

    assert ENV_FILE.is_file(), "EnvironmentFile not created from .env.example"
    env_file_mode = stat.S_IMODE(ENV_FILE.stat().st_mode)
    assert env_file_mode == 0o640, f"env file mode {oct(env_file_mode)} != 0o640"

    env_file_stat = ENV_FILE.stat()
    assert env_file_stat.st_uid == 0, "env file owner should be root"
    grp_uid = pwd.getpwnam(SERVICE_USER).pw_gid
    assert env_file_stat.st_gid == grp_uid, "env file group should be ict-trader"


def test_runtime_dirs_owned_by_service_user(installed_unit: None) -> None:
    sv = pwd.getpwnam(SERVICE_USER)
    for path in (DATA_DIR, LOG_DIR, STATE_DIR):
        assert path.is_dir(), f"{path} missing"
        st = path.stat()
        assert st.st_uid == sv.pw_uid, f"{path} not owned by ict-trader (uid={st.st_uid})"


def test_unit_file_installed_and_matches_source(installed_unit: None) -> None:
    assert UNIT_DST.is_file()
    assert UNIT_DST.read_text(encoding="utf-8") == UNIT_FILE_SRC.read_text(
        encoding="utf-8"
    ), "installed unit content differs from systemd/ict-trader.service"


def test_unit_enabled_and_inactive_after_install(installed_unit: None) -> None:
    enabled = _run(["systemctl", "is-enabled", "ict-trader.service"])
    assert enabled.stdout.strip() == "enabled", (
        f"is-enabled returned {enabled.stdout!r} (rc={enabled.returncode})"
    )

    # is-active prints inactive / dead / etc; unit should NOT be active
    # right after install (spec §3.3: "do NOT auto-start").
    active = _run(["systemctl", "is-active", "ict-trader.service"])
    assert active.stdout.strip() in {"inactive", "deactivating", "failed"}, (
        f"unit unexpectedly active after install: {active.stdout!r}"
    )


def test_install_script_is_idempotent(installed_unit: None) -> None:
    """Running it a second time must not fail (spec §3.3).

    Re-runs in-place; we only assert exit 0 + stdout mentions the
    skip path on the user/group/env-file checks.
    """
    second = _run(["bash", str(INSTALL_SCRIPT)])
    assert second.returncode == 0, (
        f"second install_systemd.sh run exited "
        f"{second.returncode}\nstdout:\n{second.stdout}\nstderr:\n{second.stderr}"
    )
    assert "skip" in second.stdout, (
        f"idempotent run did not report skipped resources: {second.stdout!r}"
    )


# --- Phase 2: start → status → stop → logs (spec §9.1 manual smoke) ---


def test_start_status_stop_cycle(stub_binary: Path) -> None:
    start = _run(["systemctl", "start", "ict-trader.service"])
    assert start.returncode == 0, (
        f"systemctl start failed (rc={start.returncode}): {start.stderr}"
    )

    # Wait for active state (the stub starts immediately but systemd may
    # report transition with up to ~1s lag).
    deadline = time.monotonic() + 5.0
    last_state = ""
    while time.monotonic() < deadline:
        is_active = _run(["systemctl", "is-active", "ict-trader.service"])
        last_state = is_active.stdout.strip()
        if last_state == "active":
            break
        time.sleep(0.1)
    assert last_state == "active", f"unit never reached active state, last={last_state!r}"

    status = _run(["systemctl", "status", "ict-trader.service", "--no-pager"])
    assert "ict-trader.service" in status.stdout
    assert "Active: active" in status.stdout, (
        f"systemctl status did not report active:\n{status.stdout}"
    )

    # Spec §6.1.2 / §4.1: daemon emits a JSON log line on start that
    # journalctl can grep — assert journald captured it. Use the boot
    # selector + identifier so any pre-existing test runs do not
    # contaminate the result.
    journal = _run(
        [
            "journalctl",
            "-u",
            "ict-trader.service",
            "--since",
            "-30s",
            "--no-pager",
            "-o",
            "cat",
        ]
    )
    assert "daemon_started" in journal.stdout, (
        f"journald did not capture stub daemon log line:\n{journal.stdout}"
    )

    t_stop = time.monotonic()
    stop = _run(["systemctl", "stop", "ict-trader.service"])
    elapsed = time.monotonic() - t_stop
    assert stop.returncode == 0, f"systemctl stop failed: {stop.stderr}"
    # Spec §1.3.3 / §6.1.4 F: SIGTERM graceful shutdown < 5s. Allow a
    # generous 10s ceiling here since systemctl wraps additional state
    # transitions; the spec's hard 5s is asserted in scenario 1.
    assert elapsed < 10.0, f"systemctl stop took {elapsed:.2f}s (> 10s budget)"

    final = _run(["systemctl", "is-active", "ict-trader.service"])
    assert final.stdout.strip() in {"inactive", "failed"}, (
        f"unit not inactive after stop: {final.stdout!r}"
    )
