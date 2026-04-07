from __future__ import annotations

import json
import os
from decimal import Decimal
from urllib import parse, request
from urllib.error import HTTPError, URLError

from app.schemas.models import QuoteSnapshot, ToolResponse


class StaticQuoteProvider:
    """Minimal standalone quote source used by the external quote MCP server."""

    def __init__(self) -> None:
        self._quotes = {
            "600519.SH": QuoteSnapshot(symbol="600519.SH", price=Decimal("1700"), tradable=True, lot_size=100),
            "000858.SZ": QuoteSnapshot(symbol="000858.SZ", price=Decimal("140"), tradable=True, lot_size=100),
            "601318.SH": QuoteSnapshot(symbol="601318.SH", price=Decimal("60"), tradable=True, lot_size=100),
            "600036.SH": QuoteSnapshot(symbol="600036.SH", price=Decimal("45"), tradable=True, lot_size=100),
            "300750.SZ": QuoteSnapshot(symbol="300750.SZ", price=Decimal("250"), tradable=True, lot_size=100),
            "000333.SZ": QuoteSnapshot(symbol="000333.SZ", price=Decimal("55"), tradable=True, lot_size=100),
            "002475.SZ": QuoteSnapshot(symbol="002475.SZ", price=Decimal("30"), tradable=False, lot_size=100),
            "300122.SZ": QuoteSnapshot(symbol="300122.SZ", price=Decimal("75"), tradable=True, lot_size=100),
        }

    def get_market_quotes(self, symbols: list[str], as_of_time: str) -> ToolResponse:
        quotes: list[dict] = []
        missing: list[str] = []
        for symbol in symbols:
            quote = self._quotes.get(symbol)
            if quote is None:
                missing.append(symbol)
                continue
            quotes.append(quote.model_dump(mode="json"))

        warnings: list[str] = []
        status = "success"
        errors: list[str] = []
        if missing:
            warnings.append(f"Missing quotes for symbols: {', '.join(sorted(missing))}")
        return ToolResponse(
            status=status,
            data=quotes,
            warnings=warnings,
            errors=errors,
        )


class YahooFinanceQuoteProvider:
    """Fetch delayed quote snapshots from Yahoo Finance chart API."""

    def __init__(self, timeout_seconds: int = 15) -> None:
        self.timeout_seconds = timeout_seconds

    def get_market_quotes(self, symbols: list[str], as_of_time: str) -> ToolResponse:
        quotes: list[dict] = []
        warnings: list[str] = []
        errors: list[str] = []

        for symbol in symbols:
            yahoo_symbol = self._to_yahoo_symbol(symbol)
            try:
                payload = self._fetch_chart(yahoo_symbol)
                quotes.append(self._to_quote_snapshot(symbol, payload).model_dump(mode="json"))
            except Exception as exc:
                warnings.append(f"{symbol}: {exc}")

        status = "success" if quotes else "error"
        if not quotes:
            errors.append("No quotes could be fetched from Yahoo Finance.")
        return ToolResponse(
            status=status,
            data=quotes,
            warnings=warnings,
            errors=errors,
        )

    def _fetch_chart(self, yahoo_symbol: str) -> dict:
        query = parse.urlencode({"interval": "1d", "range": "1d"})
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_symbol}?{query}"
        req = request.Request(
            url=url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json",
            },
        )
        try:
            with request.urlopen(req, timeout=self.timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code}: {body}") from exc
        except URLError as exc:
            raise RuntimeError(f"connection failed: {exc.reason}") from exc

    @staticmethod
    def _to_yahoo_symbol(symbol: str) -> str:
        if symbol.endswith(".SH"):
            return symbol[:-3] + ".SS"
        if symbol.endswith(".SZ"):
            return symbol
        return symbol

    @staticmethod
    def _to_quote_snapshot(symbol: str, payload: dict) -> QuoteSnapshot:
        result = payload["chart"]["result"][0]
        meta = result["meta"]
        price = meta.get("regularMarketPrice") or meta.get("previousClose")
        if price is None:
            raise ValueError("missing market price in Yahoo response")
        market_state = str(meta.get("marketState", "")).upper()
        tradable = market_state not in {"POSTPOST", "CLOSED"} or price is not None
        return QuoteSnapshot(
            symbol=symbol,
            price=Decimal(str(price)),
            tradable=tradable,
            # A-share board-lot assumption. Adjust if your universe includes instruments with different lot rules.
            lot_size=100 if symbol.endswith((".SH", ".SZ")) else 1,
        )


def build_quote_provider():
    source = os.getenv("QUOTE_MCP_SOURCE", "yahoo_http").lower()
    if source == "static":
        return StaticQuoteProvider()
    if source == "yahoo_http":
        return YahooFinanceQuoteProvider(
            timeout_seconds=int(os.getenv("QUOTE_MCP_TIMEOUT_SECONDS", "15")),
        )
    raise ValueError("QUOTE_MCP_SOURCE must be one of: yahoo_http, static.")


def create_quote_mcp_server():
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP(
        name="quote-mcp-server",
        instructions="Standalone MCP server that returns quote snapshots for requested symbols.",
    )
    provider = build_quote_provider()

    @mcp.tool(
        name="get_market_quotes",
        description="Return quote snapshots for requested symbols.",
        structured_output=True,
    )
    def get_market_quotes(symbols: list[str], as_of_time: str) -> ToolResponse:
        return provider.get_market_quotes(symbols, as_of_time)

    return mcp


def main() -> None:
    create_quote_mcp_server().run(transport="stdio")


if __name__ == "__main__":
    main()
