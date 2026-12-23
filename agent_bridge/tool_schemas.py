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
