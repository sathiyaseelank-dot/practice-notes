# Phase Plan: Pin Notes in practice-notes

- **Project**: `practice-notes`
- **Workspace**: `/home/inkyank-01/orca/workspaces/practice-notes/pin-notes`
- **Branch**: `feat/pin-notes`
- **Status**: `IN_PROGRESS`
- **Attempts**: `0`

## Goal
Let people pin notes so important ones stay at the top.

## Acceptance Criteria
1. Each note has a Pin or Unpin button.
2. Pinned notes come first and are clearly marked. Within each group (pinned and unpinned), newest notes come first.
3. Pins persist across app restarts.
4. A database made by the current version keeps its notes and works with the new version.
5. Automated tests cover the new behavior (`python3 -m unittest`), and the app still uses only the Python standard library.
6. Out of scope: editing or deleting notes, accounts, a redesign.

## Test & Run Commands
- Test: `python3 -m unittest`
- Run: `PORT=8000 python3 app.py`

## Phase Results
- **Phase 1 (Implementation)**: Pending
- **Phase 2 (QA)**: Pending
- **Phase 3 (SecOps)**: Pending
