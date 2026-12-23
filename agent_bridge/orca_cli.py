"""Thin wrapper around the ``orca`` CLI for embedded browser and terminal control."""

from __future__ import annotations

import json
import subprocess
import time
import uuid
from typing import Any, Callable

from .orca_parse import DEFAULT_INPUT_SELECTOR, DEFAULT_MESSAGE_SELECTOR
from .tools import _truncate

RunnerFn = Callable[..., subprocess.CompletedProcess[str]]


class OrcaCLIError(RuntimeError):
    """Raised when an ``orca`` CLI invocation fails."""


class OrcaCLI:
    """Thin wrapper around the ``orca`` CLI for embedded browser and terminal control."""

    def __init__(
        self,
        *,
        executable: str = "orca",
        page: str | None = None,
        worktree: str | None = None,
        runner: RunnerFn | None = None,
    ) -> None:
        self.executable = executable
        self.page = page
        self.worktree = worktree
        self._runner = runner or subprocess.run

    def _run(
        self,
        args: list[str],
        *,
        input_text: str | None = None,
        timeout_s: float = 30.0,
    ) -> subprocess.CompletedProcess[str]:
        cmd = [self.executable, *args]
        try:
            proc = self._runner(
                cmd,
                input=input_text,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
        except FileNotFoundError as exc:
            raise OrcaCLIError(f"Orca CLI executable not found: {self.executable!r}") from exc
        except subprocess.TimeoutExpired as exc:
            raise OrcaCLIError(f"Orca CLI timed out after {timeout_s}s: {' '.join(cmd)}") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise OrcaCLIError(
                f"orca exited {proc.returncode} for {' '.join(cmd)}: {detail}"
            )
        return proc

    def _run_json(self, args: list[str], *, timeout_s: float = 30.0) -> dict[str, Any]:
        proc = self._run([*args, "--json"], timeout_s=timeout_s)
        raw = (proc.stdout or "").strip()
        if not raw:
            return {}
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise OrcaCLIError(f"Invalid JSON from orca {' '.join(args)}: {raw!r}") from exc
        if not isinstance(data, dict):
            raise OrcaCLIError(f"Unexpected JSON payload from orca {' '.join(args)}")
        return data

    def _browser_scope(self) -> list[str]:
        scope: list[str] = []
        if self.page:
            scope.extend(["--page", self.page])
        if self.worktree:
            scope.extend(["--worktree", self.worktree])
        return scope

    def list_tabs(self) -> list[dict[str, Any]]:
        data = self._run_json(["tab", "list", *(["--worktree", self.worktree] if self.worktree else [])])
        tabs = data.get("result", {}).get("tabs")
        if tabs is None:
            tabs = data.get("tabs", [])
        return list(tabs) if isinstance(tabs, list) else []

    def read_latest_message(self, selector: str = DEFAULT_MESSAGE_SELECTOR) -> str:
        """Read the text of the latest matching assistant message via ``orca eval``."""
        selector_js = json.dumps(selector)
        expression = (
            "(() => {"
            f" const els = document.querySelectorAll({selector_js});"
            " if (els.length > 0) return (els[els.length - 1].innerText || els[els.length - 1].textContent || '').trim();"
            " return (document.body ? (document.body.innerText || '') : '').trim();"
            "})()"
        )
        data = self._run_json(["eval", "--expression", expression, *self._browser_scope()])
        result = data.get("result", data)
        if isinstance(result, dict):
            value = result.get("value", result.get("result", ""))
        else:
            value = result
        return str(value or "")

    def wait_until_send_ready(
        self,
        submit_selector: str,
        *,
        timeout_s: float = 30.0,
        poll_s: float = 0.4,
    ) -> bool:
        """Poll until no Stop button is visible and submit_selector is enabled."""
        selector_js = json.dumps(submit_selector)
        expression = (
            "(() => {"
            " const stopBtn = Array.from(document.querySelectorAll('button'))"
            "   .find(b => /stop/i.test(b.getAttribute('aria-label') || '') && !b.disabled);"
            " if (stopBtn) return 'generating';"
            f" const sendBtn = document.querySelector({selector_js});"
            " if (sendBtn && !sendBtn.disabled) return 'ready';"
            " return 'waiting';"
            "})()"
        )
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            try:
                data = self._run_json(["eval", "--expression", expression, *self._browser_scope()])
                result = data.get("result", data)
                state = result.get("value", result.get("result", "")) if isinstance(result, dict) else result
                if state == "ready":
                    return True
            except OrcaCLIError:
                return False
            time.sleep(poll_s)
        return False

    def send_chat_message(
        self,
        text: str,
        *,
        input_selector: str = DEFAULT_INPUT_SELECTOR,
        submit_selector: str | None = None,
    ) -> None:
        """Fill the web chat input box and submit it once ready."""
        self._run(
            ["fill", "--selector", input_selector, "--value-stdin", *self._browser_scope()],
            input_text=text,
        )
        if submit_selector:
            self.wait_until_send_ready(submit_selector)
            try:
                self._run(["click", "--selector", submit_selector, *self._browser_scope()])
            except OrcaCLIError:
                self._run(["keypress", "--key", "Enter", *self._browser_scope()])
        else:
            self._run(["keypress", "--key", "Enter", *self._browser_scope()])

    def list_terminals(self) -> list[dict[str, Any]]:
        args = ["terminal", "list"]
        if self.worktree:
            args.extend(["--worktree", self.worktree])
        data = self._run_json(args)
        terminals = data.get("result", {}).get("terminals")
        if terminals is None:
            terminals = data.get("terminals", [])
        return list(terminals) if isinstance(terminals, list) else []

    def terminal_send(self, handle: str, text: str, *, enter: bool = True) -> dict[str, Any]:
        args = ["terminal", "send", "--terminal", handle, "--text", text]
        if enter:
            args.append("--enter")
        return self._run_json(args)

    def terminal_read(
        self,
        handle: str,
        *,
        cursor: int | None = None,
        limit: int = 200,
    ) -> dict[str, Any]:
        args = ["terminal", "read", "--terminal", handle, "--limit", str(limit)]
        if cursor is not None:
            args.extend(["--cursor", str(cursor)])
        data = self._run_json(args)
        term = data.get("result", {}).get("terminal")
        return term if isinstance(term, dict) else data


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
