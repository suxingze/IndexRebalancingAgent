# MCP-Powered Index Rebalancing Agent

A Python-based automated portfolio rebalancing agent for index reconstitution and day-to-day portfolio adjustment workflows. The project combines LLM-driven instruction parsing, MCP-based data services, real-time / near-real-time quote retrieval, target position calculation, constraint checks, and execution-ready order ticket generation.

## What It Does

- Parses natural-language rebalancing instructions into structured task requests.
- Retrieves portfolio positions and market quotes through configurable data providers.
- Supports standalone MCP services for position snapshots and market quotes.
- Revalues current holdings using live quote prices, then recomputes NAV and position weights.
- Calculates target values, target quantities, position deltas, and proposed orders.
- Validates trading constraints such as single-name exposure, lot size, tradability, and order value limits.
- Generates reconciliation reports and order tickets in JSON and CSV formats.
- Writes audit logs for task inputs, parser metadata, tool calls, warnings, errors, and output artifacts.

## Architecture

```text
CLI / Agent Entry
  -> LLM intent parser
  -> Agent orchestrator
  -> MCP-style tool registry
  -> Position provider / Quote provider
  -> Domain rebalancing engine
  -> Reconciliation report + order tickets + audit log
```

Key modules:

- `app/main.py`: CLI entry point.
- `app/adapters/llm.py`: LLM-compatible intent parser with rule-based fallback.
- `app/adapters/market_data.py`: Configurable market data provider layer.
- `app/domain/engine.py`: NAV revaluation, target position calculation, order proposal, and constraint checks.
- `app/mcp_tools/server.py`: Main MCP server exposing rebalancing tools.
- `app/quote_mcp/server.py`: Standalone quote MCP server backed by Yahoo HTTP quotes or static fallback.
- `app/position_mcp/server.py`: Standalone position MCP server backed by CSV/JSON snapshots or static fallback.
- `scripts/test_mcp_client.py`: Diagnostic MCP client for listing tools and calling individual tools.

## Data Sources

The main agent supports independent source selection for positions and quotes:

```env
AGENT_POSITION_SOURCE=mock | external_mcp
AGENT_QUOTE_SOURCE=mock | external_mcp
```

The CLI tool layer can run locally or call the main MCP server over stdio:

```env
AGENT_TOOL_TRANSPORT=local | mcp
AGENT_MCP_COMMAND=python
AGENT_MCP_ARGS=["-m", "app.mcp_tools.server"]
```

Current `.env` can point to the standalone services:

```env
AGENT_QUOTE_SOURCE=external_mcp
AGENT_EXTERNAL_MCP_COMMAND=python
AGENT_EXTERNAL_MCP_ARGS=["-m", "app.quote_mcp.server"]
AGENT_EXTERNAL_MCP_QUOTE_TOOL=get_market_quotes

AGENT_POSITION_SOURCE=external_mcp
AGENT_EXTERNAL_POSITION_MCP_COMMAND=python
AGENT_EXTERNAL_POSITION_MCP_ARGS=["-m", "app.position_mcp.server"]
AGENT_EXTERNAL_POSITION_MCP_TOOL=get_portfolio_positions
```

Position snapshots are loaded from:

```text
data/portfolio_positions.csv
```

Quote data can be configured with:

```env
QUOTE_MCP_SOURCE=yahoo_http | static
QUOTE_MCP_TIMEOUT_SECONDS=15
```

For A-share symbols, the quote server maps `.SH` to Yahoo's `.SS` suffix and uses `lot_size=100` as the default board-lot assumption.

## Quick Start

Install dependencies in editable mode:

```powershell
python -m pip install -e ".[dev]"
```

Run the main agent:

```powershell
python -m app.main --instruction "对齐沪深300权重，并限制单票敞口不超过 8%"
```

The CLI uses defaults from `.env` for portfolio, date, output directory, model mode, and data sources.

## MCP Servers

Start the main rebalancing MCP server:

```powershell
python -m app.mcp_tools.server
```

Start the quote MCP server:

```powershell
python -m app.quote_mcp.server
```

Start the position MCP server:

```powershell
python -m app.position_mcp.server
```

If installed via project scripts, equivalent commands are:

```powershell
run-mcp-server
run-quote-mcp-server
run-position-mcp-server
```

## MCP Diagnostics

List tools from the quote server:

```powershell
python scripts/test_mcp_client.py --server-module app.quote_mcp.server list-tools
```

Call the quote server:

```powershell
python scripts/test_mcp_client.py --server-module app.quote_mcp.server call-tool --tool get_market_quotes --arguments "{\"symbols\": [\"600519.SH\", \"000858.SZ\"], \"as_of_time\": \"2026-04-06\"}"
```

List tools from the position server:

```powershell
python scripts/test_mcp_client.py --server-module app.position_mcp.server list-tools
```

Call the position server:

```powershell
python scripts/test_mcp_client.py --server-module app.position_mcp.server call-tool --tool get_portfolio_positions --arguments "{\"portfolio_id\": \"PORT001\", \"as_of_date\": \"2026-04-06\"}"
```

## Outputs

Each successful run writes artifacts under `runs/<task_id>/`:

```text
reconciliation_report.json
reconciliation_report.csv
order_tickets.json
order_tickets.csv
audit_log.json
```

The reconciliation report includes current quantity, revalued current value, current weight, target weight, target value, target quantity, quantity delta, and trade value delta.

## Tests

Run the test suite:

```powershell
python -m pytest -q
```

The tests cover intent parsing, provider selection, MCP server construction, quote mapping, position snapshot loading, live-price revaluation, target position calculation, and order ticket generation.

## Notes

- The Yahoo quote integration is suitable for a development/demo workflow and may return delayed data.
- For production use, replace the quote provider with an approved market data API.
- Keep API keys in `.env` and do not commit sensitive credentials.
