"""Parsing, hashing, and formatting helpers for the Orca agent loop."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

TOOL_CALL_RE = re.compile(
    r"```(?:tool_call|TOOL_CALL)\s*\n?(.*?)\n?```",
    re.DOTALL,
)
BASH_FENCE_RE = re.compile(
    r"```(?:bash|sh|shell)\s*\n(.*?)\n?```",
    re.DOTALL | re.IGNORECASE,
)
BASH_LABEL_RE = re.compile(
    r"(?:^|\n)(?:Bash|Shell|sh)\s*\n+([^\n`]+)",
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
- file_patch: {"path": "relative path", "target": "exact string", "replacement": "string"}
- file_delete: {"path": "relative path"}
- file_list: {"path": "relative path (default '.')"}

Wait for the `tool_result` block before continuing. Do not include multiple `tool_call` blocks in one message.
"""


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
    """Extract and validate the last tool call from text.

    Prefers fenced ```tool_call ... ``` blocks; falls back to the last bare
    JSON object containing a ``"tool"`` string, then to a fenced bash/sh block
    or rendered ``Bash\\n<cmd>`` snippet.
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
    if last_valid is not None:
        return last_valid

    bash_matches = BASH_FENCE_RE.findall(src)
    if bash_matches:
        cmd = bash_matches[-1].strip()
        if cmd:
            return {"tool": "shell_exec", "args": {"command": cmd}}
    label_matches = BASH_LABEL_RE.findall(src)
    if label_matches:
        cmd = label_matches[-1].strip()
        if cmd:
            return {"tool": "shell_exec", "args": {"command": cmd}}
    return None


def format_tool_result(result: dict[str, Any]) -> str:
    """Format a tool result dict as a fenced ``tool_result`` JSON block."""
    body = json.dumps(result, ensure_ascii=False, indent=2)
    return f"```tool_result\n{body}\n```"
