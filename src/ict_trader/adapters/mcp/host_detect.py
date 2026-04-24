"""CDP host IP auto-detection for WSL → Windows.

Patrick's constraint #10 + Phase 1 DoD require that WSL reboots don't break the
adapter. Windows Chrome with ``--remote-debugging-port=9222`` is reachable only
via the Windows-side NIC address, which can shift between sessions.

Two strategies, tried in order as configured in ``config/tradingview.yaml``:

    ip_route_default
        Parse ``ip route show`` default route gateway. This is the recommended
        path on modern WSL2 where the Windows host is the default gateway.

    resolv_conf_nameserver
        Read the first nameserver from ``/etc/resolv.conf``. Fallback for older
        WSL configurations or setups that override the default route.

Neither strategy hard-codes an IP; both read live system state per call.
"""

from __future__ import annotations

import ipaddress
import re
import subprocess
from collections.abc import Callable
from pathlib import Path


class HostDetectionError(RuntimeError):
    """All configured strategies failed to produce a valid IPv4 host."""


def _ip_route_default() -> str | None:
    try:
        out = subprocess.run(
            ["ip", "route", "show", "default"],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    match = re.search(r"default\s+via\s+(\d+\.\d+\.\d+\.\d+)", out.stdout)
    if not match:
        return None
    return match.group(1)


def _resolv_conf_nameserver() -> str | None:
    path = Path("/etc/resolv.conf")
    if not path.exists():
        return None
    for line in path.read_text().splitlines():
        line = line.strip()
        if line.startswith("#") or not line:
            continue
        match = re.match(r"nameserver\s+(\d+\.\d+\.\d+\.\d+)", line)
        if match:
            return match.group(1)
    return None


_STRATEGIES: dict[str, Callable[[], str | None]] = {
    "ip_route_default": _ip_route_default,
    "resolv_conf_nameserver": _resolv_conf_nameserver,
}


def detect_cdp_host(strategies: list[str]) -> str:
    """Run strategies in order, return the first valid IPv4 address.

    Raises ``HostDetectionError`` with an aggregated trace if every strategy
    returns None or an invalid address.
    """
    attempts: list[str] = []
    for name in strategies:
        fn = _STRATEGIES.get(name)
        if fn is None:
            attempts.append(f"{name}: unknown strategy")
            continue
        candidate = fn()
        if candidate is None:
            attempts.append(f"{name}: no match")
            continue
        try:
            ipaddress.IPv4Address(candidate)
        except ValueError:
            attempts.append(f"{name}: invalid IPv4 '{candidate}'")
            continue
        return candidate
    raise HostDetectionError("CDP host detection failed; tried: " + " | ".join(attempts))
