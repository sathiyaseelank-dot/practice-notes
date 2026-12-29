# Sprint B — Selectors & Control

- **Status:** Done
- **Priority:** High

## Goals
Eliminate hardcoded paths/tabs/step limits and give the user direct control over running sessions from the sidebar.

## Deliverables
1. **Workspace selector** — Pick any local project folder from `panel.tsx` without hardcoding `DEFAULT_WORKSPACE`.
2. **Browser tab selector** — List open AI chat tabs via `orca tab list --json` and let the user choose the exact target tab.
3. **Terminal selector** — List open Orca terminals via `orca terminal list --json` and attach `orca-loop` to the chosen handle.
4. **Configurable step limit** — Replace the hardcoded `--max-steps 50` in `worker.ts` with a configurable setting persisted in plugin storage.
5. **Pause / Resume / Emergency Stop** — Pause polling without losing `seen_hashes` or progress, resume cleanly, and provide an emergency stop that kills the loop and any managed child processes.
6. **Automatic task completion & session recovery** — Detect explicit completion markers to stop cleanly, and persist session state under `.agent-bridge/` so interrupted runs can resume.
7. **Project instructions loading** — Automatically inspect `AGENTS.md`, `.agents.md`, or `CLAUDE.md` when starting a session.

## Acceptance criteria
- [x] Sidebar shows dropdowns/selectors for workspace, browser tab, and terminal.
- [x] `max_steps` is configurable from the panel and passed to `orca-loop`.
- [x] Pause and Resume preserve session state without re-executing seen messages.
- [x] Emergency stop terminates the loop and any managed subprocesses immediately.
- [x] Interrupted sessions can be resumed from saved state in `.agent-bridge/`.
- [x] `python3 -m unittest discover -s tests` and `orca plugin validate orca-plugin --json` pass.
