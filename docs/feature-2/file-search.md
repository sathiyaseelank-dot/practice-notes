# `file_search`

- **Status:** Done
- **Priority:** High

## Goal
Search for a regex or literal string across UTF-8 text files in the workspace without invoking `shell_exec`. Works in `allowlist` and `deny` modes and avoids dumping large files into web-chat context.

## Proposed schema
```json
{
  "tool": "file_search",
  "args": {
    "pattern": "regex or text (required)",
    "path": "relative directory or file (optional, default '.')",
    "glob": "filename pattern like '*.py' (optional)",
    "max_results": 50
  }
}
```

## Notes
- Skip noisy directories: `.git`, `target`, `node_modules`, `__pycache__`, `.agent-bridge`.
- Confine `path` with `policy.resolve_path()`.
- Return structured matches: `[{"path": "...", "line": 12, "text": "..."}]` plus `truncated: bool`.

## Acceptance criteria
- [x] Supports regex pattern search across UTF-8 text files inside the workspace.
- [x] Supports optional `path`, `glob`, and `max_results` filters.
- [x] Skips `.git`, `target`, `node_modules`, `__pycache__`, and `.agent-bridge`.
- [x] Rejects paths outside the workspace via `policy.resolve_path()`.
- [x] Returns `ok`, `matches`, and `truncated` and has unit tests passing.
