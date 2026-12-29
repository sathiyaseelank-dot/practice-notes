# Sprint A — Phase 2: Loop Detection & Per-Tool Guardrails

- **Status:** Done

## Tasks
- [x] Track recent `(tool, canonical_args, ok)` signatures in `OrcaAgentLoop`.
- [x] Skip/pause execution and log `event: "loop_detected"` when the same call repeats 3× in a row (or fails repeatedly).
- [x] Add per-tool permission rules (read-only allowed vs mutating/shell restricted) in `Policy`.
- [x] Add unit tests covering loop detection and per-tool permission denials.
