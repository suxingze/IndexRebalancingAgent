from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from app.adapters.llm import build_intent_parser
from app.adapters.market_data import build_market_data_provider
from app.agent.orchestrator import AgentOrchestrator
from app.audit.logger import AuditLogger
from app.config import load_env_file
from app.mcp_tools.tools import MCPToolRegistry


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run index rebalance agent workflow.")
    parser.add_argument("--instruction", required=True, help="Natural language instruction.")
    parser.add_argument(
        "--portfolio",
        default=os.getenv("AGENT_DEFAULT_PORTFOLIO"),
        help="Portfolio identifier. Defaults to AGENT_DEFAULT_PORTFOLIO in .env or env.",
    )
    parser.add_argument(
        "--date",
        default=os.getenv("AGENT_DEFAULT_DATE"),
        help="Valuation date in YYYY-MM-DD. Defaults to AGENT_DEFAULT_DATE in .env or env.",
    )
    parser.add_argument(
        "--output-dir",
        default=os.getenv("AGENT_DEFAULT_OUTPUT_DIR", "runs"),
        help="Directory for audit logs and generated artifacts.",
    )
    return parser


def main() -> None:
    load_env_file()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args()
    if not args.portfolio:
        raise ValueError("Missing portfolio. Pass --portfolio or set AGENT_DEFAULT_PORTFOLIO in .env.")
    if not args.date:
        raise ValueError("Missing date. Pass --date or set AGENT_DEFAULT_DATE in .env.")
    audit_logger = AuditLogger(Path(args.output_dir))
    parser = build_intent_parser()
    tool_transport = os.getenv("AGENT_TOOL_TRANSPORT", "local").lower()
    if tool_transport != "local":
        raise ValueError(
            "The CLI runtime currently supports AGENT_TOOL_TRANSPORT=local only. "
            "Use `run-mcp-server` to expose the tool layer as a real MCP server for external clients."
        )
    provider = build_market_data_provider()
    tools = MCPToolRegistry(provider)

    with tools:
        orchestrator = AgentOrchestrator(
            intent_parser=parser,
            tools=tools,
            audit_logger=audit_logger,
        )
        result = orchestrator.run(
            instruction=args.instruction,
            portfolio_id=args.portfolio,
            as_of_date=args.date,
        )
    print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
