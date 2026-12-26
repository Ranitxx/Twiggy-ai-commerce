# Architecture
    Genie web app --> REST API (/genie, /cart, /orders) --+
                                                          +--> services.py + rules.py --> database
    Claude/Cursor --> MCP server (/mcp) ------------------+

- All safety rules live in `app/rules.py`, shared by REST and MCP.
- Restaurant descriptions are untrusted and never sent to the LLM.

## MCP
`app/mcp_server.py` registers the tools with typed inputs/outputs and serves them at `/mcp`.
`BearerAuth` resolves the token to a user once per request; tools never take a user id.
Tools only call `services.py`, so REST, MCP and Genie enforce the same rules.
Genie calls `services.py` directly (in-process), not through MCP.

Status: commerce API, MCP server, Genie agent, guardrails, eval runner, web UI and Docker setup.
