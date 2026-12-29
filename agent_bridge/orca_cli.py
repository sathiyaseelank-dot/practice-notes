"""Thin wrapper around the ``orca`` CLI for embedded browser and terminal control."""

from __future__ import annotations

import json
import subprocess
import time
from typing import Any, Callable

from .orca_parse import DEFAULT_INPUT_SELECTOR, DEFAULT_MESSAGE_SELECTOR, build_read_latest_js, build_tag_visible_input_js
from .orca_terminal import _extract_sentinel_output, execute_in_orca_terminal

__all__ = [
    "OrcaCLI",
    "OrcaCLIError",
    "RunnerFn",
    "_extract_sentinel_output",
    "execute_in_orca_terminal",
]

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
        expression = build_read_latest_js(selector)
        data = self._run_json(["eval", "--expression", expression, *self._browser_scope()])
        result = data.get("result", data)
        if isinstance(result, dict):
            value = result.get("value", result.get("result", ""))
        else:
            value = result
        return str(value or "")

    def is_generating(self) -> bool:
        """Return True if a Stop button is currently visible and enabled."""
        expression = (
            "(() => {"
            " const stopBtn = Array.from(document.querySelectorAll('button'))"
            "   .find(b => /stop/i.test(b.getAttribute('aria-label') || '') && !b.disabled);"
            " return Boolean(stopBtn);"
            "})()"
        )
        try:
            data = self._run_json(["eval", "--expression", expression, *self._browser_scope()])
        except OrcaCLIError:
            return False
        result = data.get("result", data)
        value = result.get("value", result.get("result", False)) if isinstance(result, dict) else result
        if isinstance(value, bool):
            return value
        return value.strip().lower() == "true" if isinstance(value, str) else bool(value)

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

    def dismiss_not_now_if_present(self) -> bool:
        """Click a visible 'Not now' button (e.g. Gemini sign-in prompt) if present."""
        expression = (
            "(() => {"
            " const btn = Array.from(document.querySelectorAll('button'))"
            "   .find(b => !b.disabled && /^not\\s+now$/i.test((b.innerText || b.textContent || '').trim()));"
            " if (!btn) return false;"
            " btn.click();"
            " return true;"
            "})()"
        )
        try:
            data = self._run_json(["eval", "--expression", expression, *self._browser_scope()])
        except OrcaCLIError:
            return False
        result = data.get("result", data)
        value = result.get("value", result.get("result", False)) if isinstance(result, dict) else result
        if isinstance(value, bool):
            return value
        return value.strip().lower() == "true" if isinstance(value, str) else bool(value)

    def send_chat_message(
        self,
        text: str,
        *,
        input_selector: str = DEFAULT_INPUT_SELECTOR,
        submit_selector: str | None = None,
    ) -> None:
        """Fill the visible web chat input box and submit it once ready."""
        self.dismiss_not_now_if_present()
        target = input_selector
        try:
            data = self._run_json(["eval", "--expression", build_tag_visible_input_js(input_selector), *self._browser_scope()])
            res = data.get("result", data)
            val = res.get("value", res.get("result", False)) if isinstance(res, dict) else res
            if val is True or (isinstance(val, str) and val.strip().lower() == "true"):
                target = "[data-agent-bridge-input='1']"
        except OrcaCLIError:
            pass
        self._run(
            ["fill", "--selector", target, "--value-stdin", *self._browser_scope()],
            input_text=text,
        )
        if submit_selector:
            ready = self.wait_until_send_ready(submit_selector)
            if ready:
                try:
                    self._run(["click", "--selector", submit_selector, *self._browser_scope()])
                    self.dismiss_not_now_if_present()
                    return
                except OrcaCLIError:
                    pass
        try:
            self._run(["focus", "--selector", target, *self._browser_scope()])
        except OrcaCLIError:
            pass
        self._run(["keypress", "--key", "Enter", *self._browser_scope()])
        self.dismiss_not_now_if_present()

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
