"""JSON schemas describing the tools exposed by the local agent-tools bridge."""

from __future__ import annotations

from typing import Any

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
        "description": "Read a UTF-8 text file inside the workspace (optionally by line range).",
        "args": {
            "path": "string (required, relative to workspace)",
            "start_line": "integer (optional, 1-indexed inclusive)",
            "end_line": "integer (optional, 1-indexed inclusive)",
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
    {
        "name": "file_search",
        "description": "Search for a regex or text pattern across workspace files.",
        "args": {
            "pattern": "string (required, regex)",
            "path": "string (optional, default '.')",
            "glob": "string (optional, e.g. '*.py')",
            "max_results": "integer (optional, default 50)",
        },
    },
    {
        "name": "file_find",
        "description": "Find files matching a glob pattern up to max_depth.",
        "args": {
            "pattern": "string (optional, default '*')",
            "path": "string (optional, default '.')",
            "max_depth": "integer (optional, default 3)",
            "max_results": "integer (optional, default 100)",
        },
    },
    {
        "name": "file_mkdir",
        "description": "Create a directory inside the workspace.",
        "args": {"path": "string (required, relative to workspace)"},
    },
    {
        "name": "file_move",
        "description": "Move or rename a file/directory inside the workspace.",
        "args": {
            "src": "string (required)",
            "dst": "string (required)",
            "overwrite": "boolean (optional, default false)",
        },
    },
    {
        "name": "git_info",
        "description": "Run read-only git status, diff, or log.",
        "args": {
            "action": "string (required: status | diff | log)",
            "path": "string (optional, relative path)",
            "limit": "integer (optional, for log, default 10)",
        },
    },
    {
        "name": "run_tests",
        "description": "Run tests via unittest, pytest, cargo, or npm (default timeout 60s).",
        "args": {
            "runner": "string (optional: unittest | pytest | cargo | npm)",
            "target": "string (optional, relative path or module)",
            "timeout_s": "number (optional, default 60)",
        },
    },
    {
        "name": "http_fetch",
        "description": "Perform a GET/POST request against a loopback URL only.",
        "args": {
            "url": "string (required, loopback http/https only)",
            "method": "string (optional: GET | POST, default GET)",
            "body": "string (optional)",
            "headers": "object (optional)",
            "timeout_s": "number (optional, default 10)",
        },
    },
    {
        "name": "batch_exec",
        "description": "Run multiple read-only tool calls in one request (max 10).",
        "args": {"calls": "list of {tool, args} objects (required)"},
    },
]
