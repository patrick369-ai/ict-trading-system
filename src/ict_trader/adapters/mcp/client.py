"""Async MCP stdio client for tradingview-mcp.

Owns the Node subprocess lifecycle and speaks JSON-RPC 2.0 (newline-delimited)
per the Model Context Protocol stdio transport spec. The tradingview-mcp server
reads ``CDP_HOST`` / ``CDP_PORT`` from env, so CDP host detection happens in
Python and is passed through at spawn time.

The ``subscribe`` method is a Stage C placeholder (constraint #9) — deliberately
unimplemented so the data pipeline can grow into it without reshaping call sites.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from itertools import count
from typing import Any

from .host_detect import detect_cdp_host

logger = logging.getLogger(__name__)

_MCP_PROTOCOL_VERSION = "2024-11-05"


class MCPError(RuntimeError):
    """Base class for MCP client failures."""


class MCPTransportError(MCPError):
    """Subprocess died, stdio closed, or framing broke."""


class MCPCallError(MCPError):
    """Tool call returned a JSON-RPC error or isError=true content envelope."""


@dataclass(frozen=True)
class MCPConfig:
    server_path: str
    node_command: str
    cdp_host: str | None  # None → auto-detect via host_detect_strategies
    cdp_port: int
    host_detect_strategies: list[str]
    call_timeout_seconds: float
    max_reconnect_attempts: int
    reconnect_delay_seconds: float

    @classmethod
    def from_yaml_dict(cls, cfg: dict[str, Any]) -> MCPConfig:
        """Parse the ``tradingview_mcp`` block of ``config/tradingview.yaml``."""
        cdp = cfg["cdp"]
        return cls(
            server_path=cfg["server_path"],
            node_command=cfg.get("node_command", "node"),
            cdp_host=cdp.get("host"),
            cdp_port=int(cdp.get("port", 9222)),
            host_detect_strategies=list(cdp.get("host_detect_strategies", [])),
            call_timeout_seconds=float(cfg.get("call_timeout_seconds", 30)),
            max_reconnect_attempts=int(cfg.get("max_reconnect_attempts", 3)),
            reconnect_delay_seconds=float(cfg.get("reconnect_delay_seconds", 2)),
        )


class MCPClient:
    """One Python ↔ one Node subprocess ↔ one MCP session.

    Not thread-safe. Use one client per event loop; sharing across loops breaks
    the pipe reader task. ``start()`` / ``close()`` explicitly, or use the
    module-level ``mcp_session`` context manager.
    """

    def __init__(self, config: MCPConfig) -> None:
        self._config = config
        self._proc: asyncio.subprocess.Process | None = None
        self._reader_task: asyncio.Task[None] | None = None
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._id_gen = count(1)
        self._write_lock = asyncio.Lock()
        self._resolved_host: str | None = None

    @property
    def resolved_host(self) -> str | None:
        return self._resolved_host

    async def start(self) -> None:
        if self._proc is not None:
            return
        host = self._config.cdp_host or detect_cdp_host(self._config.host_detect_strategies)
        self._resolved_host = host
        env = {
            **os.environ,
            "CDP_HOST": host,
            "CDP_PORT": str(self._config.cdp_port),
        }
        logger.info(
            "spawning tradingview-mcp: %s %s (CDP %s:%s)",
            self._config.node_command,
            self._config.server_path,
            host,
            self._config.cdp_port,
        )
        # 16 MiB stdout buffer — default 64 KiB chokes on verbose Pine pulls
        # (e.g. data_get_pine_boxes verbose=true with 500 boxes hits the limit).
        self._proc = await asyncio.create_subprocess_exec(
            self._config.node_command,
            self._config.server_path,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=16 * 1024 * 1024,
            env=env,
        )
        self._reader_task = asyncio.create_task(self._read_loop(), name="mcp-reader")
        await self._initialize()

    async def close(self) -> None:
        if self._reader_task is not None:
            self._reader_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._reader_task
            self._reader_task = None
        if self._proc is not None:
            try:
                if self._proc.stdin is not None and not self._proc.stdin.is_closing():
                    self._proc.stdin.close()
                if self._proc.returncode is None:
                    self._proc.terminate()
                    try:
                        await asyncio.wait_for(self._proc.wait(), timeout=3)
                    except TimeoutError:
                        self._proc.kill()
                        await self._proc.wait()
            finally:
                self._proc = None
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(MCPTransportError("client closed"))
        self._pending.clear()

    async def call(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        """Invoke a single MCP tool and return the parsed JSON payload.

        tradingview-mcp tools return ``{"content": [{"type": "text", "text": "<json>"}]}``;
        this method unwraps the envelope and returns the decoded JSON object.
        """
        raw = await self._request(
            "tools/call",
            {"name": tool, "arguments": arguments or {}},
        )
        if raw.get("isError"):
            raise MCPCallError(f"{tool} returned isError: {raw}")
        content = raw.get("content", [])
        if not content:
            return None
        first = content[0]
        if first.get("type") != "text":
            return first
        text = first.get("text", "")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    async def health(self) -> bool:
        """Cheap liveness probe using the MCP tv_health_check tool."""
        try:
            result = await self.call("tv_health_check")
        except (MCPError, TimeoutError):
            return False
        if isinstance(result, dict):
            return bool(result.get("connected") or result.get("ok") or result.get("success"))
        return False

    async def subscribe(
        self, tool: str, arguments: dict[str, Any] | None = None
    ) -> AsyncIterator[Any]:
        """Stage C placeholder — will yield realtime deltas from a streaming tool.

        Phase 1 Stage B does not implement streaming because the tradingview-mcp
        server exposes tools as one-shot request/response. The Stage C data
        pipeline will either add a wrapping poll loop here or adopt a future
        server-push variant; either way the call site stays ``async for``.
        """
        raise NotImplementedError(
            "MCPClient.subscribe is reserved for Phase 1 Stage C (data pipeline); "
            "not implemented in Stage B"
        )
        yield  # pragma: no cover — makes this an async generator for typing

    async def _initialize(self) -> None:
        info = await self._request(
            "initialize",
            {
                "protocolVersion": _MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "ict-trader", "version": "0.1.0"},
            },
        )
        logger.debug("mcp initialized: %s", info.get("serverInfo"))
        await self._notify("notifications/initialized", {})

    async def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if self._proc is None or self._proc.stdin is None:
            raise MCPTransportError("client not started")
        req_id = next(self._id_gen)
        fut: asyncio.Future[dict[str, Any]] = asyncio.get_event_loop().create_future()
        self._pending[req_id] = fut
        payload = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params,
        }
        await self._write(payload)
        try:
            return await asyncio.wait_for(fut, timeout=self._config.call_timeout_seconds)
        except TimeoutError as exc:
            self._pending.pop(req_id, None)
            raise MCPTransportError(
                f"timeout waiting for {method} (>{self._config.call_timeout_seconds}s)"
            ) from exc

    async def _notify(self, method: str, params: dict[str, Any]) -> None:
        payload = {"jsonrpc": "2.0", "method": method, "params": params}
        await self._write(payload)

    async def _write(self, payload: dict[str, Any]) -> None:
        assert self._proc is not None and self._proc.stdin is not None
        data = (json.dumps(payload) + "\n").encode("utf-8")
        async with self._write_lock:
            self._proc.stdin.write(data)
            await self._proc.stdin.drain()

    async def _read_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        stdout = self._proc.stdout
        try:
            while True:
                line = await stdout.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line.decode("utf-8").rstrip())
                except json.JSONDecodeError:
                    logger.warning("mcp read non-JSON line: %r", line[:200])
                    continue
                self._dispatch(msg)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover — defensive
            logger.exception("mcp reader crashed: %s", exc)
        finally:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(MCPTransportError("stdout closed"))
            self._pending.clear()

    def _dispatch(self, msg: dict[str, Any]) -> None:
        msg_id = msg.get("id")
        if msg_id is None:
            return  # server-side notification, ignore
        fut = self._pending.pop(int(msg_id), None)
        if fut is None or fut.done():
            return
        if "error" in msg:
            fut.set_exception(MCPCallError(f"jsonrpc error: {msg['error']}"))
            return
        fut.set_result(msg.get("result", {}))


@asynccontextmanager
async def mcp_session(config: MCPConfig) -> AsyncIterator[MCPClient]:
    """Start + auto-close an ``MCPClient`` for the duration of the ``async with``."""
    client = MCPClient(config)
    await client.start()
    try:
        yield client
    finally:
        await client.close()
