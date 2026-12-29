# `http_fetch`

- **Status:** Planned
- **Priority:** Medium

## Goal
Let web chats test locally running servers (e.g. `http://127.0.0.1:7878/`) directly without needing `curl` or `shell_exec`.

## Proposed schema
```json
{
  "tool": "http_fetch",
  "args": {
    "url": "http://127.0.0.1:7878/...",
    "method": "GET | POST (optional, default 'GET')",
    "body": "optional string",
    "headers": {"Content-Type": "application/json"},
    "timeout_s": 10
  }
}
```

## Notes
- Restrict to loopback hosts (`127.0.0.1`, `localhost`, `::1`) using `urllib.request` (stdlib only).
- Truncate response body to `policy.max_output_bytes`.
- Return HTTP status, selected headers, body, and `truncated: bool`.
