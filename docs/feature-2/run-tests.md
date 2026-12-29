# `run_tests`

- **Status:** Done
- **Priority:** Medium

## Goal
Dedicated test-runner tool with a higher default timeout (e.g., `60s`) so test suites don't hit `shell_exec`'s `15s` default timeout.

## Proposed schema
```json
{
  "tool": "run_tests",
  "args": {
    "runner": "unittest | pytest | cargo | npm (optional, default 'unittest')",
    "target": "optional relative path or module",
    "timeout_s": 60
  }
}
```

## Notes
- Map `runner` to an explicit command list (no arbitrary shell strings).
- Subject to policy mode (`deny` blocks execution).
- Return `ok`, `exit_code`, `stdout`, `stderr`, and `truncated: bool`.

## Acceptance criteria
- [x] Supports `runner` values `unittest`, `pytest`, `cargo`, and `npm` via explicit arg lists (`shell=False`).
- [x] Defaults `timeout_s` to `60.0`.
- [x] Blocks execution in `deny` mode.
- [x] Returns `ok`, `exit_code`, `stdout`, `stderr`, and `truncated: bool`.
- [x] Has unit tests covering `deny` mode, invalid runner, and command execution.
