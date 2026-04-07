from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from decimal import Decimal

from app.schemas.models import PositionSnapshot, ToolResponse


class StaticPositionProvider:
    """Minimal standalone position source used by the external position MCP server."""

    def __init__(self) -> None:
        self._positions = {
            "PORT001": [
                PositionSnapshot(symbol="600519.SH", quantity=500, market_value=Decimal("850000"), weight=Decimal("0.17")),
                PositionSnapshot(symbol="000858.SZ", quantity=3000, market_value=Decimal("420000"), weight=Decimal("0.084")),
                PositionSnapshot(symbol="601318.SH", quantity=4000, market_value=Decimal("240000"), weight=Decimal("0.048")),
                PositionSnapshot(symbol="600036.SH", quantity=6000, market_value=Decimal("270000"), weight=Decimal("0.054")),
                PositionSnapshot(symbol="300750.SZ", quantity=700, market_value=Decimal("175000"), weight=Decimal("0.035")),
            ]
        }

    def get_portfolio_positions(self, portfolio_id: str, as_of_date: str) -> ToolResponse:
        positions = self._positions.get(portfolio_id)
        if positions is None:
            return ToolResponse(
                status="error",
                data=[],
                warnings=[],
                errors=[f"No positions configured for portfolio {portfolio_id}."],
            )
        return ToolResponse(
            status="success",
            data=[position.model_dump(mode="json") for position in positions],
            warnings=[],
            errors=[],
        )


class FilePositionProvider:
    """Load position snapshots from a CSV or JSON file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def get_portfolio_positions(self, portfolio_id: str, as_of_date: str) -> ToolResponse:
        if not self.path.exists():
            return ToolResponse(
                status="error",
                data=[],
                warnings=[],
                errors=[f"Position snapshot file not found: {self.path}"],
            )
        rows = self._load_rows()
        matches = [
            row for row in rows
            if row["portfolio_id"] == portfolio_id and row["as_of_date"] == as_of_date
        ]
        if not matches:
            return ToolResponse(
                status="error",
                data=[],
                warnings=[],
                errors=[f"No positions found for portfolio={portfolio_id}, as_of_date={as_of_date}."],
            )
        positions = [
            PositionSnapshot(
                symbol=row["symbol"],
                quantity=int(row["quantity"]),
                market_value=Decimal(str(row.get("market_value", "0"))),
                weight=Decimal(str(row.get("weight", "0"))),
            ).model_dump(mode="json")
            for row in matches
        ]
        return ToolResponse(status="success", data=positions, warnings=[], errors=[])

    def _load_rows(self) -> list[dict]:
        if self.path.suffix.lower() == ".json":
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(payload, list):
                raise ValueError("JSON position snapshot must be a list of objects.")
            return payload
        if self.path.suffix.lower() == ".csv":
            with self.path.open("r", encoding="utf-8", newline="") as handle:
                return list(csv.DictReader(handle))
        raise ValueError(f"Unsupported position snapshot format: {self.path.suffix}")


def build_position_provider():
    source = os.getenv("POSITION_MCP_SOURCE", "file").lower()
    if source == "static":
        return StaticPositionProvider()
    if source == "file":
        path = os.getenv("POSITION_MCP_FILE_PATH", str(Path("data/portfolio_positions.csv").resolve()))
        return FilePositionProvider(path)
    raise ValueError("POSITION_MCP_SOURCE must be one of: file, static.")


def create_position_mcp_server():
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP(
        name="position-mcp-server",
        instructions="Standalone MCP server that returns portfolio position snapshots.",
    )
    provider = build_position_provider()

    @mcp.tool(
        name="get_portfolio_positions",
        description="Return a portfolio position snapshot for the requested portfolio and date.",
        structured_output=True,
    )
    def get_portfolio_positions(portfolio_id: str, as_of_date: str) -> ToolResponse:
        return provider.get_portfolio_positions(portfolio_id, as_of_date)

    return mcp


def main() -> None:
    create_position_mcp_server().run(transport="stdio")


if __name__ == "__main__":
    main()
