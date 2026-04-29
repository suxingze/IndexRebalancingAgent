from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path

import pytest

from app.adapters.llm import (
    FallbackIntentParser,
    OpenAICompatibleChatProvider,
    OpenAICompatibleIntentParser,
    RegexIntentParser,
    build_intent_parser,
)
from app.adapters.market_data import (
    ExternalMCPToolClient,
    HybridMarketDataProvider,
    build_external_mcp_client_from_env,
    build_market_data_provider,
)
from app.adapters.mock_data import MockMarketDataProvider
from app.agent.orchestrator import AgentOrchestrator
from app.audit.logger import AuditLogger
from app.config import load_env_file
from app.main import build_tool_registry
from app.mcp_tools.client import MCPStdioToolRegistry
from app.mcp_tools.tools import MCPToolRegistry
from app.schemas.models import TaskStatus


def build_orchestrator(tmp_path: Path) -> AgentOrchestrator:
    return AgentOrchestrator(
        intent_parser=RegexIntentParser(),
        tools=MCPToolRegistry(MockMarketDataProvider()),
        audit_logger=AuditLogger(tmp_path),
    )


def test_instruction_parsing_extracts_index_and_constraints() -> None:
    request = RegexIntentParser().parse(
        "对齐沪深300权重，并限制单票敞口不超过 8%，最小交易单位 200",
        "PORT001",
        "2026-04-06",
    )
    assert request.index_id == "CSI300"
    assert request.constraints.max_single_name_exposure == Decimal("0.08")
    assert request.constraints.min_lot_size == 200


def test_instruction_parsing_supports_spaced_index_and_full_width_percent() -> None:
    request = RegexIntentParser().parse(
        "对齐沪深 300 权重，并限制单票敞口不超过 7％",
        "PORT001",
        "2026-04-06",
    )
    assert request.index_id == "CSI300"
    assert request.constraints.max_single_name_exposure == Decimal("0.07")


def test_llm_parser_reads_structured_json_response() -> None:
    def fake_http_post(url, headers, payload, timeout_seconds):
        assert payload["model"] == "gpt-test"
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "index_id": "CSI300",
                                "max_single_name_exposure": 0.07,
                                "max_order_value": 500000,
                                "min_lot_size": 200,
                            }
                        )
                    }
                }
            ]
        }

    parser = OpenAICompatibleIntentParser(
        provider=OpenAICompatibleChatProvider(
            model="gpt-test",
            api_key="dummy",
            base_url="https://example.com/v1",
            http_post=fake_http_post,
        ),
    )
    request = parser.parse("对齐沪深300权重", "PORT001", "2026-04-06")
    assert request.index_id == "CSI300"
    assert request.constraints.max_single_name_exposure == Decimal("0.07")
    assert request.constraints.max_order_value == Decimal("500000")
    assert request.constraints.min_lot_size == 200
    assert parser.last_parse_metadata["parser"] == "openai_compatible_llm_parser"


def test_fallback_parser_uses_rules_when_llm_fails() -> None:
    class BrokenParser:
        def parse(self, instruction: str, portfolio_id: str, as_of_date: str):
            raise RuntimeError("network failed")

    parser = FallbackIntentParser(primary=BrokenParser(), fallback=RegexIntentParser())
    request = parser.parse("对齐中证500权重，并限制单票敞口不超过 8%", "PORT001", "2026-04-06")
    assert request.index_id == "CSI500"


def test_build_intent_parser_defaults_to_rule_without_env(monkeypatch) -> None:
    monkeypatch.delenv("AGENT_LLM_MODE", raising=False)
    monkeypatch.delenv("AGENT_LLM_API_KEY", raising=False)
    monkeypatch.delenv("AGENT_LLM_MODEL", raising=False)
    parser = build_intent_parser()
    assert isinstance(parser, RegexIntentParser)


def test_load_env_file_sets_defaults(tmp_path: Path, monkeypatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "AGENT_DEFAULT_PORTFOLIO=PORT001\n"
        "AGENT_DEFAULT_DATE=2026-04-06\n"
        "AGENT_LLM_MODE=rule\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("AGENT_DEFAULT_PORTFOLIO", raising=False)
    monkeypatch.delenv("AGENT_DEFAULT_DATE", raising=False)
    load_env_file(env_file)
    assert os.environ["AGENT_DEFAULT_PORTFOLIO"] == "PORT001"
    assert os.environ["AGENT_DEFAULT_DATE"] == "2026-04-06"


def test_build_market_data_provider_defaults_to_mock(monkeypatch) -> None:
    monkeypatch.delenv("AGENT_QUOTE_SOURCE", raising=False)
    monkeypatch.delenv("AGENT_POSITION_SOURCE", raising=False)
    provider = build_market_data_provider()
    assert isinstance(provider, HybridMarketDataProvider)
    assert isinstance(provider.position_provider, MockMarketDataProvider)
    assert isinstance(provider.quote_provider, MockMarketDataProvider)


def test_build_tool_registry_defaults_to_local(monkeypatch) -> None:
    monkeypatch.delenv("AGENT_TOOL_TRANSPORT", raising=False)
    monkeypatch.delenv("AGENT_QUOTE_SOURCE", raising=False)
    monkeypatch.delenv("AGENT_POSITION_SOURCE", raising=False)
    registry = build_tool_registry()
    assert isinstance(registry, MCPToolRegistry)


def test_build_tool_registry_supports_mcp_transport(monkeypatch) -> None:
    monkeypatch.setenv("AGENT_TOOL_TRANSPORT", "mcp")
    monkeypatch.setenv("AGENT_MCP_COMMAND", "python")
    monkeypatch.setenv("AGENT_MCP_ARGS", '["-m", "app.mcp_tools.server"]')
    monkeypatch.setenv("AGENT_MCP_CWD", "")
    registry = build_tool_registry()
    assert isinstance(registry, MCPStdioToolRegistry)
    assert registry.command == "python"
    assert registry.args == ["-m", "app.mcp_tools.server"]


def test_hybrid_market_data_provider_uses_external_quote_provider() -> None:
    class FakeQuoteProvider:
        def get_quotes(self, symbols: list[str], as_of_time: str):
            return MockMarketDataProvider().get_quotes(symbols, as_of_time)

    provider = HybridMarketDataProvider(
        base_provider=MockMarketDataProvider(),
        position_provider=MockMarketDataProvider(),
        quote_provider=FakeQuoteProvider(),
    )
    quotes = provider.get_quotes(["600519.SH"], "2026-04-06")
    assert quotes[0].symbol == "600519.SH"


def test_build_external_mcp_client_from_env(monkeypatch) -> None:
    monkeypatch.setenv("AGENT_EXTERNAL_MCP_COMMAND", "python")
    monkeypatch.setenv("AGENT_EXTERNAL_MCP_ARGS", '["-m", "app.quote_mcp.server"]')
    monkeypatch.setenv("AGENT_EXTERNAL_MCP_CWD", "")
    client = build_external_mcp_client_from_env()
    assert isinstance(client, ExternalMCPToolClient)
    assert client.command == "python"
    assert client.args == ["-m", "app.quote_mcp.server"]


def test_full_workflow_generates_reports_and_tickets(tmp_path: Path) -> None:
    result = build_orchestrator(tmp_path).run(
        instruction="对齐沪深300权重，并限制单票敞口不超过 8%",
        portfolio_id="PORT001",
        as_of_date="2026-04-06",
    )
    assert result.status == TaskStatus.success
    assert result.success is True
    assert result.reconciliation_report_path is not None
    assert result.order_tickets_path is not None
    assert Path(result.reconciliation_report_path).exists()
    assert Path(result.order_tickets_path).exists()
    assert any(ticket.symbol == "000333.SZ" and ticket.side.value == "BUY" for ticket in result.tickets)
    audit = json.loads(Path(result.audit_log_path).read_text(encoding="utf-8"))
    assert audit["parse_metadata"]["parser"] == "regex_rule_parser"
    assert any(tool_call["tool"] == "propose_orders" for tool_call in audit["tool_calls"])
    assert not any(tool_call["tool"] == "generate_proposed_orders" for tool_call in audit["tool_calls"])


def test_non_tradable_security_is_blocked_and_logged(tmp_path: Path) -> None:
    result = build_orchestrator(tmp_path).run(
        instruction="对齐中证500权重，并限制单票敞口不超过 8%",
        portfolio_id="PORT001",
        as_of_date="2026-04-06",
    )
    assert result.status == TaskStatus.success
    assert any("blocked" in warning.lower() for warning in result.warnings)
    report = json.loads(Path(result.reconciliation_report_path).read_text(encoding="utf-8"))
    assert any(item["symbol"] == "002475.SZ" for item in report["blocked_orders"])


def test_missing_portfolio_returns_failed_result_with_audit_log(tmp_path: Path) -> None:
    result = build_orchestrator(tmp_path).run(
        instruction="对齐沪深300权重，并限制单票敞口不超过 8%",
        portfolio_id="UNKNOWN",
        as_of_date="2026-04-06",
    )
    assert result.status == TaskStatus.failed
    assert result.audit_log_path is not None
    assert Path(result.audit_log_path).exists()


def test_create_mcp_server_registers_tools() -> None:
    from app.mcp_tools.server import create_mcp_server

    server = create_mcp_server()
    assert server is not None


def test_create_quote_mcp_server_registers_tools() -> None:
    from app.quote_mcp.server import create_quote_mcp_server

    server = create_quote_mcp_server()
    assert server is not None


def test_create_position_mcp_server_registers_tools() -> None:
    from app.position_mcp.server import create_position_mcp_server

    server = create_position_mcp_server()
    assert server is not None


def test_file_position_provider_reads_csv_snapshot(tmp_path: Path) -> None:
    from app.position_mcp.server import FilePositionProvider

    snapshot = tmp_path / "positions.csv"
    snapshot.write_text(
        "portfolio_id,as_of_date,symbol,quantity,market_value,weight\n"
        "PORT001,2026-04-06,600519.SH,500,850000,0.17\n",
        encoding="utf-8",
    )
    provider = FilePositionProvider(snapshot)
    response = provider.get_portfolio_positions("PORT001", "2026-04-06")
    assert response.status == "success"
    assert response.data[0]["symbol"] == "600519.SH"


def test_yahoo_quote_symbol_mapping() -> None:
    from app.quote_mcp.server import YahooFinanceQuoteProvider

    assert YahooFinanceQuoteProvider._to_yahoo_symbol("600519.SH") == "600519.SS"
    assert YahooFinanceQuoteProvider._to_yahoo_symbol("000858.SZ") == "000858.SZ"


def test_yahoo_quote_response_mapping() -> None:
    from app.quote_mcp.server import YahooFinanceQuoteProvider

    payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "regularMarketPrice": 1700.5,
                        "marketState": "REGULAR",
                    }
                }
            ]
        }
    }
    quote = YahooFinanceQuoteProvider._to_quote_snapshot("600519.SH", payload)
    assert quote.symbol == "600519.SH"
    assert quote.price == Decimal("1700.5")
    assert quote.lot_size == 100


def test_revalue_positions_uses_live_quotes_for_market_value_and_weight() -> None:
    from app.domain.engine import revalue_positions
    from app.schemas.models import PositionSnapshot, QuoteSnapshot

    positions = [
        PositionSnapshot(symbol="AAA.SH", quantity=100, market_value=Decimal("999"), weight=Decimal("0.9")),
        PositionSnapshot(symbol="BBB.SZ", quantity=200, market_value=Decimal("111"), weight=Decimal("0.1")),
    ]
    quotes = [
        QuoteSnapshot(symbol="AAA.SH", price=Decimal("10"), tradable=True, lot_size=100),
        QuoteSnapshot(symbol="BBB.SZ", price=Decimal("20"), tradable=True, lot_size=100),
    ]

    revalued = revalue_positions(positions, quotes)
    assert revalued[0].market_value == Decimal("1000.00")
    assert revalued[1].market_value == Decimal("4000.00")
    assert revalued[0].weight == Decimal("0.200000")
    assert revalued[1].weight == Decimal("0.800000")
