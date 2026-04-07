from __future__ import annotations

import json
import os
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

from app.schemas.models import ToolResponse


class MCPStdioToolRegistry:
    """Client-backed tool registry that talks to a real MCP server over stdio."""

    def __init__(
        self,
        command: str | None = None,
        args: list[str] | None = None,
        cwd: str | Path | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        self.command = command or sys.executable
        self.args = args or ["-m", "app.mcp_tools.server"]
        self.cwd = str(cwd or Path.cwd())
        self.env = env or os.environ.copy()
        self.read_timeout_seconds = int(self.env.get("AGENT_MCP_READ_TIMEOUT_SECONDS", "15"))
        self._portal_cm = None
        self._portal = None
        self._stdio_cm = None
        self._stdio_streams = None
        self._session_cm = None
        self._session = None

    def __enter__(self) -> "MCPStdioToolRegistry":
        try:
            from anyio.from_thread import start_blocking_portal
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError as exc:
            raise RuntimeError(
                "MCP support is not available in this Python environment. "
                "Install the 'mcp' package or run with AGENT_TOOL_TRANSPORT=local."
            ) from exc

        self._portal_cm = start_blocking_portal()
        self._portal = self._portal_cm.__enter__()
        server = StdioServerParameters(
            command=self.command,
            args=self.args,
            cwd=self.cwd,
            env=self.env,
        )
        self._stdio_cm = stdio_client(server)
        self._stdio_streams = self._portal.call(self._stdio_cm.__aenter__)
        read_stream, write_stream = self._stdio_streams
        self._session_cm = ClientSession(read_stream, write_stream)
        self._session = self._portal.call(self._session_cm.__aenter__)
        self._portal.call(self._session.initialize)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._portal and self._session_cm:
            self._portal.call(self._session_cm.__aexit__, exc_type, exc, tb)
        if self._portal and self._stdio_cm:
            self._portal.call(self._stdio_cm.__aexit__, exc_type, exc, tb)
        if self._portal_cm:
            self._portal_cm.__exit__(exc_type, exc, tb)
        self._portal = None
        self._session = None

    def get_portfolio_positions(self, portfolio_id: str, as_of_date: str) -> ToolResponse:
        return self._call_tool("get_portfolio_positions", {"portfolio_id": portfolio_id, "as_of_date": as_of_date})

    def get_index_weights(self, index_id: str, rebalance_date: str) -> ToolResponse:
        return self._call_tool("get_index_weights", {"index_id": index_id, "rebalance_date": rebalance_date})

    def get_market_quotes(self, symbols: list[str], as_of_time: str) -> ToolResponse:
        return self._call_tool("get_market_quotes", {"symbols": symbols, "as_of_time": as_of_time})

    def calculate_target_positions(self, current_positions, target_weights, quotes, constraints) -> ToolResponse:
        return self._call_tool(
            "calculate_target_positions",
            {
                "current_positions": [item.model_dump(mode="json") if hasattr(item, "model_dump") else item for item in current_positions],
                "target_weights": [item.model_dump(mode="json") if hasattr(item, "model_dump") else item for item in target_weights],
                "quotes": [item.model_dump(mode="json") if hasattr(item, "model_dump") else item for item in quotes],
                "constraints": constraints.model_dump(mode="json") if hasattr(constraints, "model_dump") else constraints,
            },
        )

    def validate_trade_constraints(self, proposed_orders, quotes, constraints) -> ToolResponse:
        return self._call_tool(
            "validate_trade_constraints",
            {
                "proposed_orders": [item.model_dump(mode="json") if hasattr(item, "model_dump") else item for item in proposed_orders],
                "quotes": [item.model_dump(mode="json") if hasattr(item, "model_dump") else item for item in quotes],
                "constraints": constraints.model_dump(mode="json") if hasattr(constraints, "model_dump") else constraints,
            },
        )

    def generate_order_tickets(self, portfolio_id: str, accepted_orders) -> ToolResponse:
        return self._call_tool(
            "generate_order_tickets",
            {
                "portfolio_id": portfolio_id,
                "accepted_orders": [item.model_dump(mode="json") if hasattr(item, "model_dump") else item for item in accepted_orders],
            },
        )

    def build_summary(self, portfolio_id: str, index_id: str, as_of_date: str, nav, target_positions, validation_result) -> ToolResponse:
        return self._call_tool(
            "build_summary",
            {
                "portfolio_id": portfolio_id,
                "index_id": index_id,
                "as_of_date": as_of_date,
                "nav": str(nav),
                "target_positions": [item.model_dump(mode="json") if hasattr(item, "model_dump") else item for item in target_positions],
                "validation_result": validation_result.model_dump(mode="json") if hasattr(validation_result, "model_dump") else validation_result,
            },
        )

    def propose_orders(self, target_positions, quotes) -> ToolResponse:
        return self._call_tool(
            "propose_orders",
            {
                "target_positions": [item.model_dump(mode="json") if hasattr(item, "model_dump") else item for item in target_positions],
                "quotes": [item.model_dump(mode="json") if hasattr(item, "model_dump") else item for item in quotes],
            },
        )

    def _call_tool(self, tool_name: str, arguments: dict[str, Any]) -> ToolResponse:
        if self._portal is None or self._session is None:
            raise RuntimeError("MCPStdioToolRegistry must be used as a context manager.")
        result = self._portal.call(
            self._session.call_tool,
            tool_name,
            arguments,
            timedelta(seconds=self.read_timeout_seconds),
        )
        payload = result.structuredContent
        if payload is None:
            payload = self._extract_text_content(result.content)
        if result.isError:
            if isinstance(payload, dict):
                return ToolResponse(
                    status="error",
                    data=payload.get("data"),
                    warnings=payload.get("warnings", []),
                    errors=payload.get("errors", ["Unknown MCP tool error."]),
                )
            return ToolResponse(status="error", data=None, errors=[str(payload)])
        return ToolResponse.model_validate(payload)

    @staticmethod
    def _extract_text_content(content: list[Any]) -> dict[str, Any]:
        texts = [item.text for item in content if getattr(item, "type", None) == "text"]
        if not texts:
            raise ValueError("MCP tool returned no structured content.")
        return json.loads(texts[0])
