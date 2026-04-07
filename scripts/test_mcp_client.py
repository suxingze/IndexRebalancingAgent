from __future__ import annotations

import argparse
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Diagnostic MCP client for the rebalance tool server.")
    parser.add_argument(
        "--server-cwd",
        default=str(Path(__file__).resolve().parents[1]),
        help="Working directory used to launch the MCP server process.",
    )
    parser.add_argument(
        "--server-module",
        default="app.mcp_tools.server",
        help="Python module used to launch the MCP server, e.g. app.quote_mcp.server.",
    )
    parser.add_argument(
        "--server-command",
        default="python",
        help="Command used to launch the MCP server process.",
    )
    parser.add_argument(
        "--server-args",
        default="",
        help="Optional JSON array of extra server args. If omitted, uses ['-m', <server-module>].",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list-tools", help="List tools exposed by the MCP server.")
    list_parser.add_argument(
        "--show-schema",
        action="store_true",
        help="Include the input schema for each tool.",
    )

    call_parser = subparsers.add_parser("call-tool", help="Call a specific tool on the MCP server.")
    call_parser.add_argument(
        "--tool",
        default="get_portfolio_positions",
        help="Tool name to call on the MCP server.",
    )
    call_parser.add_argument(
        "--arguments",
        default='{"portfolio_id":"PORT001","as_of_date":"2026-04-06"}',
        help="JSON string passed as tool arguments.",
    )
    return parser


async def list_tools(server_cwd: str, server_command: str, server_args: list[str], show_schema: bool) -> None:
    async with _connect(server_cwd, server_command, server_args) as session:
        result = await session.list_tools()
        tools: list[dict[str, Any]] = []
        for tool in result.tools:
            payload = {
                "name": tool.name,
                "description": tool.description,
            }
            if show_schema:
                payload["inputSchema"] = tool.inputSchema
            tools.append(payload)
        print(json.dumps({"tools": tools}, ensure_ascii=False, indent=2))


async def call_tool(server_cwd: str, server_command: str, server_args: list[str], tool_name: str, arguments_json: str) -> None:
    async with _connect(server_cwd, server_command, server_args) as session:
        arguments = json.loads(arguments_json)
        result = await session.call_tool(tool_name, arguments)
        payload = result.structuredContent
        if payload is None:
            payload = {
                "content": [
                    getattr(item, "text", str(item))
                    for item in result.content
                ]
            }
        print(json.dumps(payload, ensure_ascii=False, indent=2))


@asynccontextmanager
async def _connect(server_cwd: str, server_command: str, server_args: list[str]):
    server = StdioServerParameters(
        command=server_command,
        args=server_args,
        cwd=server_cwd,
    )
    async with stdio_client(server) as streams:
        read_stream, write_stream = streams
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            yield session


def main() -> None:
    args = build_parser().parse_args()
    server_args = json.loads(args.server_args) if args.server_args else ["-m", args.server_module]
    if not isinstance(server_args, list) or not all(isinstance(item, str) for item in server_args):
        raise ValueError("--server-args must be a JSON array of strings.")
    try:
        if args.command == "list-tools":
            anyio.run(list_tools, args.server_cwd, args.server_command, server_args, args.show_schema)
        elif args.command == "call-tool":
            anyio.run(call_tool, args.server_cwd, args.server_command, server_args, args.tool, args.arguments)
        else:
            raise ValueError(f"Unsupported command: {args.command}")
    except Exception as exc:
        print(
            json.dumps(
                {
                    "status": "error",
                    "message": str(exc),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        raise


if __name__ == "__main__":
    main()
