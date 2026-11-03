# 🚀 RAG AI Service

This project is licensed under the MIT License.

## Week 2 MCP tool contracts (T2.3)

`app/mcp/` contains an **in-process registry**, four asynchronous stub handlers,
Pydantic input/output models and JSON Schema export. It does not start a real
MCP transport server (stdio/HTTP/SSE), query PostgreSQL or call Backend APIs.
All troubleshooting, citations and warranty clauses are **synthetic demo data**,
not grounded customer guidance. Do not bind these stubs to the customer Agent.

| Tool | Input | Output |
| --- | --- | --- |
| `search_user_manuals` | `query`, optional `product_model`, `doc_type="manual"`, `top_k=5` (1–20) | List of manual excerpts with file, page, section and score |
| `lookup_error_code` | `error_code`, optional `product_model`, optional `symptom_description` | Cause, steps, safety notes and source |
| `check_warranty_policy` | `product_model`, `query` | List of warranty excerpts with file and page |
| `create_support_ticket` | `conversation_id`, `product_model`, optional `error_code`, `issue_description`, `steps_already_tried` | Demo `ticket_id`, `status="open"`; no ticket is persisted |

Run from `ai-service/`:

```bash
pytest tests/test_mcp_tools.py -v
python -c "import json; from app.mcp.server import get_mcp_tool_schemas; print(json.dumps(get_mcp_tool_schemas(), indent=2, ensure_ascii=False))"
```

The generated handoff artifact is `docs/mcp/tool-schemas.json`. Regenerate it
from `ai-service/` after changing contracts (writes UTF-8 independently of shell
redirection encoding):

```bash
python -c "import json; from pathlib import Path; from app.mcp.server import get_mcp_tool_schemas; Path('../docs/mcp/tool-schemas.json').write_text(json.dumps(get_mcp_tool_schemas(), indent=2, ensure_ascii=False) + '\n', encoding='utf-8')"
```

`input_schema` / `output_schema` are internal descriptors, not the MCP wire
format. A future MCP adapter must map these to its SDK format (including output
wrapping if required for array results). Schema export is for documentation; the
complete list is **not** an autonomous Agent's executable allowlist.

### Dispatch and ticket confirmation

`await call_mcp_tool(name, arguments)` validates input, executes a handler,
validates its output and serializes to JSON-compatible dictionaries/lists.
Unknown names raise `KeyError`; invalid input/output raises Pydantic
`ValidationError`.

Ticket dispatch raises `PermissionError` unless the **trusted caller** passes
`user_confirmed=True` as a keyword argument. Putting that flag inside tool
arguments cannot grant confirmation. This flag is not authentication: future
Backend code must authenticate the user and verify their UI confirmation before
setting it. Direct stub calls are only for tests/trusted code; they have no real
side effects and must not be exposed directly to the Agent.

The Agent only returns `suggested_action: "create_ticket"`. The customer confirms
on the UI, then Backend handles the request. This task deliberately does not
change Agent bindings, add HTTP routes, or implement real ticket creation.
