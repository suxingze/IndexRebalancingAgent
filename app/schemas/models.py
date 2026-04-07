from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, computed_field


class TaskStatus(str, Enum):
    success = "success"
    failed = "failed"


class TradeSide(str, Enum):
    buy = "BUY"
    sell = "SELL"


class ToolResponse(BaseModel):
    status: str = "success"
    data: Any
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class ConstraintSpec(BaseModel):
    max_single_name_exposure: Decimal = Decimal("0.08")
    max_order_value: Decimal | None = None
    min_lot_size: int = 100
    allow_suspended: bool = False


class TaskRequest(BaseModel):
    task_id: str = Field(default_factory=lambda: str(uuid4()))
    portfolio_id: str
    as_of_date: str
    instruction: str
    index_id: str
    output_format: str = "json_csv"
    constraints: ConstraintSpec = Field(default_factory=ConstraintSpec)


class PositionSnapshot(BaseModel):
    symbol: str
    quantity: int
    market_value: Decimal
    weight: Decimal


class QuoteSnapshot(BaseModel):
    symbol: str
    price: Decimal
    tradable: bool = True
    lot_size: int = 100


class TargetWeight(BaseModel):
    symbol: str
    target_weight: Decimal


class TargetPosition(BaseModel):
    symbol: str
    current_quantity: int
    current_weight: Decimal
    target_weight: Decimal
    target_value: Decimal
    current_value: Decimal
    target_quantity: int
    quantity_delta: int
    trade_value_delta: Decimal


class ProposedOrder(BaseModel):
    symbol: str
    side: TradeSide
    quantity: int
    price: Decimal
    estimated_value: Decimal
    reason: str


class ValidationIssue(BaseModel):
    symbol: str
    severity: str
    message: str


class ValidationResult(BaseModel):
    proposed_orders: list[ProposedOrder]
    accepted_orders: list[ProposedOrder]
    issues: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    blocked: bool = False


class OrderTicket(BaseModel):
    ticket_id: str = Field(default_factory=lambda: str(uuid4()))
    portfolio_id: str
    symbol: str
    side: TradeSide
    quantity: int
    limit_price: Decimal
    estimated_value: Decimal
    strategy_tag: str = "INDEX_REBALANCE_AGENT"
    notes: str


class ReconciliationSummary(BaseModel):
    portfolio_id: str
    index_id: str
    as_of_date: str
    nav: Decimal
    target_positions: list[TargetPosition]
    accepted_orders: list[ProposedOrder]
    blocked_orders: list[ValidationIssue]
    warnings: list[str]


class TaskAuditRecord(BaseModel):
    task_id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    request: TaskRequest
    parse_metadata: dict[str, Any] = Field(default_factory=dict)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    final_status: TaskStatus
    artifact_paths: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class AgentRunResult(BaseModel):
    task_id: str
    status: TaskStatus
    reconciliation_report_path: str | None = None
    order_tickets_path: str | None = None
    audit_log_path: str | None = None
    summary: ReconciliationSummary | None = None
    tickets: list[OrderTicket] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)

    @computed_field
    @property
    def success(self) -> bool:
        return self.status == TaskStatus.success
