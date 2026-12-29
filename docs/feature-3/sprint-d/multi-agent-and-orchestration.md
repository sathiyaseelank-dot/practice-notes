# Sprint D — Multi-Agent & Future Automation

- **Status:** Planned (deferred until Sprints A–C are complete)
- **Priority:** Later

## Goals
Expand from one rock-solid agent to parallel isolated agents, richer tools, and long-term memory.

## Candidate deliverables
1. **Multi-agent support & `git_worktree`** — Run ChatGPT, Claude, and Gemini simultaneously in separate Git worktrees with independent sessions and per-agent permissions.
2. **Task queue & orchestration** — Manager/Developer/Reviewer/Tester roles with task creation (`task_create`, `task_update`) and `ask_user` decision gates.
3. **Process & browser tools** — Managed background servers (`process_start`, `process_stop`, `process_logs`) and frontend inspection (`browser_open`, `browser_screenshot`, `browser_interact`, `browser_console`).
4. **Code intelligence tools** — `code_symbols`, `code_references`, `code_diagnostics`, and `project_tree`.
5. **Memory & context compression** — Project memory, session history/export (Markdown/JSON), handoff files, and summarization of older tool results.
6. **Provider resilience** — Rate-limit detection and user-approved fallback handoff to another provider.
7. **Dashboard & packaging** — Full activity feed, task checklist, security audit, and clean installation docs.

## Acceptance criteria
- [ ] Sprints A, B, and C are completed and passing live tests first.
- [ ] Each multi-agent session runs in an isolated Git worktree.
- [ ] Feasibility of any new Orca plugin API usage is verified before implementation.
