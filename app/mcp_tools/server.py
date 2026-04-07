from __future__ import annotations

from decimal import Decimal

from app.adapters.market_data import build_market_data_provider
from app.mcp_tools.tools import MCPToolRegistry
from app.schemas.models import (
    ConstraintSpec,
    PositionSnapshot,
    ProposedOrder,
    QuoteSnapshot,
    TargetPosition,
    TargetWeight,
    ToolResponse,
    ValidationResult,
)


def create_mcp_server():
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP(
        name="index-rebalance-tools",
        instructions="MCP server exposing tools for portfolio rebalance planning.",
    )
    registry = MCPToolRegistry(build_market_data_provider())

    @mcp.tool(name="get_portfolio_positions", description="Fetch a portfolio position snapshot.", structured_output=True)
    def get_portfolio_positions(portfolio_id: str, as_of_date: str) -> ToolResponse:
        return registry.get_portfolio_positions(portfolio_id, as_of_date)

    @mcp.tool(name="get_index_weights", description="Fetch target index weights.", structured_output=True)
    def get_index_weights(index_id: str, rebalance_date: str) -> ToolResponse:
        return registry.get_index_weights(index_id, rebalance_date)

    @mcp.tool(name="get_market_quotes", description="Fetch quote snapshots for symbols.", structured_output=True)
    def get_market_quotes(symbols: list[str], as_of_time: str) -> ToolResponse:
        return registry.get_market_quotes(symbols, as_of_time)

    @mcp.tool(name="calculate_target_positions", description="Calculate rebalance target positions.", structured_output=True)
    def calculate_target_positions(
        current_positions: list[dict],
        target_weights: list[dict],
        quotes: list[dict],
        constraints: dict,
    ) -> ToolResponse:
        return registry.calculate_target_positions(
            current_positions=[PositionSnapshot.model_validate(item) for item in current_positions],
            target_weights=[TargetWeight.model_validate(item) for item in target_weights],
            quotes=[QuoteSnapshot.model_validate(item) for item in quotes],
            constraints=ConstraintSpec.model_validate(constraints),
        )

    @mcp.tool(name="propose_orders", description="Generate proposed orders from target deltas.", structured_output=True)
    def propose_orders(target_positions: list[dict], quotes: list[dict]) -> ToolResponse:
        return registry.propose_orders(
            target_positions=[TargetPosition.model_validate(item) for item in target_positions],
            quotes=[QuoteSnapshot.model_validate(item) for item in quotes],
        )

    @mcp.tool(name="validate_trade_constraints", description="Validate proposed orders against trade constraints.", structured_output=True)
    def validate_trade_constraints(proposed_orders: list[dict], quotes: list[dict], constraints: dict) -> ToolResponse:
        return registry.validate_trade_constraints(
            proposed_orders=[ProposedOrder.model_validate(item) for item in proposed_orders],
            quotes=[QuoteSnapshot.model_validate(item) for item in quotes],
            constraints=ConstraintSpec.model_validate(constraints),
        )

    @mcp.tool(name="generate_order_tickets", description="Generate execution-ready order tickets.", structured_output=True)
    def generate_order_tickets(portfolio_id: str, accepted_orders: list[dict]) -> ToolResponse:
        return registry.generate_order_tickets(
            portfolio_id=portfolio_id,
            accepted_orders=[ProposedOrder.model_validate(item) for item in accepted_orders],
        )

    @mcp.tool(name="build_summary", description="Build reconciliation summary for the task.", structured_output=True)
    def build_summary(
        portfolio_id: str,
        index_id: str,
        as_of_date: str,
        nav: str,
        target_positions: list[dict],
        validation_result: dict,
    ) -> ToolResponse:
        return registry.build_summary(
            portfolio_id=portfolio_id,
            index_id=index_id,
            as_of_date=as_of_date,
            nav=Decimal(nav),
            target_positions=[TargetPosition.model_validate(item) for item in target_positions],
            validation_result=ValidationResult.model_validate(validation_result),
        )

    return mcp


def main() -> None:
    create_mcp_server().run(transport="stdio")


if __name__ == "__main__":
    main()
