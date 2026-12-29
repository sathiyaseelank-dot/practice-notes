# `file_find`

- **Status:** Planned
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
