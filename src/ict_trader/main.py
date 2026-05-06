"""Console-script entry point.

Per ``docs/m2/cli_layer_contract.md`` §2.1.

Delegates to :mod:`ict_trader.cli`. ``[project.scripts] ict-trader`` in
``pyproject.toml`` points directly at ``ict_trader.cli:app`` so this
module is only consumed by ``python -m ict_trader.main`` invocations.
"""

from __future__ import annotations

from ict_trader.cli import main


if __name__ == "__main__":
    main()
