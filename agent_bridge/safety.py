"""Safety helpers: sensitive file blocking, secret redaction, and per-tool checks."""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import Any

from .policy import Policy

SENSITIVE_NAME_PATTERNS = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "id_rsa",
    "id_rsa.*",
    "id_ed25519",
    "id_ed25519.*",
    "credentials.json",
)
SENSITIVE_REL_PATHS = {".agent-bridge/token"}

MUTATING_TOOLS = {"file_write", "file_patch", "file_delete", "file_move", "file_mkdir"}

_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._-]{16,}"),
    re.compile(
        r"(?i)((?:api[_-]?key|secret|access[_-]?token|auth[_-]?token|password|passwd)\s*[:=]\s*['\"]?)([^\s'\",}]{6,})"
    ),
)


def is_sensitive_path(target: Path, workspace: Path) -> bool:
    """Return True if ``target`` matches a protected secret/credential path."""
    try:
        rel = target.resolve().relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return True
    if rel in SENSITIVE_REL_PATHS:
        return True
    name = target.name.lower()
    return any(fnmatch.fnmatch(name, pat) for pat in SENSITIVE_NAME_PATTERNS)


def redact_secrets_text(text: str) -> str:
    """Mask common API keys, bearer tokens, and KEY=VALUE secrets in text."""
    out = text
    out = _SECRET_PATTERNS[0].sub("[REDACTED]", out)
    out = _SECRET_PATTERNS[1].sub("[REDACTED]", out)
    out = _SECRET_PATTERNS[2].sub("[REDACTED]", out)
    out = _SECRET_PATTERNS[3].sub(r"\1[REDACTED]", out)
    out = _SECRET_PATTERNS[4].sub(r"\1[REDACTED]", out)
    return out


def redact_secrets(value: Any) -> Any:
    """Recursively mask secrets in strings, lists, and dicts."""
    if isinstance(value, str):
        return redact_secrets_text(value)
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    if isinstance(value, dict):
        return {k: redact_secrets(v) for k, v in value.items()}
    return value


def check_tool_permission(policy: Policy, tool_name: str, args: dict[str, Any]) -> tuple[bool, str]:
    """Check per-tool mode rules and sensitive file path restrictions."""
    if policy.mode == "deny" and tool_name in MUTATING_TOOLS:
        return False, f"Tool {tool_name!r} is disabled (mode=deny)"

    path_keys = ("src", "dst") if tool_name == "file_move" else ("path",)
    if tool_name in {"file_read", "file_write", "file_patch", "file_delete", "file_move"}:
        for key in path_keys:
            raw = args.get(key)
            if isinstance(raw, str) and raw:
                target = policy.resolve_path(raw)
                if is_sensitive_path(target, policy.workspace):
                    return False, f"Access to sensitive file is blocked: {raw}"
    return True, "allowed"
