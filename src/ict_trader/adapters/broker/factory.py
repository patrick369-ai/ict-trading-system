"""Broker adapter factory — reads config/tradingview.yaml + broker.yaml.

Phase 1 only the ``tv_paper`` key is implemented; ``internal`` (Phase 3) and
``tradovate`` (Phase 13) routes intentionally raise NotImplementedError so the
missing milestone markers stay greppable.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from ..mcp.client import MCPClient, MCPConfig
from .base import BrokerAdapter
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


def create_broker(
    kind: str, *, tv_config_path: str | Path | None = None
) -> tuple[MCPClient | None, BrokerAdapter]:
    """Dispatch to a concrete adapter by kind string.

    Parameters
    ----------
    kind
        One of ``tv_paper`` (Phase 1-2), ``internal`` (Phase 3), ``tradovate``
        (Phase 13).
    tv_config_path
        Path to ``config/tradingview.yaml``. Required for ``tv_paper``.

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
    if kind == "internal":
        raise NotImplementedError(
            "internal paper broker is Phase 3 scope; not implemented in Phase 1"
        )
    if kind == "tradovate":
        raise NotImplementedError("Tradovate broker is Phase 13 scope; not implemented in Phase 1")
    raise ValueError(f"unknown broker kind: {kind!r}")
