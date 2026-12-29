# `batch_exec`

- **Status:** Planned
- **Priority:** Medium

## Goal
Execute multiple read-only tool calls in a single JSON block and return all results in one `tool_result` turn, reducing round-trip latency on Gemini and ChatGPT web chats.

## Proposed schema
```json
{
  "tool": "batch_exec",
  "args": {
    "calls": [
      {"tool": "file_list", "args": {"path": "."}},
      {"tool": "file_read", "args": {"path": ".agents.md"}}
    ]
  }
}
```

## Notes
- Restrict nested calls to read-only tools (`file_read`, `file_list`, `file_search`, `file_find`, `git_info`) by default.
- Enforce a maximum batch size (e.g., 10 calls) and total output truncation limit.
- Record each sub-call in the audit log.
