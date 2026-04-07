from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from app.audit.logger import AuditLogger
from app.mcp_tools.tools import MCPToolRegistry
from app.schemas.models import (
    AgentRunResult,
    OrderTicket,
    PositionSnapshot,
    ProposedOrder,
    QuoteSnapshot,
    ReconciliationSummary,
    TargetPosition,
    TargetWeight,
    TaskAuditRecord,
    TaskStatus,
    ToolResponse,
    ValidationResult,
)


class AgentOrchestrator:
    def __init__(self, intent_parser, tools: MCPToolRegistry, audit_logger: AuditLogger) -> None:
        self.intent_parser = intent_parser
        self.tools = tools
        self.audit_logger = audit_logger

    def run(self, instruction: str, portfolio_id: str, as_of_date: str) -> AgentRunResult:
        request = self.intent_parser.parse(instruction, portfolio_id, as_of_date)
        audit_record = TaskAuditRecord(
            task_id=request.task_id,
            request=request,
            parse_metadata=getattr(self.intent_parser, "last_parse_metadata", {}),
            final_status=TaskStatus.failed,
        )
        task_dir = self.audit_logger.create_task_dir(request.task_id)

        try:
            positions = self._load_positions(request, audit_record)
            target_weights = self._load_index_weights(request, audit_record)
            symbols = sorted({item.symbol for item in positions} | {item.symbol for item in target_weights})
            quotes = self._load_quotes(symbols, request.as_of_date, audit_record)

            calc_response = self.tools.calculate_target_positions(
                current_positions=positions,
                target_weights=target_weights,
                quotes=quotes,
                constraints=request.constraints,
            )
            self._record_tool_call(audit_record, "calculate_target_positions", calc_response)
            nav = Decimal(calc_response.data["nav"])
            target_positions = [TargetPosition.model_validate(item) for item in calc_response.data["target_positions"]]

            proposed_response = self.tools.propose_orders(target_positions, quotes)
            self._record_tool_call(audit_record, "generate_proposed_orders", proposed_response)
            proposed_orders = [ProposedOrder.model_validate(item) for item in proposed_response.data]

            validation_response = self.tools.validate_trade_constraints(proposed_orders, quotes, request.constraints)
            self._record_tool_call(audit_record, "validate_trade_constraints", validation_response)
            validation_result = ValidationResult.model_validate(validation_response.data)

            summary_response = self.tools.build_summary(
                portfolio_id=request.portfolio_id,
                index_id=request.index_id,
                as_of_date=request.as_of_date,
                nav=nav,
                target_positions=target_positions,
                validation_result=validation_result,
            )
            self._record_tool_call(audit_record, "build_reconciliation_summary", summary_response)
            summary = ReconciliationSummary.model_validate(summary_response.data)

            ticket_response = self.tools.generate_order_tickets(request.portfolio_id, validation_result.accepted_orders)
            self._record_tool_call(audit_record, "generate_order_tickets", ticket_response)
            tickets = [OrderTicket.model_validate(item) for item in ticket_response.data]

            artifact_paths = self._write_artifacts(task_dir, summary, tickets, audit_record)
            audit_record.final_status = TaskStatus.success
            audit_record.artifact_paths = artifact_paths
            audit_log_path = self.audit_logger.write_json(task_dir, "audit_log.json", audit_record)

            return AgentRunResult(
                task_id=request.task_id,
                status=TaskStatus.success,
                reconciliation_report_path=artifact_paths["reconciliation_report_json"],
                order_tickets_path=artifact_paths["order_tickets_json"],
                audit_log_path=str(audit_log_path),
                summary=summary,
                tickets=tickets,
                warnings=summary.warnings,
            )
        except Exception as exc:
            audit_record.errors.append(str(exc))
            audit_record.final_status = TaskStatus.failed
            audit_log_path = self.audit_logger.write_json(task_dir, "audit_log.json", audit_record)
            return AgentRunResult(
                task_id=request.task_id,
                status=TaskStatus.failed,
                audit_log_path=str(audit_log_path),
                errors=[str(exc)],
            )

    def _load_positions(self, request, audit_record: TaskAuditRecord):
        response = self.tools.get_portfolio_positions(request.portfolio_id, request.as_of_date)
        self._record_tool_call(audit_record, "get_portfolio_positions", response)
        return [PositionSnapshot.model_validate(item) for item in response.data]

    def _load_index_weights(self, request, audit_record: TaskAuditRecord):
        response = self.tools.get_index_weights(request.index_id, request.as_of_date)
        self._record_tool_call(audit_record, "get_index_weights", response)
        return [TargetWeight.model_validate(item) for item in response.data]

    def _load_quotes(self, symbols: list[str], as_of_time: str, audit_record: TaskAuditRecord):
        response = self.tools.get_market_quotes(symbols, as_of_time)
        self._record_tool_call(audit_record, "get_market_quotes", response)
        return [QuoteSnapshot.model_validate(item) for item in response.data]

    def _record_tool_call(self, audit_record: TaskAuditRecord, tool_name: str, response: ToolResponse) -> None:
        audit_record.tool_calls.append(
            {
                "tool": tool_name,
                "status": response.status,
                "warnings": response.warnings,
                "errors": response.errors,
            }
        )
        audit_record.warnings.extend(response.warnings)
        audit_record.errors.extend(response.errors)

    def _write_artifacts(
        self,
        task_dir: Path,
        summary: ReconciliationSummary,
        tickets: list[OrderTicket],
        audit_record: TaskAuditRecord,
    ) -> dict[str, str]:
        report_json_path = self.audit_logger.write_json(task_dir, "reconciliation_report.json", summary)
        report_csv_path = self.audit_logger.write_csv(
            task_dir,
            "reconciliation_report.csv",
            [item.model_dump(mode="json") for item in summary.target_positions],
        )
        tickets_json_path = self.audit_logger.write_json(
            task_dir,
            "order_tickets.json",
            [ticket.model_dump(mode="json") for ticket in tickets],
        )
        tickets_csv_path = self.audit_logger.write_csv(
            task_dir,
            "order_tickets.csv",
            [ticket.model_dump(mode="json") for ticket in tickets],
        )
        audit_record.artifact_paths = {
            "reconciliation_report_json": str(report_json_path),
            "reconciliation_report_csv": str(report_csv_path),
            "order_tickets_json": str(tickets_json_path),
            "order_tickets_csv": str(tickets_csv_path),
        }
        return audit_record.artifact_paths
