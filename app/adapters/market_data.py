from __future__ import annotations

import json
import os
from typing import Protocol

import anyio

from app.adapters.mock_data import MockMarketDataProvider
from app.schemas.models import PositionSnapshot, QuoteSnapshot, TargetWeight


class MarketDataProvider(Protocol):
    def get_positions(self, portfolio_id: str, as_of_date: str) -> list[PositionSnapshot]: ...

    def get_index_weights(self, index_id: str, rebalance_date: str) -> list[TargetWeight]: ...

    def get_quotes(self, symbols: list[str], as_of_time: str) -> list[QuoteSnapshot]: ...


class ExternalMCPToolClient:
    """Generic stdio MCP caller for external data tools."""

    def __init__(
        self,
        command: str,
        args: list[str],
        cwd: str | None = None,
    ) -> None:
        self.command = command
        self.args = args
        self.cwd = cwd

    def call_tool(self, tool_name: str, arguments: dict) -> dict:
        return anyio.run(self._call_tool, tool_name, arguments)

    async def _call_tool(self, tool_name: str, arguments: dict) -> dict:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        server = StdioServerParameters(
            command=self.command,
            args=self.args,
            cwd=self.cwd,
        )
        async with stdio_client(server) as streams:
            read_stream, write_stream = streams
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments)
                payload = result.structuredContent
                if payload is None:
                    raise ValueError(f"External MCP tool {tool_name} returned no structuredContent.")
                return payload


def build_external_mcp_client_from_env(
    command_env: str = "AGENT_EXTERNAL_MCP_COMMAND",
    args_env: str = "AGENT_EXTERNAL_MCP_ARGS",
    cwd_env: str = "AGENT_EXTERNAL_MCP_CWD",
) -> ExternalMCPToolClient:
    command = os.getenv(command_env)
    args_json = os.getenv(args_env)
    cwd = os.getenv(cwd_env) or None
    if not command or not args_json:
        raise ValueError(f"{command_env} and {args_env} must be configured.")
    args = json.loads(args_json)
    if not isinstance(args, list) or not all(isinstance(item, str) for item in args):
        raise ValueError(f"{args_env} must be a JSON array of strings.")
    return ExternalMCPToolClient(command=command, args=args, cwd=cwd)


class ExternalMCPQuoteProvider:
    """Fetch quote snapshots from an external MCP server over stdio."""

    def __init__(self, client: ExternalMCPToolClient, tool_name: str = "get_market_quotes") -> None:
        self.client = client
        self.tool_name = tool_name

    def get_quotes(self, symbols: list[str], as_of_time: str) -> list[QuoteSnapshot]:
        payload = self.client.call_tool(
            self.tool_name,
            {
                "symbols": symbols,
                "as_of_time": as_of_time,
            },
        )
        if payload.get("status") != "success":
            raise ValueError(f"External MCP quote tool failed: {payload.get('errors', ['unknown error'])}")
        return [QuoteSnapshot.model_validate(item) for item in payload["data"]]

    @classmethod
    def from_env(cls) -> "ExternalMCPQuoteProvider":
        client = build_external_mcp_client_from_env()
        tool_name = os.getenv("AGENT_EXTERNAL_MCP_QUOTE_TOOL", "get_market_quotes")
        return cls(client=client, tool_name=tool_name)


class ExternalMCPPositionProvider:
    """Fetch portfolio positions from an external MCP server over stdio."""

    def __init__(self, client: ExternalMCPToolClient, tool_name: str = "get_portfolio_positions") -> None:
        self.client = client
        self.tool_name = tool_name

    def get_positions(self, portfolio_id: str, as_of_date: str) -> list[PositionSnapshot]:
        payload = self.client.call_tool(
            self.tool_name,
            {
                "portfolio_id": portfolio_id,
                "as_of_date": as_of_date,
            },
        )
        if payload.get("status") != "success":
            raise ValueError(f"External MCP position tool failed: {payload.get('errors', ['unknown error'])}")
        return [PositionSnapshot.model_validate(item) for item in payload["data"]]

    @classmethod
    def from_env(cls) -> "ExternalMCPPositionProvider":
        client = build_external_mcp_client_from_env(
            command_env="AGENT_EXTERNAL_POSITION_MCP_COMMAND",
            args_env="AGENT_EXTERNAL_POSITION_MCP_ARGS",
            cwd_env="AGENT_EXTERNAL_POSITION_MCP_CWD",
        )
        tool_name = os.getenv("AGENT_EXTERNAL_POSITION_MCP_TOOL", "get_portfolio_positions")
        return cls(client=client, tool_name=tool_name)


class HybridMarketDataProvider:
    """Allow positions and quotes to come from different providers while index weights stay local."""

    def __init__(self, base_provider: MockMarketDataProvider, position_provider, quote_provider) -> None:
        self.base_provider = base_provider
        self.position_provider = position_provider
        self.quote_provider = quote_provider

    def get_positions(self, portfolio_id: str, as_of_date: str) -> list[PositionSnapshot]:
        return self.position_provider.get_positions(portfolio_id, as_of_date)

    def get_index_weights(self, index_id: str, rebalance_date: str) -> list[TargetWeight]:
        return self.base_provider.get_index_weights(index_id, rebalance_date)

    def get_quotes(self, symbols: list[str], as_of_time: str) -> list[QuoteSnapshot]:
        return self.quote_provider.get_quotes(symbols, as_of_time)


def build_market_data_provider() -> MarketDataProvider:
    base_provider = MockMarketDataProvider()
    quote_source = os.getenv("AGENT_QUOTE_SOURCE", "mock").lower()
    position_source = os.getenv("AGENT_POSITION_SOURCE", "mock").lower()

    if position_source == "mock":
        position_provider = base_provider
    elif position_source == "external_mcp":
        position_provider = ExternalMCPPositionProvider.from_env()
    else:
        raise ValueError("AGENT_POSITION_SOURCE must be one of: mock, external_mcp.")

    if quote_source == "mock":
        quote_provider = base_provider
    elif quote_source == "external_mcp":
        quote_provider = ExternalMCPQuoteProvider.from_env()
    else:
        raise ValueError("AGENT_QUOTE_SOURCE must be one of: mock, external_mcp.")

    return HybridMarketDataProvider(
        base_provider=base_provider,
        position_provider=position_provider,
        quote_provider=quote_provider,
    )
