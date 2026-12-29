"""Safety policy, token management, path confinement, and audit logging."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import shlex
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

DEFAULT_ALLOWLIST = (
    "ls",
    "pwd",
    "cat",
    "head",
    "tail",
    "wc",
    "grep",
    "find",
    "echo",
    "git status",
    "git diff",
    "git log",
    "python3 -m unittest",
    "python3 -m pytest",
    "pytest",
    "npm test",
    "orca",
)

STATE_DIR_NAME = ".agent-bridge"
TOKEN_FILENAME = "token"
LOG_FILENAME = "audit.jsonl"


def is_loopback_host(host: str) -> bool:
    return host in {"127.0.0.1", "localhost", "::1"}


def load_or_create_token(state_dir: Path, explicit_token: str | None = None) -> str:
    if explicit_token:
        return explicit_token.strip()
    env_token = os.environ.get("AGENT_BRIDGE_TOKEN", "").strip()
    if env_token:
        return env_token
    state_dir.mkdir(parents=True, exist_ok=True)
    token_path = state_dir / TOKEN_FILENAME
    if token_path.exists():
        token = token_path.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = secrets.token_urlsafe(32)
    token_path.write_text(token + "\n", encoding="utf-8")
    try:
        os.chmod(token_path, 0o600)
    except OSError:
        pass
    return token


class AuditLogger:
    """Append-only JSONL audit log for every tool request and decision."""

    def __init__(self, log_path: Path):
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, event: dict[str, Any]) -> None:
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            **event,
        }
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def command_matches_allowlist(command: str, allowlist: tuple[str, ...]) -> bool:
    try:
        tokens = shlex.split(command)
    except ValueError:
        return False
    if not tokens:
        return False
    # Reject shell control operators in allowlist mode.
    forbidden = {";", "&&", "||", "|", ">", ">>", "<", "$(", "`"}
    if any(tok in forbidden or any(op in tok for op in ("`", "$(")) for tok in tokens):
        return False
    for entry in allowlist:
        allowed_tokens = shlex.split(entry)
        if tokens[: len(allowed_tokens)] == allowed_tokens:
            return True
    return False


@dataclass
class Policy:
    workspace: Path
    token: str
    log_path: Path
    mode: str = "allowlist"  # "allowlist" | "confirm" | "deny" | "full"
    allowlist: tuple[str, ...] = DEFAULT_ALLOWLIST
    max_output_bytes: int = 64 * 1024
    default_timeout_s: float = 15.0
    allowed_origins: tuple[str, ...] = ()
    confirm_fn: Callable[[str], bool] | None = None
    audit: AuditLogger = field(init=False)

    def __post_init__(self) -> None:
        self.workspace = self.workspace.resolve()
        if self.mode not in {"allowlist", "confirm", "deny", "full"}:
            raise ValueError(f"Unsupported mode: {self.mode}")
        self.audit = AuditLogger(self.log_path)

    def verify_token(self, provided: str | None) -> bool:
        if not provided:
            return False
        return hmac.compare_digest(provided, self.token)

    def resolve_path(self, raw_path: str) -> Path:
        candidate = (self.workspace / raw_path).resolve()
        try:
            candidate.relative_to(self.workspace)
        except ValueError as exc:
            raise PermissionError(f"Path escapes workspace root: {raw_path}") from exc
        return candidate

    def authorize_command(self, command: str) -> tuple[bool, str]:
        if not command or not command.strip():
            return False, "Empty command"
        if self.mode == "deny":
            return False, "Shell execution is disabled (mode=deny)"
        if self.mode == "full":
            return True, "allowed_by_full_access"
        if self.mode == "allowlist":
            if command_matches_allowlist(command, self.allowlist):
                return True, "allowed_by_allowlist"
            return False, f"Command not in allowlist: {command!r}"
        # mode == "confirm"
        if command_matches_allowlist(command, self.allowlist):
            return True, "allowed_by_allowlist"
        if self.confirm_fn is None:
            return False, "Interactive confirmation required but unavailable"
        if self.confirm_fn(command):
            return True, "approved_by_user"
        return False, "Denied by user"
