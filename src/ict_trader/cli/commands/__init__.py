"""CLI subcommand callbacks per ``docs/m2/cli_layer_contract.md`` §2.

Each module exposes a single ``run`` callable consumed by the Typer
``app`` registered in :mod:`ict_trader.cli`. Subcommand callbacks must
not perform any IO at import time — every PG / scheduler / FastAPI / LLM
side effect is deferred to the function body so ``ict-trader --help``
remains import-side-effect free (per spec §1.3.10).
"""

from __future__ import annotations
