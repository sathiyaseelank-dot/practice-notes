# `file_move` / `file_mkdir`

- **Status:** Done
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

## Acceptance criteria
- [x] `file_mkdir` creates directories confined to the workspace (`parents=True, exist_ok=True`).
- [x] `file_move` moves/renames files confined to the workspace for both `src` and `dst`.
- [x] `file_move` refuses to overwrite an existing destination unless `overwrite: true`.
- [x] Rejects paths escaping the workspace via `policy.resolve_path()`.
- [x] Has unit tests covering mkdir, move, and overwrite refusal.
