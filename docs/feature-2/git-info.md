# `git_info`

- **Status:** Done
- **Priority:** High

## Goal
Expose read-only git inspection (`status`, `diff`, `log`) as a dedicated tool so web chats can review their edits safely even in `allowlist` or `deny` modes.

## Proposed schema
```json
{
  "tool": "git_info",
  "args": {
    "action": "status | diff | log (required)",
    "path": "optional relative path",
    "limit": 10
  }
}
```

## Notes
- Strictly read-only (no commit, push, reset, or checkout).
- Run `git` with `cwd=policy.workspace` and `shell=False`.
- Truncate output using `policy.max_output_bytes`.

## Acceptance criteria
- [x] Supports `action` values `status`, `diff`, and `log` only (rejects others).
- [x] Runs `git` with `shell=False` and `cwd=policy.workspace`.
- [x] Supports optional `path` (workspace-confined) and `limit` for `log`.
- [x] Truncates output with `policy.max_output_bytes` and reports `truncated: bool`.
- [x] Has unit tests covering `status`, `log`, `diff`, and invalid action.
