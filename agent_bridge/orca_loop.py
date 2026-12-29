"""Orca embedded browser + Orca terminal agent loop."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from .orca_cli import OrcaCLI, OrcaCLIError, execute_in_orca_terminal
from .orca_parse import (
    DEFAULT_INPUT_SELECTOR,
    DEFAULT_MESSAGE_SELECTOR,
    SYSTEM_PROMPT_SNIPPET,
    format_tool_result,
    hash_message,
    parse_tool_call,
    should_auto_execute_bash,
)
from .policy import Policy
from .session import is_task_complete, load_session, save_session
from .tools import execute_tool

__all__ = [
    "DEFAULT_INPUT_SELECTOR",
    "DEFAULT_MESSAGE_SELECTOR",
    "SYSTEM_PROMPT_SNIPPET",
    "OrcaAgentLoop",
    "OrcaCLI",
    "OrcaCLIError",
    "OrcaLoopConfig",
    "execute_in_orca_terminal",
    "format_tool_result",
    "hash_message",
    "parse_tool_call",
]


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
    max_repeats: int = 3
    session_path: str | None = None
    once: bool = False
    dry_run: bool = False


@dataclass
class OrcaAgentLoop:
    policy: Policy
    orca: OrcaCLI
    config: OrcaLoopConfig = field(default_factory=OrcaLoopConfig)
    seen_hashes: set[str] = field(default_factory=set)
    recent_calls: list[str] = field(default_factory=list)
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
            self.policy.audit.record({"source": "orca-loop", "tool": tool, "args": args, "ok": False, "error": reason, "transport": "policy"})
            return {"ok": False, "error": reason, "error_type": "permission_denied"}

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
            result = {"ok": False, "error": "No Orca terminal handle available", "error_type": "OrcaCLIError", "transport": "terminal"}
            self.policy.audit.record({"source": "orca-loop", "transport": "terminal", "tool": tool, "args": args, "ok": False, "error": result["error"]})
            return result

        result = execute_tool(self.policy, tool, args, source="orca-loop")
        result.setdefault("transport", "local-fallback")
        return result

    def step(self) -> dict[str, Any]:
        """Run a single poll -> parse -> dedup -> policy -> execute -> submit cycle."""
        if hasattr(self.orca, "is_generating") and self.orca.is_generating():
            return {"status": "generating"}
        message = self.orca.read_latest_message(self.config.message_selector)
        if is_task_complete(message):
            return {"status": "completed"}
        tool_call = parse_tool_call(message)
        if tool_call is None:
            return {"status": "no_tool_call"}

        digest = hash_message(message)
        if digest in self.seen_hashes:
            return {"status": "duplicate", "hash": digest}

        self.seen_hashes.add(digest)

        inferred = bool(tool_call.pop("_inferred", False))
        if inferred and tool_call.get("tool") == "shell_exec":
            allowed, reason = should_auto_execute_bash(
                str(tool_call.get("args", {}).get("command", "")),
                message,
            )
            if not allowed:
                self.policy.audit.record(
                    {
                        "source": "orca-loop",
                        "event": "skipped_for_human",
                        "reason": reason,
                        "tool": "shell_exec",
                        "args": tool_call.get("args", {}),
                        "ok": False,
                    }
                )
                return {
                    "status": "skipped_for_human",
                    "hash": digest,
                    "reason": reason,
                    "tool_call": tool_call,
                }

        call_sig = json.dumps(tool_call, sort_keys=True)
        if (
            self.config.max_repeats > 0
            and len(self.recent_calls) >= self.config.max_repeats
            and all(s == call_sig for s in self.recent_calls[-self.config.max_repeats :])
        ):
            self.policy.audit.record(
                {"source": "orca-loop", "event": "loop_detected", "tool": tool_call.get("tool"), "args": tool_call.get("args", {}), "ok": False}
            )
            return {"status": "loop_detected", "hash": digest, "tool_call": tool_call}

        self.recent_calls.append(call_sig)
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
        """Loop until ``max_steps``, completion marker, ``once``, or Ctrl+C."""
        from pathlib import Path
        s_path = Path(self.config.session_path) if self.config.session_path else None
        if s_path and not self.seen_hashes and self.steps_executed == 0:
            saved = load_session(s_path)
            self.seen_hashes = saved["seen_hashes"]
            self.recent_calls = saved["recent_calls"]
            self.steps_executed = saved["steps_executed"]
        stop_reason = "max_steps"
        try:
            while self.steps_executed < self.config.max_steps:
                outcome = self.step()
                if s_path:
                    save_session(s_path, seen_hashes=self.seen_hashes, recent_calls=self.recent_calls, steps_executed=self.steps_executed)
                if outcome["status"] == "completed":
                    stop_reason = "completed"
                    break
                if self.config.once:
                    stop_reason = "once"
                    break
                if outcome["status"] in {"generating", "no_tool_call", "duplicate", "skipped_for_human", "loop_detected"}:
                    time.sleep(self.config.poll_interval_s)
        except KeyboardInterrupt:
            stop_reason = "interrupted"
        return {
            "stop_reason": stop_reason,
            "steps_executed": self.steps_executed,
            "seen_count": len(self.seen_hashes),
        }
