# Sprint C — Checkpoints & Diff

- **Status:** Planned
- **Priority:** High

## Goals
Make agent edits easy to inspect, approve, commit, and roll back safely.

## Deliverables
1. **`git_branch`** — Create, list, and switch branches inside the workspace.
2. **`git_commit`** — Stage and commit approved changes (never push automatically without explicit user approval).
3. **`checkpoint_create` & `checkpoint_restore`** — Save a recoverable git stash/tag/snapshot before risky changes and roll back cleanly on demand.
4. **Diff viewer & approval** — Expose **View Diff** and **Rollback** controls in the Agent Bridge sidebar (`panel.tsx`).
5. **Automatic post-edit checks** — Optionally run relevant tests after file modifications and report status in the tool activity feed.

## Acceptance criteria
- [ ] `git_branch` and `git_commit` have schemas, policy checks, and unit tests.
- [ ] `checkpoint_create` and `checkpoint_restore` save and revert workspace changes safely.
- [ ] Sidebar displays a readable diff view and working Rollback action.
- [ ] `python3 -m unittest discover -s tests` and `orca plugin validate orca-plugin --json` pass.
