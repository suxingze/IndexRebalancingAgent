from __future__ import annotations

from decimal import Decimal

from app.schemas.models import PositionSnapshot, QuoteSnapshot, TargetWeight


class MockMarketDataProvider:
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
        self._index_weights = {
            "CSI300": [
                TargetWeight(symbol="600519.SH", target_weight=Decimal("0.08")),
                TargetWeight(symbol="000858.SZ", target_weight=Decimal("0.05")),
                TargetWeight(symbol="601318.SH", target_weight=Decimal("0.06")),
                TargetWeight(symbol="600036.SH", target_weight=Decimal("0.07")),
                TargetWeight(symbol="300750.SZ", target_weight=Decimal("0.04")),
                TargetWeight(symbol="000333.SZ", target_weight=Decimal("0.05")),
            ],
            "CSI500": [
                TargetWeight(symbol="300750.SZ", target_weight=Decimal("0.06")),
                TargetWeight(symbol="002475.SZ", target_weight=Decimal("0.05")),
                TargetWeight(symbol="300122.SZ", target_weight=Decimal("0.03")),
            ],
        }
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

    def get_positions(self, portfolio_id: str, as_of_date: str) -> list[PositionSnapshot]:
        try:
            return self._positions[portfolio_id]
        except KeyError as exc:
            raise ValueError(f"No mock positions configured for portfolio {portfolio_id}.") from exc

    def get_index_weights(self, index_id: str, rebalance_date: str) -> list[TargetWeight]:
        try:
            return self._index_weights[index_id]
        except KeyError as exc:
            raise ValueError(f"No mock index weights configured for index {index_id}.") from exc

    def get_quotes(self, symbols: list[str], as_of_time: str) -> list[QuoteSnapshot]:
        quotes: list[QuoteSnapshot] = []
        missing: list[str] = []
        for symbol in symbols:
            quote = self._quotes.get(symbol)
            if quote is None:
                missing.append(symbol)
                continue
            quotes.append(quote)
        if missing:
            raise ValueError(f"Missing mock quotes for symbols: {', '.join(sorted(missing))}")
        return quotes
