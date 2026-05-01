"""Import and bounded-context boundary tests for the M1 trading flow."""

from __future__ import annotations

import ast
import inspect
import os
import subprocess
import sys
from pathlib import Path

from ict_trader.setup_engine.ote import decide_ote_setup
from ict_trader.setup_engine.unicorn import decide_unicorn_setup


REPO_ROOT = Path(__file__).resolve().parents[3]
SRC = REPO_ROOT / "src" / "ict_trader"


def test_contract_facing_flow_modules_do_not_import_detector_private_schemas() -> None:
    modules = [
        SRC / "planning" / "models.py",
        SRC / "planning" / "flow.py",
        SRC / "setup_engine" / "ote.py",
        SRC / "setup_engine" / "unicorn.py",
        SRC / "entry_engine" / "models.py",
        SRC / "entry_engine" / "candidates.py",
        SRC / "risk_engine" / "evaluator.py",
        SRC / "order_engine" / "factory.py",
    ]

    offenders = {
        path.relative_to(REPO_ROOT).as_posix(): imports
        for path in modules
        for imports in [_imports_containing(path, "pda_engine")]
        if imports
    }

    assert offenders == {}


def test_entry_engine_package_keeps_legacy_detector_imports_lazy() -> None:
    init_imports = _import_modules(SRC / "entry_engine" / "__init__.py")

    assert "base" not in init_imports
    assert "unicorn" not in init_imports
    assert "ote" not in init_imports
    assert not _imports_containing(SRC / "entry_engine" / "__init__.py", "pda_engine")


def test_entry_engine_package_import_does_not_load_detector_private_modules() -> None:
    env = {**os.environ, "PYTHONPATH": str(SRC.parent)}
    code = (
        "import sys; "
        "import ict_trader.entry_engine; "
        "print(any(name.startswith('ict_trader.pda_engine') for name in sys.modules))"
    )

    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )

    assert result.stdout.strip() == "False"


def test_contract_packages_import_without_planning_order_risk_cycles() -> None:
    modules = [
        "ict_trader.planning",
        "ict_trader.planning.flow",
        "ict_trader.order_engine",
        "ict_trader.order_engine.models",
        "ict_trader.risk_engine",
        "ict_trader.risk_engine.models",
    ]

    failures = {
        module: result.stderr.strip() or result.stdout.strip()
        for module in modules
        for result in [_run_fresh_import(module)]
        if result.returncode
    }

    assert failures == {}


def test_entry_engine_does_not_create_order_intents() -> None:
    offenders: dict[str, list[str]] = {}
    for path in (SRC / "entry_engine").glob("*.py"):
        bad_imports = _imports_containing(path, "order_engine")
        bad_names = sorted(_names_containing(path, "OrderIntent"))
        if bad_imports or bad_names:
            offenders[path.relative_to(REPO_ROOT).as_posix()] = [*bad_imports, *bad_names]

    assert offenders == {}


def test_setup_decision_entrypoint_requires_trading_plan() -> None:
    for entrypoint in (decide_unicorn_setup, decide_ote_setup):
        signature = inspect.signature(entrypoint)

        assert "snapshot" in signature.parameters
        assert "plan" in signature.parameters
        assert signature.parameters["plan"].annotation == "TradingPlan"


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(), filename=str(path))


def _run_fresh_import(module: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(SRC.parent)}
    code = f"import importlib; importlib.import_module({module!r})"
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )


def _import_modules(path: Path) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            modules.add(node.module or "")
    return modules


def _imports_containing(path: Path, needle: str) -> list[str]:
    return sorted(module for module in _import_modules(path) if needle in module)


def _names_containing(path: Path, needle: str) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Name) and needle in node.id:
            names.add(node.id)
        elif isinstance(node, ast.Attribute) and needle in node.attr:
            names.add(node.attr)
    return names
