"""Orca embedded browser + Orca terminal agent loop.

Polls the latest AI message from an Orca embedded browser tab, parses a
structured ````tool_call```` JSON block, deduplicates by message hash,
enforces ``Policy``, executes commands in an Orca terminal (with optional
fallback to ``tools.execute_tool``), and submits the formatted
````tool_result```` block back into the web chat input box.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from .policy import Policy
from .tools import _truncate, execute_tool

TOOL_CALL_RE = re.compile(
    r"```(?:tool_call|TOOL_CALL)\s*\n?(.*?)\n?```",
    re.DOTALL,
)

DEFAULT_MESSAGE_SELECTOR = (
    "[data-message-author-role='assistant'], .assistant-message, .message-assistant, model-response"
)
DEFAULT_INPUT_SELECTOR = "textarea, [contenteditable='true']"


SYSTEM_PROMPT_SNIPPET = """\
You have access to a local tool runner connected to this chat.
When you need to inspect files, edit files, or run a command, output ONLY a fenced `tool_call` block containing valid JSON:

```tool_call
{"tool": "<name>", "args": { ... }}
```

Available tools:
- shell_exec: {"command": "string", "cwd": "optional relative path", "timeout_s": 15}
- file_read: {"path": "relative path"}
- file_write: {"path": "relative path", "content": "string"}
- file_list: {"path": "relative path (default '.')"}

Wait for the `tool_result` block before continuing. Do not include multiple `tool_call` blocks in one message.
"""


class OrcaCLIError(RuntimeError):
    """Raised when an ``orca`` CLI invocation fails."""


def hash_message(text: str) -> str:
    """Return a stable SHA-256 hex digest for deduplication."""
    return hashlib.sha256(text.strip().encode("utf-8", errors="replace")).hexdigest()


def _validate_tool_payload(payload: Any) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    tool = payload.get("tool")
    if not isinstance(tool, str) or not tool.strip():
        return None
    args = payload.get("args", {})
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return None
    return {"tool": tool.strip(), "args": args}


def parse_tool_call(text: str) -> dict[str, Any] | None:
    """Extract and validate the last tool_call JSON block from text.

    Prefers fenced ```tool_call ... ``` blocks; falls back to the last bare
    JSON object containing a ``"tool"`` string (for UIs like Gemini that strip
    markdown code fences when rendered).
    """
    src = text or ""
    matches = TOOL_CALL_RE.findall(src)
    if matches:
        raw = matches[-1].strip()
        if raw:
            try:
                payload = json.loads(raw)
                valid = _validate_tool_payload(payload)
                if valid is not None:
                    return valid
            except json.JSONDecodeError:
                pass

    decoder = json.JSONDecoder()
    last_valid: dict[str, Any] | None = None
    idx = 0
    while idx < len(src):
        pos = src.find("{", idx)
        if pos == -1:
            break
        try:
            payload, end = decoder.raw_decode(src, pos)
        except json.JSONDecodeError:
            idx = pos + 1
            continue
        valid = _validate_tool_payload(payload)
        if valid is not None:
            last_valid = valid
        idx = end
    return last_valid


def format_tool_result(result: dict[str, Any]) -> str:
    """Format a tool result dict as a fenced ``tool_result`` JSON block."""
    body = json.dumps(result, ensure_ascii=False, indent=2)
    return f"```tool_result\n{body}\n```"


RunnerFn = Callable[..., subprocess.CompletedProcess[str]]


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
        timeout: float = 15.0,
    ) -> str:
        cmd = [self.executable, *args]
        try:
            proc = self._runner(
                cmd,
                input=input_text,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise OrcaCLIError(f"orca command failed: {' '.join(cmd)}: {exc}") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise OrcaCLIError(
                f"orca exited {proc.returncode} for {' '.join(cmd)}: {detail}"
            )
        return proc.stdout

    def _run_json(
        self,
        args: list[str],
        *,
        input_text: str | None = None,
        timeout: float = 15.0,
    ) -> dict[str, Any]:
        raw = self._run([*args, "--json"], input_text=input_text, timeout=timeout)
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
            [
                "fill",
                "--selector",
                input_selector,
                "--value-stdin",
                *self._browser_scope(),
            ],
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


def _extract_sentinel_output(
    lines: list[str],
    sentinel: str,
) -> tuple[bool, int | None, str]:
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


@dataclass
class OrcaLoopConfig:
    message_selector: str = DEFAULT_MESSAGE_SELECTOR
    input_selector: str = DEFAULT_INPUT_SELECTOR
    submit_selector: str | None = None
    terminal_handle: str | None = None
    transport: str = "auto"  # "auto" | "terminal" | "local"
    poll_interval_s: float = 1.5
    command_timeout_s: float = 30.0
    max_steps: int = 20
    once: bool = False
    dry_run: bool = False


@dataclass
class OrcaAgentLoop:
    policy: Policy
    orca: OrcaCLI
    config: OrcaLoopConfig = field(default_factory=OrcaLoopConfig)
    seen_hashes: set[str] = field(default_factory=set)
    steps_executed: int = 0

    def _resolve_terminal_handle(self) -> str | None:
        if self.config.terminal_handle:
            return self.config.terminal_handle
        try:
            terminals = self.orca.list_terminals()
        except OrcaCLIError:
            return None
        for term in terminals:
            handle = term.get("handle")
            if isinstance(handle, str) and handle:
                return handle
        return None

    def _execute_call(self, tool_call: dict[str, Any]) -> dict[str, Any]:
        tool = tool_call["tool"]
        args = tool_call["args"]

        if tool != "shell_exec" or self.config.transport == "local":
            result = execute_tool(self.policy, tool, args, source="orca-loop")
            result.setdefault("transport", "local")
            return result

        command = args.get("command")
        if not isinstance(command, str):
            result = {"ok": False, "error": "args.command must be a string", "error_type": "ValueError"}
            self.policy.audit.record({"source": "orca-loop", "tool": tool, "args": args, "ok": False, "error": result["error"]})
            return result

        allowed, reason = self.policy.authorize_command(command)
        if not allowed:
            result = {"ok": False, "error": reason, "error_type": "permission_denied"}
            self.policy.audit.record(
                {"source": "orca-loop", "tool": tool, "args": args, "ok": False, "error": reason, "transport": "policy"}
            )
            return result

        handle = self._resolve_terminal_handle()
        if handle:
            try:
                timeout_s = float(args.get("timeout_s", self.config.command_timeout_s))
                result = execute_in_orca_terminal(
                    self.orca,
                    handle,
                    command,
                    timeout_s=timeout_s,
                    max_output_bytes=self.policy.max_output_bytes,
                )
                result["reason"] = reason
                self.policy.audit.record(
                    {
                        "source": "orca-loop",
                        "transport": "terminal",
                        "terminal": handle,
                        "tool": tool,
                        "args": args,
                        "ok": bool(result.get("ok")),
                        "error": result.get("error"),
                        "exit_code": result.get("exit_code"),
                    }
                )
                return result
            except OrcaCLIError as exc:
                if self.config.transport == "terminal":
                    result = {"ok": False, "error": str(exc), "error_type": "OrcaCLIError", "transport": "terminal"}
                    self.policy.audit.record(
                        {"source": "orca-loop", "transport": "terminal", "tool": tool, "args": args, "ok": False, "error": str(exc)}
                    )
                    return result

        if self.config.transport == "terminal":
            result = {
                "ok": False,
                "error": "No Orca terminal handle available",
                "error_type": "OrcaCLIError",
                "transport": "terminal",
            }
            self.policy.audit.record(
                {"source": "orca-loop", "transport": "terminal", "tool": tool, "args": args, "ok": False, "error": result["error"]}
            )
            return result

        # transport == "auto": fall back to local tools.py execution
        result = execute_tool(self.policy, tool, args, source="orca-loop")
        result.setdefault("transport", "local-fallback")
        return result

    def step(self) -> dict[str, Any]:
        """Run a single poll -> parse -> dedup -> policy -> execute -> submit cycle."""
        message = self.orca.read_latest_message(self.config.message_selector)
        tool_call = parse_tool_call(message)
        if tool_call is None:
            return {"status": "no_tool_call"}

        digest = hash_message(message)
        if digest in self.seen_hashes:
            return {"status": "duplicate", "hash": digest}

        self.seen_hashes.add(digest)
        self.steps_executed += 1

        if self.config.dry_run:
            return {
                "status": "dry_run",
                "hash": digest,
                "tool_call": tool_call,
                "step": self.steps_executed,
            }

        result = self._execute_call(tool_call)
        formatted = format_tool_result(result)
        self.orca.send_chat_message(
            formatted,
            input_selector=self.config.input_selector,
            submit_selector=self.config.submit_selector,
        )
        return {
            "status": "executed",
            "hash": digest,
            "tool_call": tool_call,
            "result": result,
            "step": self.steps_executed,
        }

    def run(self) -> dict[str, Any]:
        """Loop until ``max_steps`` is reached, ``once`` is set, or Ctrl+C is pressed."""
        stop_reason = "max_steps"
        try:
            while self.steps_executed < self.config.max_steps:
                outcome = self.step()
                if self.config.once:
                    stop_reason = "once"
                    break
                if outcome["status"] in {"no_tool_call", "duplicate"}:
                    time.sleep(self.config.poll_interval_s)
        except KeyboardInterrupt:
            stop_reason = "interrupted"
        return {
            "stop_reason": stop_reason,
            "steps_executed": self.steps_executed,
            "seen_count": len(self.seen_hashes),
        }
