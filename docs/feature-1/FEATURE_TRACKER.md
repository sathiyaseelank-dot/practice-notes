# Feature Tracker

Tracking planned enhancements for **Agent Bridge** and its **Orca plugin** (`orca-plugin/`).

## Features

- [x] **1. Auto-cleanup / PID tracking (single-instance guard)**
  - Saves active `serve` and `orca-loop` PIDs in `.agent-bridge/` and terminates stale processes before starting new ones.

- [x] **2. Live Audit Log viewer in the Orca panel**
  - Displays recent entries from `.agent-bridge/audit.jsonl` (tool/event, `OK`/`ERR`, source) with a **Refresh Log** button.

- [x] **3. One-click "System Prompt" button**
  - Displays the pasteable `tool_call` system prompt (including `file_patch` and `file_delete`) directly in the panel.

- [x] **4. More file tools (`file_delete`, `file_patch`)**
  - Added workspace-confined `file_patch` (exact search/replace) and `file_delete` to `agent_bridge/tools.py`.

- [x] **5. Multi-site profiles (Gemini, ChatGPT, Claude)**
  - Added selector presets for `gemini`, `chatgpt`, and `claude` with a **Site** toggle button in the panel.

- [x] **6. In-panel settings persistence**
  - Persists selected site profile and bridge config (`workspace`, `port`, `mode`) across panel reloads via Orca storage and keyed atoms.
