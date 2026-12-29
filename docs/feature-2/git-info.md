# `git_info`

- **Status:** Planned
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
