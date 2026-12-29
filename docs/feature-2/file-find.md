# `file_find`

- **Status:** Done
- **Priority:** High

## Goal
Locate files across the workspace by glob pattern or directory tree depth in a single tool call, replacing repeated `file_list` calls.

## Proposed schema
```json
{
  "tool": "file_find",
  "args": {
    "pattern": "**/*.py (optional, default '*')",
    "path": "relative directory (optional, default '.')",
    "max_depth": 3,
    "max_results": 100
  }
}
```

## Notes
- Skip noisy directories: `.git`, `target`, `node_modules`, `__pycache__`, `.agent-bridge`.
- Confine `path` with `policy.resolve_path()`.
- Return sorted relative paths plus `truncated: bool`.

## Acceptance criteria
- [x] Matches files with `pattern` (glob) under `path` up to `max_depth`.
- [x] Skips `.git`, `target`, `node_modules`, `__pycache__`, and `.agent-bridge`.
- [x] Respects `max_results` and reports `truncated: bool`.
- [x] Rejects paths outside the workspace via `policy.resolve_path()`.
- [x] Returns sorted relative paths and has unit tests passing.
