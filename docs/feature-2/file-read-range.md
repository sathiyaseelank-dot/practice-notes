# `file_read_range`

- **Status:** Done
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

## Acceptance criteria
- [x] `file_read` accepts optional 1-indexed inclusive `start_line` and `end_line` args.
- [x] Returns `total_lines`, `start_line`, `end_line`, and sliced `content`.
- [x] Remains backwards-compatible when `start_line` / `end_line` are omitted.
- [x] Rejects invalid ranges (`start_line < 1` or `end_line < start_line`).
- [x] Has unit tests covering full read, range read, and invalid range.
