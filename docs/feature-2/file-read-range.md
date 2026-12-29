# `file_read_range`

- **Status:** Planned
- **Priority:** High

## Goal
Allow reading a specific line range of a file (either as a dedicated `file_read_range` tool or optional `start_line` / `end_line` args on `file_read`) so large files don't blow up web-chat context windows.

## Proposed schema
```json
{
  "tool": "file_read",
  "args": {
    "path": "relative/path (required)",
    "start_line": 1,
    "end_line": 120
  }
}
```

## Notes
- 1-indexed inclusive line numbers.
- Return `total_lines`, `start_line`, `end_line`, and `content`.
- Backwards-compatible when `start_line` / `end_line` are omitted.
