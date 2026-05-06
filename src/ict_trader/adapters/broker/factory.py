"""Broker adapter factory — reads config/tradingview.yaml + broker.yaml.

Phase 1 implements ``tv_paper`` (TV UI via MCP). Phase 3+ adds ``paper_sim``
(internal in-memory matching engine, multi-instrument). ``tradovate`` (Phase 13)
remains a NotImplementedError marker so the milestone stays greppable.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from ..mcp.client import MCPClient, MCPConfig
from .base import BrokerAdapter
from .instruments import BrokerInstrumentRegistry
from .paper_sim import PaperSimBrokerAdapter, PaperSimConfig
from .tv_paper import TVAdapterConfig, TVPaperBrokerAdapter


def load_tv_config(path: str | Path) -> dict[str, Any]:
    """Load the ``tradingview_mcp`` block from a YAML file."""
    with Path(path).open() as f:
        data = yaml.safe_load(f)
    return dict(data["tradingview_mcp"])


def build_tv_paper_adapter(tv_config: dict[str, Any]) -> tuple[MCPClient, TVPaperBrokerAdapter]:
    """Wire MCPClient + TVPaperBrokerAdapter from a parsed tradingview.yaml block.

    Caller owns lifecycle: must call ``await mcp.start()`` before using the
    adapter, and ``await mcp.close()`` when done.
    """
    mcp_cfg = MCPConfig.from_yaml_dict(tv_config)
    adapter_cfg = TVAdapterConfig.from_yaml_dict(tv_config)
    client = MCPClient(mcp_cfg)
    adapter = TVPaperBrokerAdapter(client, adapter_cfg)
    return client, adapter


def build_paper_sim_adapter(
    *,
    instruments_yaml_path: str | Path | None = None,
    config: PaperSimConfig | None = None,
) -> PaperSimBrokerAdapter:
    """Build a paper-sim adapter from ``config/instruments.yaml``.

    When ``instruments_yaml_path`` is None, falls back to the project's
    hard-coded micro-futures defaults so unit tests don't depend on filesystem
    state.
    """
    if instruments_yaml_path is None:
        registry = BrokerInstrumentRegistry.default_micro_futures()
    else:
        registry = BrokerInstrumentRegistry.from_yaml(instruments_yaml_path)
    return PaperSimBrokerAdapter(registry, config=config)


def create_broker(
    kind: str,
    *,
    tv_config_path: str | Path | None = None,
    instruments_yaml_path: str | Path | None = None,
) -> tuple[MCPClient | None, BrokerAdapter]:
    """Dispatch to a concrete adapter by kind string.

    Parameters
    ----------
    kind
        One of ``tv_paper`` (Phase 1-2), ``paper_sim`` (Phase 3+),
        ``internal`` (legacy alias for ``paper_sim``), ``tradovate`` (Phase 13).
    tv_config_path
        Path to ``config/tradingview.yaml``. Required for ``tv_paper``.
    instruments_yaml_path
        Path to ``config/instruments.yaml``. Optional for ``paper_sim``;
        defaults to the project's hard-coded micro-futures registry.

    Returns
    -------
    (mcp_client, adapter)
        ``mcp_client`` is None for backends that don't use MCP.
    """
    if kind == "tv_paper":
        if tv_config_path is None:
            raise ValueError("tv_paper adapter requires tv_config_path")
        tv_config = load_tv_config(tv_config_path)
        mcp, adapter = build_tv_paper_adapter(tv_config)
        return mcp, adapter
    if kind in {"paper_sim", "internal"}:
        return None, build_paper_sim_adapter(instruments_yaml_path=instruments_yaml_path)
    if kind == "tradovate":
        raise NotImplementedError("Tradovate broker is Phase 13 scope; not implemented in Phase 1")
    raise ValueError(f"unknown broker kind: {kind!r}")
