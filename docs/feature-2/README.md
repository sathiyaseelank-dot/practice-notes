# Feature Tracker

Planned tools and improvements for `agent_bridge` (pure Python stdlib, keeping every source file under 250 lines).

| # | Feature | Priority | Status | Spec |
|---:|---|---|---|---|
| 1 | `file_search` | High | Done | [file-search.md](./file-search.md) |
| 2 | `file_find` | High | Done | [file-find.md](./file-find.md) |
| 3 | `file_read_range` | High | Done | [file-read-range.md](./file-read-range.md) |
| 4 | `git_info` | High | Done | [git-info.md](./git-info.md) |
| 5 | `batch_exec` | Medium | Done | [batch-exec.md](./batch-exec.md) |
| 6 | `http_fetch` | Medium | Done | [http-fetch.md](./http-fetch.md) |
| 7 | `file_move` / `file_mkdir` | Medium | Done | [file-move-mkdir.md](./file-move-mkdir.md) |
| 8 | `run_tests` | Medium | Done | [run-tests.md](./run-tests.md) |

## Implementation checklist per feature
- [x] Add handler in `agent_bridge/tools.py` (or a sibling module if approaching 250 lines)
- [x] Add schema entry in `agent_bridge/tool_schemas.py`
- [x] Update `START_PROMPT` / `SYSTEM_PROMPT` in `orca-plugin/src/worker-helpers.ts`
- [x] Add unit tests under `tests/`
- [x] Run `python3 -m unittest discover -s tests` and `orca plugin validate orca-plugin --json`
