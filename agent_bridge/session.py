"""Session persistence, completion markers, and project instruction loading."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SESSION_FILENAME = "session.json"
PROJECT_RULE_FILES = ("AGENTS.md", ".agents.md", "CLAUDE.md")
COMPLETION_MARKER_RE = re.compile(r"(?:\[TASK_DONE\]|\[TASK_COMPLETE\]|<!--\s*TASK_DONE\s*-->)", re.IGNORECASE)


def is_task_complete(text: str) -> bool:
    """Return True if an assistant reply contains an explicit completion marker."""
    return bool(COMPLETION_MARKER_RE.search(text or ""))


def load_project_instructions(workspace: Path, max_chars: int = 4000) -> str:
    """Load the first present project rule file (AGENTS.md, .agents.md, CLAUDE.md)."""
    for name in PROJECT_RULE_FILES:
        candidate = workspace / name
        if candidate.is_file():
            try:
                content = candidate.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            if content:
                return content[:max_chars]
    return ""


def save_session(
    session_path: Path,
    *,
    seen_hashes: set[str],
    recent_calls: list[str],
    steps_executed: int,
) -> None:
    """Persist minimal loop state so an interrupted session can resume."""
    session_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "seen_hashes": sorted(seen_hashes),
        "recent_calls": recent_calls[-20:],
        "steps_executed": steps_executed,
    }
    session_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def load_session(session_path: Path) -> dict[str, Any]:
    """Load saved loop state if present, otherwise return empty defaults."""
    if not session_path.is_file():
        return {"seen_hashes": set(), "recent_calls": [], "steps_executed": 0}
    try:
        data = json.loads(session_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"seen_hashes": set(), "recent_calls": [], "steps_executed": 0}
    if not isinstance(data, dict):
        return {"seen_hashes": set(), "recent_calls": [], "steps_executed": 0}
    hashes = data.get("seen_hashes")
    calls = data.get("recent_calls")
    steps = data.get("steps_executed", 0)
    return {
        "seen_hashes": set(str(h) for h in hashes) if isinstance(hashes, list) else set(),
        "recent_calls": [str(c) for c in calls] if isinstance(calls, list) else [],
        "steps_executed": int(steps) if isinstance(steps, int) and steps >= 0 else 0,
    }
