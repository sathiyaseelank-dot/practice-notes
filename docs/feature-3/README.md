# Feature 3 — Reliability, Safety & Control Roadmap

Follow-up roadmap after Feature 2 (`462df9c`). Focuses on making a **single browser-connected agent reliable, safe, and recoverable** before attempting multi-agent orchestration.

| Sprint | Focus | Priority | Status | Spec |
|---|---|---|---|---|
| Sprint A | Safety & Trust | High | Planned | [sprint-a/safety-and-trust.md](./sprint-a/safety-and-trust.md) |
| Sprint B | Selectors & Control | High | Planned | [sprint-b/selectors-and-control.md](./sprint-b/selectors-and-control.md) |
| Sprint C | Checkpoints & Diff | High | Planned | [sprint-c/checkpoints-and-diff.md](./sprint-c/checkpoints-and-diff.md) |
| Sprint D | Multi-Agent & Future Automation | Later | Planned | [sprint-d/multi-agent-and-orchestration.md](./sprint-d/multi-agent-and-orchestration.md) |

## Already completed (from earlier sprints / Feature 2)
- [x] Streaming detection (`OrcaCLI.is_generating()`)
- [x] Visible input tagging & provider-specific selectors (Gemini & ChatGPT)
- [x] Smart Bash block classifier (`should_auto_execute_bash`)
- [x] Read-only batch execution (`batch_exec`)
- [x] Extended tools (`file_search`, `file_find`, `file_read` line ranges, `git_info`, `run_tests`, `file_mkdir`, `file_move`, loopback `http_fetch`)
- [x] Explicit opt-in `full` access mode

## Guiding rules
- Keep every hand-written source file under **250 lines** (per `.agents.md`).
- Zero external Python dependencies (standard library only).
- Full access remains an explicit opt-in mode, never the default.
