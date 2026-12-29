# Sprint A — Safety & Trust

- **Status:** Planned
- **Priority:** High

## Goals
Prevent accidental secret leaks, runaway loops, and silent denials in `confirm` mode before expanding agent autonomy.

## Deliverables
1. **Sensitive file protection** — Block reads/writes/patches/deletes on `.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa`, `credentials.json`, and `.agent-bridge/token`.
2. **Secret masking** — Redact API keys, bearer tokens, and `KEY=VALUE` secrets from `tool_result` outputs before sending them to any web chat tab.
3. **Loop detection** — Track recent `(tool, args, ok)` signatures and pause/stop automatically when the same failing or identical call repeats (e.g., 3× in a row).
4. **Permission approval popup** — Replace silent denials in headless `confirm` mode with an Allow / Deny / Allow-for-session prompt in the Agent Bridge sidebar (`panel.tsx`).
5. **Per-tool permissions & prompt injection guardrails** — Allow read-only tools while requiring confirmation for mutating/shell tools, and mark file/web outputs as untrusted data.

## Acceptance criteria
- [x] `policy.resolve_path()` or tool checks block sensitive files with `permission_denied`.
- [x] Secret redactor masks common key/token patterns in `tool_result` payloads.
- [x] `OrcaAgentLoop` stops or skips with `event: "loop_detected"` after repeated identical calls.
- [ ] `confirm` mode presents an interactive Allow / Deny control in the sidebar UI.
- [x] Unit tests cover sensitive file blocks, secret masking, and loop detection.
- [x] `python3 -m unittest discover -s tests` and `orca plugin validate orca-plugin --json` pass.
