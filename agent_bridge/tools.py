"""Tool registry and implementations for the local agent-tools bridge."""

from __future__ import annotations

import subprocess
from typing import Any

from .policy import Policy

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "shell_exec",
        "description": "Execute a shell command inside the workspace (subject to policy).",
        "args": {
            "command": "string (required)",
            "cwd": "string (optional, relative to workspace)",
            "timeout_s": "number (optional, default 15)",
        },
    },
    {
        "name": "file_read",
        "description": "Read a UTF-8 text file inside the workspace.",
        "args": {
            "path": "string (required, relative to workspace)",
        },
    },
    {
        "name": "file_write",
        "description": "Write UTF-8 text content to a file inside the workspace.",
        "args": {
            "path": "string (required, relative to workspace)",
            "content": "string (required)",
        },
    },
    {
        "name": "file_list",
        "description": "List entries in a directory inside the workspace.",
        "args": {
            "path": "string (optional, default '.')",
        },
    },
    {
        "name": "file_patch",
        "description": "Replace an exact string occurrence inside a UTF-8 text file in the workspace.",
        "args": {
            "path": "string (required, relative to workspace)",
            "target": "string (required, exact text to replace)",
            "replacement": "string (required)",
        },
    },
    {
        "name": "file_delete",
        "description": "Delete a file inside the workspace.",
        "args": {
            "path": "string (required, relative to workspace)",
        },
    },
]


def _truncate(text: str, limit: int) -> tuple[str, bool]:
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= limit:
        return text, False
    return encoded[:limit].decode("utf-8", errors="replace"), True


def _tool_shell_exec(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    command = args.get("command")
    if not isinstance(command, str):
        raise ValueError("args.command must be a string")
    cwd_arg = args.get("cwd", ".")
    if not isinstance(cwd_arg, str):
        raise ValueError("args.cwd must be a string")
    cwd = policy.resolve_path(cwd_arg)
    timeout = float(args.get("timeout_s", policy.default_timeout_s))

    allowed, reason = policy.authorize_command(command)
    if not allowed:
        raise PermissionError(reason)

    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "error": f"Command timed out after {timeout}s",
            "reason": reason,
        }

    stdout, stdout_truncated = _truncate(proc.stdout, policy.max_output_bytes)
    stderr, stderr_truncated = _truncate(proc.stderr, policy.max_output_bytes)
    return {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "truncated": stdout_truncated or stderr_truncated,
        "reason": reason,
    }


def _tool_file_read(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    path_arg = args.get("path")
    if not isinstance(path_arg, str):
        raise ValueError("args.path must be a string")
    target = policy.resolve_path(path_arg)
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {path_arg}")
    content = target.read_text(encoding="utf-8", errors="replace")
    content, truncated = _truncate(content, policy.max_output_bytes)
    return {
        "ok": True,
        "path": str(target.relative_to(policy.workspace)),
        "content": content,
        "truncated": truncated,
    }


def _tool_file_write(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    path_arg = args.get("path")
    content = args.get("content")
    if not isinstance(path_arg, str):
        raise ValueError("args.path must be a string")
    if not isinstance(content, str):
        raise ValueError("args.content must be a string")
    target = policy.resolve_path(path_arg)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {
        "ok": True,
        "path": str(target.relative_to(policy.workspace)),
        "bytes_written": len(content.encode("utf-8")),
    }


def _tool_file_list(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    path_arg = args.get("path", ".")
    if not isinstance(path_arg, str):
        raise ValueError("args.path must be a string")
    target = policy.resolve_path(path_arg)
    if not target.is_dir():
        raise NotADirectoryError(f"Directory not found: {path_arg}")
    entries = []
    for item in sorted(target.iterdir(), key=lambda p: p.name):
        entries.append(
            {
                "name": item.name,
                "type": "dir" if item.is_dir() else "file",
                "size": item.stat().st_size if item.is_file() else None,
            }
        )
    return {
        "ok": True,
        "path": str(target.relative_to(policy.workspace)),
        "entries": entries,
    }


def _tool_file_patch(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    path_arg = args.get("path")
    target_text = args.get("target")
    replacement = args.get("replacement")
    if not isinstance(path_arg, str):
        raise ValueError("args.path must be a string")
    if not isinstance(target_text, str) or not target_text:
        raise ValueError("args.target must be a non-empty string")
    if not isinstance(replacement, str):
        raise ValueError("args.replacement must be a string")
    target = policy.resolve_path(path_arg)
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {path_arg}")
    content = target.read_text(encoding="utf-8", errors="replace")
    count = content.count(target_text)
    if count == 0:
        return {
            "ok": False,
            "error": "Target text not found in file",
            "path": str(target.relative_to(policy.workspace)),
        }
    updated = content.replace(target_text, replacement, 1)
    target.write_text(updated, encoding="utf-8")
    return {
        "ok": True,
        "path": str(target.relative_to(policy.workspace)),
        "replacements": 1,
    }


def _tool_file_delete(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    path_arg = args.get("path")
    if not isinstance(path_arg, str):
        raise ValueError("args.path must be a string")
    target = policy.resolve_path(path_arg)
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {path_arg}")
    rel = str(target.relative_to(policy.workspace))
    target.unlink()
    return {
        "ok": True,
        "path": rel,
        "deleted": True,
    }


TOOL_HANDLERS = {
    "shell_exec": _tool_shell_exec,
    "file_read": _tool_file_read,
    "file_write": _tool_file_write,
    "file_list": _tool_file_list,
    "file_patch": _tool_file_patch,
    "file_delete": _tool_file_delete,
}


def execute_tool(
    policy: Policy,
    tool_name: str,
    args: dict[str, Any] | None = None,
    source: str = "local",
) -> dict[str, Any]:
    args = args or {}
    if not isinstance(args, dict):
        result = {"ok": False, "error": "args must be a JSON object"}
        policy.audit.record({"source": source, "tool": tool_name, "ok": False, "error": result["error"]})
        return result

    handler = TOOL_HANDLERS.get(tool_name)
    if handler is None:
        result = {"ok": False, "error": f"Unknown tool: {tool_name}"}
        policy.audit.record({"source": source, "tool": tool_name, "ok": False, "error": result["error"]})
        return result

    try:
        result = handler(policy, args)
    except PermissionError as exc:
        result = {"ok": False, "error": str(exc), "error_type": "permission_denied"}
    except (ValueError, FileNotFoundError, NotADirectoryError) as exc:
        result = {"ok": False, "error": str(exc), "error_type": type(exc).__name__}
    except Exception as exc:  # pragma: no cover - defensive fallback
        result = {"ok": False, "error": f"Internal error: {exc}", "error_type": type(exc).__name__}

    policy.audit.record(
        {
            "source": source,
            "tool": tool_name,
            "args": args,
            "ok": bool(result.get("ok")),
            "error": result.get("error"),
            "exit_code": result.get("exit_code"),
        }
    )
    return result
