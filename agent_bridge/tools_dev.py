"""Developer tools: git_info, run_tests, http_fetch, batch_exec."""

from __future__ import annotations

import subprocess
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .policy import Policy, is_loopback_host

READ_ONLY_BATCH_TOOLS = {"file_read", "file_list", "file_search", "file_find", "git_info"}
MAX_BATCH_CALLS = 10


def _truncate(text: str, limit: int) -> tuple[str, bool]:
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= limit:
        return text, False
    return encoded[:limit].decode("utf-8", errors="replace"), True


def _tool_git_info(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    action = args.get("action")
    if action not in {"status", "diff", "log"}:
        raise ValueError("args.action must be one of: status, diff, log")
    path_arg = args.get("path")
    rel_path: str | None = None
    if path_arg is not None:
        if not isinstance(path_arg, str):
            raise ValueError("args.path must be a string")
        rel_path = str(policy.resolve_path(path_arg).relative_to(policy.workspace))

    if action == "status":
        cmd = ["git", "status", "--short", "--branch"]
    elif action == "diff":
        cmd = ["git", "diff"]
    else:
        limit = max(1, min(int(args.get("limit", 10)), 100))
        cmd = ["git", "log", f"-n{limit}", "--oneline"]
    if rel_path:
        cmd.extend(["--", rel_path])

    proc = subprocess.run(cmd, cwd=str(policy.workspace), capture_output=True, text=True, timeout=15)
    stdout, trunc_out = _truncate(proc.stdout, policy.max_output_bytes)
    stderr, trunc_err = _truncate(proc.stderr, policy.max_output_bytes)
    return {
        "ok": proc.returncode == 0,
        "action": action,
        "exit_code": proc.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "truncated": trunc_out or trunc_err,
    }


def _tool_run_tests(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    if policy.mode == "deny":
        raise PermissionError("Test execution is disabled (mode=deny)")
    runner = args.get("runner", "unittest")
    if runner not in {"unittest", "pytest", "cargo", "npm"}:
        raise ValueError("args.runner must be one of: unittest, pytest, cargo, npm")
    target = args.get("target")
    if target is not None and not isinstance(target, str):
        raise ValueError("args.target must be a string")
    timeout = float(args.get("timeout_s", 60.0))

    if runner == "unittest":
        cmd = ["python3", "-m", "unittest", target] if target else ["python3", "-m", "unittest", "discover", "-s", "tests"]
    elif runner == "pytest":
        cmd = ["python3", "-m", "pytest", target] if target else ["python3", "-m", "pytest"]
    elif runner == "cargo":
        cmd = ["cargo", "test", target] if target else ["cargo", "test"]
    else:
        cmd = ["npm", "test", "--", target] if target else ["npm", "test"]

    try:
        proc = subprocess.run(cmd, cwd=str(policy.workspace), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "runner": runner, "error": f"Tests timed out after {timeout}s"}

    stdout, trunc_out = _truncate(proc.stdout, policy.max_output_bytes)
    stderr, trunc_err = _truncate(proc.stderr, policy.max_output_bytes)
    return {
        "ok": proc.returncode == 0,
        "runner": runner,
        "exit_code": proc.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "truncated": trunc_out or trunc_err,
    }


def _tool_http_fetch(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    url = args.get("url")
    if not isinstance(url, str) or not url:
        raise ValueError("args.url must be a non-empty string")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Only http/https URLs are supported")
    if not parsed.hostname or not is_loopback_host(parsed.hostname):
        raise PermissionError(f"Only loopback hosts are allowed: {parsed.hostname!r}")

    method = str(args.get("method", "GET")).upper()
    if method not in {"GET", "POST"}:
        raise ValueError("args.method must be GET or POST")
    body = args.get("body")
    if body is not None and not isinstance(body, str):
        raise ValueError("args.body must be a string")
    headers = args.get("headers") or {}
    if not isinstance(headers, dict):
        raise ValueError("args.headers must be a JSON object")
    timeout = float(args.get("timeout_s", 10.0))

    data = body.encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers={str(k): str(v) for k, v in headers.items()}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            content, truncated = _truncate(raw, policy.max_output_bytes)
            return {
                "ok": 200 <= resp.status < 400,
                "status": resp.status,
                "headers": {k: v for k, v in list(resp.headers.items())[:20]},
                "body": content,
                "truncated": truncated,
            }
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        content, truncated = _truncate(raw, policy.max_output_bytes)
        return {"ok": False, "status": exc.code, "body": content, "truncated": truncated}
    except urllib.error.URLError as exc:
        return {"ok": False, "error": str(exc.reason)}


def _tool_batch_exec(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    from .tools import execute_tool

    calls = args.get("calls")
    if not isinstance(calls, list) or not calls:
        raise ValueError("args.calls must be a non-empty list")
    if len(calls) > MAX_BATCH_CALLS:
        raise ValueError(f"Batch exceeds maximum of {MAX_BATCH_CALLS} calls")

    results: list[dict[str, Any]] = []
    for item in calls:
        if not isinstance(item, dict) or not isinstance(item.get("tool"), str):
            results.append({"ok": False, "error": "Each call must be an object with a 'tool' string"})
            continue
        name = item["tool"]
        if name not in READ_ONLY_BATCH_TOOLS:
            results.append(
                {
                    "ok": False,
                    "tool": name,
                    "error": f"Tool not allowed in batch_exec: {name}",
                    "error_type": "permission_denied",
                }
            )
            continue
        res = execute_tool(policy, name, item.get("args", {}), source="batch_exec")
        results.append({"tool": name, **res})
    return {"ok": all(r.get("ok") for r in results), "results": results}


DEV_TOOL_HANDLERS = {
    "git_info": _tool_git_info,
    "run_tests": _tool_run_tests,
    "http_fetch": _tool_http_fetch,
    "batch_exec": _tool_batch_exec,
}
