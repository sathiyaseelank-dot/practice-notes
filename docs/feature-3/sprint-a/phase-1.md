# Sprint A — Phase 1: Sensitive File Protection & Secret Masking

- **Status:** Done

## Tasks
- [x] Add sensitive path matcher (`.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa`, `credentials.json`, `.agent-bridge/token`) in a small helper module (`agent_bridge/safety.py`).
- [x] Enforce sensitive path checks in file tools (`file_read`, `file_write`, `file_patch`, `file_delete`, `file_move`, `file_search`).
- [x] Add secret redactor masking API keys, bearer tokens, and `SECRET=...` / `API_KEY=...` / `TOKEN=...` values in `tool_result` outputs.
- [x] Add unit tests verifying sensitive file blocks and secret redaction.
