# Feature 2 — Live Test Tracker

Live CLI verification run against `/home/inkyank-01/practice-notes` on **2026-12-29** using `python3 -m agent_bridge.cli run --workspace . --mode allowlist ...`.

| # | Tool / Check | Status | Result summary |
|---:|---|---|---|
| 1 | `file_read` (`start_line`/`end_line`) | [x] Pass | Read `.agents.md` lines `1..3` of `6`, `truncated: false` |
| 2 | `file_search` | [x] Pass | Matched `FS_TOOL_HANDLERS` (`3` hits in `agent_bridge/tools.py` and `tools_fs.py`) |
| 3 | `file_find` | [x] Pass | Returned all `10` sorted `.md` files in `docs/feature-2` (`max_depth: 1`) |
| 4 | `git_info` (`status`) | [x] Pass | Returned branch and modified/untracked list (`exit_code: 0`) |
| 5 | `git_info` (`log`) | [x] Pass | Returned latest `3` commits (`7852e2e`, `2f3272a`, `aca870f`) |
| 6 | `batch_exec` | [x] Pass | Executed `file_list` + `git_info` (`log`) in one call, both `ok: true` |
| 7 | `file_mkdir` + `file_move` | [x] Pass | Created `.agent-bridge/_live_tmp`, moved `a.txt` → `b.txt`, cleaned up |
| 8 | `run_tests` | [x] Pass | Ran `tests.test_tools_extra` (`Ran 7 tests in 0.535s`, `OK`) |
| 9 | `http_fetch` (external block) | [x] Pass | Blocked `https://example.com` with `permission_denied` |
| 10 | `http_fetch` (live loopback) | [x] Pass | `GET http://127.0.0.1:8765/health` → `200`, `{"ok": true, "mode": "full"}` |

## Full suite & plugin check
- [x] `python3 -m unittest discover -s tests -v` — `29` tests passed (`OK`)
- [x] `orca plugin validate orca-plugin --json` — `valid: true`, `errors: []`

## Re-run commands
```bash
python3 -m agent_bridge.cli run --workspace . --mode allowlist '{"tool":"file_read","args":{"path":".agents.md","start_line":1,"end_line":3}}'
python3 -m agent_bridge.cli run --workspace . --mode allowlist '{"tool":"file_search","args":{"pattern":"FS_TOOL_HANDLERS","glob":"*.py"}}'
python3 -m agent_bridge.cli run --workspace . --mode allowlist '{"tool":"file_find","args":{"pattern":"*.md","path":"docs/feature-2","max_depth":1}}'
python3 -m agent_bridge.cli run --workspace . --mode allowlist '{"tool":"git_info","args":{"action":"status"}}'
python3 -m agent_bridge.cli run --workspace . --mode allowlist '{"tool":"batch_exec","args":{"calls":[{"tool":"file_list","args":{"path":"docs/feature-2"}},{"tool":"git_info","args":{"action":"log","limit":1}}]}}'
python3 -m agent_bridge.cli run --workspace . --mode allowlist '{"tool":"run_tests","args":{"runner":"unittest","target":"tests.test_tools_extra"}}'
python3 -m agent_bridge.cli run --workspace . --mode allowlist '{"tool":"http_fetch","args":{"url":"http://127.0.0.1:8765/health"}}'
```
