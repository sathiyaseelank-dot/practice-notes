# Local Agent-Tools Bridge

A minimal, zero-dependency (Python standard library only) localhost bridge that lets a web chat AI execute shell commands and basic file actions on your machine — turning a web chat AI into a tool-using agent.

> **Previous repo contents**: The original Practice Notes app (`app.py`, `static/`, `tests/`, `README.md`) was preserved intact in [`legacy_practice_notes/`](legacy_practice_notes/).

## Safety defaults

- **Loopback only**: Binds to `127.0.0.1` by default and refuses non-loopback hosts unless `allow_remote=True` is explicitly passed in code.
- **Local auth token**: All tool endpoints (`GET /tools`, `POST /execute`) require `Authorization: Bearer <token>` (or `X-Agent-Bridge-Token`). A random token is generated in `.agent-bridge/token` with mode `0600` (override with `AGENT_BRIDGE_TOKEN` or `--token`).
- **Command policy**:
  - `allowlist` (default): Only allowlisted command prefixes run, and shell chaining operators (`;`, `&&`, `||`, `|`, redirection, backticks, `$()`) are rejected.
  - `confirm`: Allowlisted commands run automatically; all other commands prompt interactively (`[y/N]`) in the terminal.
  - `deny`: Disables `shell_exec` completely while keeping file tools available.
- **Workspace confinement**: `file_read`, `file_write`, `file_list`, and `shell_exec`'s `cwd` are resolved and confined to `--workspace` (path traversal like `../` is blocked).
- **Audit log**: Every tool call, decision, and failed auth attempt is appended as JSONL to `.agent-bridge/audit.jsonl`.
- **No wildcard CORS**: Origins are only allowed when explicitly passed via `--allowed-origin`.

## Project structure

- `agent_bridge/policy.py` — token management, allowlist/confirm/deny policy, path confinement, JSONL audit logger.
- `agent_bridge/tools.py` — `shell_exec`, `file_read`, `file_write`, `file_list` tool implementations and schemas.
- `agent_bridge/server.py` — localhost-only `ThreadingHTTPServer` (`GET /health`, `GET /tools`, `POST /execute`).
- `agent_bridge/orca_loop.py` — Orca embedded browser + Orca terminal agent loop (no HTTP server or extension required).
- `agent_bridge/cli.py` — CLI (`serve`, `run`, `token`, `orca-loop`).
- `tests/test_bridge.py` — HTTP server / tools / policy `unittest` suite.
- `tests/test_orca_loop.py` — Orca loop parser, dedup, policy, truncation, and mocked CLI `unittest` suite.
- `legacy_practice_notes/` — original Practice Notes files (kept safe, not deleted).

## Quick start

### 1. Run tests

```bash
python3 -m unittest discover -s tests
```

### 2. Start the local bridge server

```bash
python3 -m agent_bridge.cli serve --workspace . --port 8765 --mode allowlist
```

It prints the listening URL, workspace path, audit log path, and local bearer token.

To prompt before non-allowlisted commands instead of rejecting them:

```bash
python3 -m agent_bridge.cli serve --workspace . --port 8765 --mode confirm
```

### 3. Run a single tool call via CLI (no server needed)

```bash
python3 -m agent_bridge.cli run '{"tool":"file_list","args":{"path":"."}}'
```

Or pipe a pasted JSON tool call from stdin:

```bash
pbpaste | python3 -m agent_bridge.cli run
```

## Connecting a web chat AI

### Option A: Pasteable tool-call loop (simplest, no extension needed)

Paste this system prompt into your web chat AI:

```text
You have access to a local tool runner via JSON blocks.
When you need to inspect or edit files or run a command, output ONLY a JSON block:
{"tool": "<name>", "args": { ... }}

Available tools:
- shell_exec: {"command": "string", "cwd": "optional relative path", "timeout_s": 15}
- file_read: {"path": "relative path"}
- file_write: {"path": "relative path", "content": "string"}
- file_list: {"path": "relative path (default '.')"}

Wait for the JSON tool result before continuing.
```

Then run each JSON block locally with:

```bash
echo '{"tool":"shell_exec","args":{"command":"git status"}}' | python3 -m agent_bridge.cli run
```

and paste the JSON output back into the chat.

### Option B: HTTP call (from a browser extension or userscript)

Start the server with the exact origin you want to permit (e.g. for a browser extension or specific chat site):

```bash
python3 -m agent_bridge.cli serve --port 8765 --allowed-origin https://chat.example.com
```

Example request:

```bash
TOKEN=$(python3 -m agent_bridge.cli token)
curl -s http://127.0.0.1:8765/execute \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"tool":"file_list","args":{"path":"."}}'
```

A minimal userscript/extension background script can call `fetch("http://127.0.0.1:8765/execute", { method: "POST", headers: { "Authorization": "Bearer " + TOKEN, "Content-Type": "application/json" }, body: JSON.stringify(toolCall) })`. (A browser extension background script is generally preferable to a page userscript because it avoids mixed-content/CSP restrictions on HTTPS chat sites.)

### Option C: Orca embedded browser + terminal loop (no HTTP server or extension)

Uses Orca's built-in CLI (`orca tab list`, `orca eval`, `orca fill --value-stdin`, `orca keypress`/`orca click`, `orca terminal list/send/read`) to connect a web chat open in an Orca browser tab directly to an Orca terminal (with automatic fallback to `tools.py`).

1. **List your Orca browser tab and terminal handles:**

```bash
orca tab list --json
orca terminal list --json
```

2. **Paste this system prompt into the web chat AI:**

````text
You have access to a local tool runner connected to this chat.
When you need to inspect files, edit files, or run a command, output ONLY a fenced `tool_call` block containing valid JSON:

```tool_call
{"tool": "<name>", "args": { ... }}
```

Available tools:
- shell_exec: {"command": "string", "cwd": "optional relative path", "timeout_s": 15}
- file_read: {"path": "relative path"}
- file_write: {"path": "relative path", "content": "string"}
- file_list: {"path": "relative path (default '.')"}

Wait for the `tool_result` block before continuing. Do not include multiple `tool_call` blocks in one message.
````

3. **Start the loop:**

```bash
python3 -m agent_bridge.cli orca-loop \
  --workspace . \
  --mode allowlist \
  --page <browserPageId> \
  --terminal <terminalHandle> \
  --max-steps 20
```

Useful flags:
- `--transport auto|terminal|local` (`auto` tries the Orca terminal and falls back to `tools.py`).
- `--message-selector` / `--input-selector` / `--submit-selector` to match your chat site's DOM.
- `--dry-run` to parse and log without executing or sending replies.
- `--once` to execute a single poll/execute cycle and exit.
- Press `Ctrl+C` at any time for a clean stop.

All tool calls (including blocked/denied attempts) are appended to `.agent-bridge/audit.jsonl`.
