"""Orca terminal execution helpers using a sentinel marker line."""

from __future__ import annotations

import time
import uuid
from typing import TYPE_CHECKING, Any

from .tools import _truncate

if TYPE_CHECKING:
    from .orca_cli import OrcaCLI


def _extract_sentinel_output(lines: list[str], sentinel: str) -> tuple[bool, int | None, str]:
    """Check collected terminal lines for ``<sentinel>:<exit_code>``."""
    collected: list[str] = []
    for line in lines:
        if sentinel in line:
            after = line.split(sentinel, 1)[1].lstrip(":").strip()
            try:
                exit_code = int(after.split()[0])
            except (ValueError, IndexError):
                exit_code = None
            return True, exit_code, "\n".join(collected)
        collected.append(line)
    return False, None, "\n".join(collected)


def execute_in_orca_terminal(
    orca: OrcaCLI,
    terminal_handle: str,
    command: str,
    *,
    timeout_s: float = 30.0,
    poll_interval_s: float = 0.25,
    max_output_bytes: int = 64 * 1024,
) -> dict[str, Any]:
    """Run ``command`` in an Orca terminal and capture output via a sentinel line."""
    before = orca.terminal_read(terminal_handle, limit=1)
    cursor = before.get("nextCursor")

    sentinel = f"__AGENT_BRIDGE_DONE_{uuid.uuid4().hex[:12]}__"
    wrapped = f"{command}; echo {sentinel}:$?"
    orca.terminal_send(terminal_handle, wrapped, enter=True)

    deadline = time.monotonic() + timeout_s
    lines: list[str] = []
    while time.monotonic() < deadline:
        chunk = orca.terminal_read(terminal_handle, cursor=cursor, limit=200)
        cursor = chunk.get("nextCursor", cursor)
        tail = chunk.get("tail") or []
        if isinstance(tail, list):
            lines.extend(str(item) for item in tail)
        done, exit_code, output = _extract_sentinel_output(lines, sentinel)
        if done:
            stdout, truncated = _truncate(output, max_output_bytes)
            return {
                "ok": exit_code == 0,
                "exit_code": exit_code,
                "stdout": stdout,
                "stderr": "",
                "truncated": truncated,
                "transport": "terminal",
            }
        time.sleep(poll_interval_s)

    output, truncated = _truncate("\n".join(lines), max_output_bytes)
    return {
        "ok": False,
        "error": f"Command timed out after {timeout_s}s in Orca terminal {terminal_handle}",
        "stdout": output,
        "truncated": truncated,
        "transport": "terminal",
    }
