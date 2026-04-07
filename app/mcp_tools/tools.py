from __future__ import annotations

from app.adapters.mock_data import MockMarketDataProvider
from app.domain.engine import (
    build_reconciliation_summary,
    calculate_target_positions,
    generate_order_tickets,
    generate_proposed_orders,
    validate_trade_constraints,
)
from app.schemas.models import ConstraintSpec, ToolResponse


class MCPToolRegistry:
    def __init__(self, provider: MockMarketDataProvider) -> None:
        self.provider = provider

    def __enter__(self) -> "MCPToolRegistry":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def get_portfolio_positions(self, portfolio_id: str, as_of_date: str) -> ToolResponse:
        data = self.provider.get_positions(portfolio_id, as_of_date)
        return ToolResponse(data=[item.model_dump(mode="json") for item in data])

    def get_index_weights(self, index_id: str, rebalance_date: str) -> ToolResponse:
        data = self.provider.get_index_weights(index_id, rebalance_date)
        return ToolResponse(data=[item.model_dump(mode="json") for item in data])

    def get_market_quotes(self, symbols: list[str], as_of_time: str) -> ToolResponse:
        data = self.provider.get_quotes(symbols, as_of_time)
        return ToolResponse(data=[item.model_dump(mode="json") for item in data])

    def calculate_target_positions(
        self,
        current_positions,
        target_weights,
        quotes,
        constraints: ConstraintSpec,
    ) -> ToolResponse:
        nav, target_positions = calculate_target_positions(
            current_positions=current_positions,
            target_weights=target_weights,
            quotes=quotes,
            constraints=constraints,
        )
        data = {
            "nav": str(nav),
            "target_positions": [item.model_dump(mode="json") for item in target_positions],
        }
        return ToolResponse(data=data)

    def validate_trade_constraints(self, proposed_orders, quotes, constraints: ConstraintSpec) -> ToolResponse:
        result = validate_trade_constraints(proposed_orders, quotes, constraints)
        return ToolResponse(
            data=result.model_dump(mode="json"),
            warnings=result.warnings,
        )

    def generate_order_tickets(self, portfolio_id: str, accepted_orders) -> ToolResponse:
        tickets = generate_order_tickets(portfolio_id, accepted_orders)
        return ToolResponse(data=[item.model_dump(mode="json") for item in tickets])

    def build_summary(self, portfolio_id: str, index_id: str, as_of_date: str, nav, target_positions, validation_result) -> ToolResponse:
        summary = build_reconciliation_summary(
            portfolio_id=portfolio_id,
            index_id=index_id,
            as_of_date=as_of_date,
            nav=nav,
            target_positions=target_positions,
            validation_result=validation_result,
        )
        return ToolResponse(data=summary.model_dump(mode="json"))

    @staticmethod
    def propose_orders(target_positions, quotes) -> ToolResponse:
        orders = generate_proposed_orders(target_positions=target_positions, quotes=quotes)
        return ToolResponse(data=[item.model_dump(mode="json") for item in orders])
