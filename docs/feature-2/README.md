# Feature Tracker

Planned tools and improvements for `agent_bridge` (pure Python stdlib, keeping every source file under 250 lines).

| # | Feature | Priority | Status | Spec |
|---:|---|---|---|---|
| 1 | `file_search` | High | Planned | [file-search.md](./file-search.md) |
| 2 | `file_find` | High | Planned | [file-find.md](./file-find.md) |
| 3 | `file_read_range` | High | Planned | [file-read-range.md](./file-read-range.md) |
| 4 | `git_info` | High | Planned | [git-info.md](./git-info.md) |
| 5 | `batch_exec` | Medium | Planned | [batch-exec.md](./batch-exec.md) |
| 6 | `http_fetch` | Medium | Planned | [http-fetch.md](./http-fetch.md) |
| 7 | `file_move` / `file_mkdir` | Medium | Planned | [file-move-mkdir.md](./file-move-mkdir.md) |
| 8 | `run_tests` | Medium | Planned | [run-tests.md](./run-tests.md) |

## Implementation checklist per feature
- [ ] Add handler in `agent_bridge/tools.py` (or a sibling module if approaching 250 lines)
- [ ] Add schema entry in `agent_bridge/tool_schemas.py`
- [ ] Update `START_PROMPT` / `SYSTEM_PROMPT` in `orca-plugin/src/worker-helpers.ts`
- [ ] Add unit tests under `tests/`
- [ ] Run `python3 -m unittest discover -s tests` and `orca plugin validate orca-plugin --json`
