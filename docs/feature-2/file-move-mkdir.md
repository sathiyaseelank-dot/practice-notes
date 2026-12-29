# `file_move` / `file_mkdir`

- **Status:** Planned
- **Priority:** Medium

## Goal
Provide clean, workspace-confined directory creation and file rename/move operations without invoking `shell_exec`.

## Proposed schema
```json
{
  "tool": "file_move",
  "args": {
    "src": "relative/source/path",
    "dst": "relative/destination/path"
  }
}
```
```json
{
  "tool": "file_mkdir",
  "args": {
    "path": "relative/dir/path"
  }
}
```

## Notes
- Confine both `src` and `dst` with `policy.resolve_path()`.
- Refuse to overwrite an existing destination unless explicitly allowed.
- Audit all create/move actions.
