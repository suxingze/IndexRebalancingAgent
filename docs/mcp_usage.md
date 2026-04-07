# MCP Usage

## What Exists

The tool layer is exposed as a real MCP server in [app/mcp_tools/server.py](/e:/Study/app/mcp_tools/server.py).
There is also a standalone quote MCP server in [app/quote_mcp/server.py](/e:/Study/app/quote_mcp/server.py).
There is also a standalone position MCP server in [app/position_mcp/server.py](/e:/Study/app/position_mcp/server.py).

Start it with:

```bash
python -m app.mcp_tools.server
```

or:

```bash
run-mcp-server
```

Start the standalone quote MCP server:

```bash
python -m app.quote_mcp.server
```

or:

```bash
run-quote-mcp-server
```

Start the standalone position MCP server:

```bash
python -m app.position_mcp.server
```

or:

```bash
run-position-mcp-server
```

The standalone position MCP server supports two position sources:

- `POSITION_MCP_SOURCE=file`: load snapshots from a CSV or JSON file
- `POSITION_MCP_SOURCE=static`: return built-in demo positions

Default example file:

- [portfolio_positions.csv](/e:/Study/data/portfolio_positions.csv)

The standalone quote MCP server supports two quote sources via environment variables:

- `QUOTE_MCP_SOURCE=yahoo_http`: fetch delayed quotes from Yahoo Finance over HTTP
- `QUOTE_MCP_SOURCE=static`: return built-in mock quotes

Example:

```bash
$env:QUOTE_MCP_SOURCE="yahoo_http"
python -m app.quote_mcp.server
```

For A-share symbols, the server maps `.SH -> .SS` for Yahoo Finance and uses a default `lot_size=100`.

## Diagnostic Client

A standalone MCP client example is available at [scripts/test_mcp_client.py](/e:/Study/scripts/test_mcp_client.py).

List tools:

```bash
python scripts/test_mcp_client.py list-tools
```

List tools from the quote MCP server:

```bash
python scripts/test_mcp_client.py --server-module app.quote_mcp.server list-tools
```

List tools from the position MCP server:

```bash
python scripts/test_mcp_client.py --server-module app.position_mcp.server list-tools
```

List tools with input schema:

```bash
python scripts/test_mcp_client.py list-tools --show-schema
```

Call the default example tool:

```bash
python scripts/test_mcp_client.py call-tool
```

Call the quote MCP server:

```bash
python scripts/test_mcp_client.py --server-module app.quote_mcp.server call-tool --tool get_market_quotes --arguments "{\"symbols\": [\"600519.SH\", \"000858.SZ\"], \"as_of_time\": \"2026-04-06\"}"
```

Call the position MCP server:

```bash
python scripts/test_mcp_client.py --server-module app.position_mcp.server call-tool --tool get_portfolio_positions --arguments "{\"portfolio_id\": \"PORT001\", \"as_of_date\": \"2026-04-06\"}"
```

Call another tool:

```bash
python scripts/test_mcp_client.py call-tool --tool get_market_quotes --arguments "{\"symbols\": [\"600519.SH\", \"000858.SZ\"], \"as_of_time\": \"2026-04-06\"}"
```

## Important Note For This Environment

In the current Windows sandbox used during development, `mcp` stdio client process creation can fail with `PermissionError: [WinError 5] Access is denied`.

That means:

- The MCP server implementation itself is valid.
- The standalone client example is the correct way to connect.
- Running the client may require a normal local terminal outside the restricted sandbox.
