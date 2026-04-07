from __future__ import annotations

from decimal import Decimal, ROUND_FLOOR

from app.schemas.models import (
    ConstraintSpec,
    OrderTicket,
    PositionSnapshot,
    ProposedOrder,
    QuoteSnapshot,
    ReconciliationSummary,
    TargetPosition,
    TargetWeight,
    TradeSide,
    ValidationIssue,
    ValidationResult,
)


def calculate_nav(positions: list[PositionSnapshot]) -> Decimal:
    return sum((position.market_value for position in positions), start=Decimal("0"))


def revalue_positions(
    positions: list[PositionSnapshot],
    quotes: list[QuoteSnapshot],
) -> list[PositionSnapshot]:
    quote_by_symbol = {quote.symbol: quote for quote in quotes}
    revalued: list[PositionSnapshot] = []

    for position in positions:
        quote = quote_by_symbol.get(position.symbol)
        if quote is None:
            revalued.append(position)
            continue
        market_value = (quote.price * position.quantity).quantize(Decimal("0.01"))
        revalued.append(
            PositionSnapshot(
                symbol=position.symbol,
                quantity=position.quantity,
                market_value=market_value,
                weight=Decimal("0"),
            )
        )

    nav = calculate_nav(revalued)
    if nav == 0:
        return revalued

    return [
        PositionSnapshot(
            symbol=position.symbol,
            quantity=position.quantity,
            market_value=position.market_value,
            weight=(position.market_value / nav).quantize(Decimal("0.000001")),
        )
        for position in revalued
    ]


def calculate_target_positions(
    current_positions: list[PositionSnapshot],
    target_weights: list[TargetWeight],
    quotes: list[QuoteSnapshot],
    constraints: ConstraintSpec,
) -> tuple[Decimal, list[TargetPosition]]:
    current_positions = revalue_positions(current_positions, quotes)
    nav = calculate_nav(current_positions)
    current_by_symbol = {position.symbol: position for position in current_positions}
    quote_by_symbol = {quote.symbol: quote for quote in quotes}

    target_positions: list[TargetPosition] = []
    for target in target_weights:
        quote = quote_by_symbol[target.symbol]
        current = current_by_symbol.get(
            target.symbol,
            PositionSnapshot(symbol=target.symbol, quantity=0, market_value=Decimal("0"), weight=Decimal("0")),
        )
        capped_weight = min(target.target_weight, constraints.max_single_name_exposure)
        target_value = (nav * capped_weight).quantize(Decimal("0.01"))
        raw_target_qty = (target_value / quote.price).quantize(Decimal("1"), rounding=ROUND_FLOOR)
        lot_size = max(quote.lot_size, constraints.min_lot_size)
        target_quantity = int(raw_target_qty // lot_size * lot_size)
        current_value = current.market_value
        target_positions.append(
            TargetPosition(
                symbol=target.symbol,
                current_quantity=current.quantity,
                current_weight=current.weight,
                target_weight=capped_weight,
                target_value=target_value,
                current_value=current_value,
                target_quantity=target_quantity,
                quantity_delta=target_quantity - current.quantity,
                trade_value_delta=(target_value - current_value).quantize(Decimal("0.01")),
            )
        )
    return nav, target_positions


def generate_proposed_orders(
    target_positions: list[TargetPosition],
    quotes: list[QuoteSnapshot],
) -> list[ProposedOrder]:
    quote_by_symbol = {quote.symbol: quote for quote in quotes}
    proposed_orders: list[ProposedOrder] = []
    for target in target_positions:
        if target.quantity_delta == 0:
            continue
        side = TradeSide.buy if target.quantity_delta > 0 else TradeSide.sell
        quantity = abs(target.quantity_delta)
        price = quote_by_symbol[target.symbol].price
        proposed_orders.append(
            ProposedOrder(
                symbol=target.symbol,
                side=side,
                quantity=quantity,
                price=price,
                estimated_value=(price * quantity).quantize(Decimal("0.01")),
                reason="rebalance_to_target_weight",
            )
        )
    return proposed_orders


def validate_trade_constraints(
    proposed_orders: list[ProposedOrder],
    quotes: list[QuoteSnapshot],
    constraints: ConstraintSpec,
) -> ValidationResult:
    quote_by_symbol = {quote.symbol: quote for quote in quotes}
    accepted_orders: list[ProposedOrder] = []
    issues: list[ValidationIssue] = []
    warnings: list[str] = []

    for order in proposed_orders:
        quote = quote_by_symbol[order.symbol]
        if not quote.tradable and not constraints.allow_suspended:
            issues.append(
                ValidationIssue(
                    symbol=order.symbol,
                    severity="error",
                    message="Security is not tradable.",
                )
            )
            continue
        if order.quantity % max(quote.lot_size, constraints.min_lot_size) != 0:
            issues.append(
                ValidationIssue(
                    symbol=order.symbol,
                    severity="error",
                    message="Order quantity does not satisfy lot size requirement.",
                )
            )
            continue
        if constraints.max_order_value is not None and order.estimated_value > constraints.max_order_value:
            issues.append(
                ValidationIssue(
                    symbol=order.symbol,
                    severity="error",
                    message="Order value exceeds configured threshold.",
                )
            )
            continue
        accepted_orders.append(order)

    if issues:
        warnings.append("Some proposed orders were blocked by trading constraints.")

    return ValidationResult(
        proposed_orders=proposed_orders,
        accepted_orders=accepted_orders,
        issues=issues,
        warnings=warnings,
        blocked=any(issue.severity == "error" for issue in issues),
    )


def generate_order_tickets(
    portfolio_id: str,
    accepted_orders: list[ProposedOrder],
) -> list[OrderTicket]:
    tickets: list[OrderTicket] = []
    for order in accepted_orders:
        tickets.append(
            OrderTicket(
                portfolio_id=portfolio_id,
                symbol=order.symbol,
                side=order.side,
                quantity=order.quantity,
                limit_price=order.price,
                estimated_value=order.estimated_value,
                notes="Generated by agent; manual approval required.",
            )
        )
    return tickets


def build_reconciliation_summary(
    portfolio_id: str,
    index_id: str,
    as_of_date: str,
    nav: Decimal,
    target_positions: list[TargetPosition],
    validation_result: ValidationResult,
) -> ReconciliationSummary:
    return ReconciliationSummary(
        portfolio_id=portfolio_id,
        index_id=index_id,
        as_of_date=as_of_date,
        nav=nav,
        target_positions=target_positions,
        accepted_orders=validation_result.accepted_orders,
        blocked_orders=validation_result.issues,
        warnings=validation_result.warnings,
    )
