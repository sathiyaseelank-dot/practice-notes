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
    "[data-message-author-role='assistant'], [data-chatgpt-assistant-response], "
    ".assistant-message, .message-assistant, model-response"
)
DEFAULT_INPUT_SELECTOR = "div[role='textbox'][contenteditable='true'], textarea"

HUMAN_CMD_RE = re.compile(
    r"(?:"
    r"\bcargo\s+run\b.*\bserve\b"
    r"|\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:dev|start|serve|watch)\b"
    r"|\b(?:http\.server|uvicorn|gunicorn|flask\s+run|vite|next\s+dev)\b"
    r"|\b(?:vim|nano|less|more|top|htop|ssh|tmux|screen)\b"
    r"|\btail\s+-f\b"
    r"|<[a-zA-Z0-9_-]+>"
    r")",
    re.IGNORECASE,
)
HUMAN_CONTEXT_RE = re.compile(
    r"(?:"
    r"\bfor\s+example\b|\bexample:"
    r"|\byou\s+can\s+run\b|\brun\s+this\s+(?:yourself|manually|in\s+your\s+terminal)\b"
    r"|\bin\s+(?:your|another|a\s+separate)\s+terminal\b"
    r"|\bopen\s+a\s+terminal\b|\bmanual(?:ly)?\b"
    r"|\bkeep\s+(?:it|this|the\s+server)\s+running\b"
    r")",
    re.IGNORECASE,
)


def build_read_latest_js(selector: str) -> str:
    """Build the JS expression that reads the latest message and preserves fenced code blocks."""
    selector_js = json.dumps(selector)
    return (
        "(() => {"
        f" const els = document.querySelectorAll({selector_js});"
        " if (els.length === 0) return '';"
        " const el = els[els.length - 1];"
        " const pres = el.querySelectorAll('pre');"
        " const prose = (el.innerText || el.textContent || '').trim();"
        " if (pres.length === 0) return prose;"
        " const pre = pres[pres.length - 1];"
        " const raw = (pre.textContent || '').trim();"
        " if (!raw) return prose;"
        " if (raw.startsWith('{') && raw.endsWith('}')) return raw;"
        " const box = pre.closest('code-block, .formatted-code-block-internal-container');"
        " const lblEl = box ? box.querySelector('.code-block-decoration span') : null;"
        " const lang = lblEl ? (lblEl.textContent || '').trim().toLowerCase() : '';"
        " const fence = lang ? '```' + lang + '\\n' + raw + '\\n```' : '```\\n' + raw + '\\n```';"
        " return prose + '\\n\\n' + fence;"
        "})()"
    )


def build_tag_visible_input_js(selector: str) -> str:
    """Build the JS expression that marks the last visible input with a temp attribute."""
    return (
        "(() => {"
        " document.querySelectorAll('[data-agent-bridge-input]').forEach(e => e.removeAttribute('data-agent-bridge-input'));"
        f" const c = Array.from(document.querySelectorAll({json.dumps(selector)}))"
        "   .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; });"
        " const t = c[c.length - 1];"
        " if (t) t.setAttribute('data-agent-bridge-input', '1');"
        " return Boolean(t);"
        "})()"
    )


def should_auto_execute_bash(command: str, context: str = "") -> tuple[bool, str]:
    """Return (allowed, reason) deciding if a fallback Bash block is meant to auto-run."""
    cmd = (command or "").strip()
    if not cmd:
        return False, "empty_command"
    if HUMAN_CMD_RE.search(cmd):
        return False, "interactive_or_long_running_command"
    # Strip fenced blocks before scanning prose so command words don't trigger context rules.
    prose = BASH_FENCE_RE.sub("", context or "")
    if HUMAN_CONTEXT_RE.search(prose):
        return False, "prose_indicates_human_instruction"
    return True, "safe_to_auto_run"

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
            return {"tool": "shell_exec", "args": {"command": cmd}, "_inferred": True}
    label_matches = BASH_LABEL_RE.findall(src)
    if label_matches:
        cmd = label_matches[-1].strip()
        if cmd:
            return {"tool": "shell_exec", "args": {"command": cmd}, "_inferred": True}
    return None


def format_tool_result(result: dict[str, Any]) -> str:
    """Format a tool result dict as a fenced ``tool_result`` JSON block."""
    body = json.dumps(result, ensure_ascii=False, indent=2)
    return f"```tool_result\n{body}\n```"
