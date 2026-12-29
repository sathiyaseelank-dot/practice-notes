"""Additional filesystem tools: file_search, file_find, file_move, file_mkdir."""

from __future__ import annotations

import fnmatch
import os
import re
import shutil
from pathlib import Path
from typing import Any

from .policy import Policy
from .safety import is_sensitive_path

IGNORED_DIRS = {".git", "target", "node_modules", "__pycache__", ".agent-bridge"}


def _iter_files(root: Path, workspace: Path, max_depth: int | None = None):
    if root.is_file():
        yield root
        return
    base_parts = len(root.relative_to(workspace).parts)
    if root == workspace:
        base_parts = 0
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        rel_parts = 0 if current == workspace else len(current.relative_to(workspace).parts)
        depth = rel_parts - base_parts
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
        if max_depth is not None and depth >= max_depth:
            dirnames[:] = []
        for name in sorted(filenames):
            yield current / name


def _tool_file_search(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    pattern = args.get("pattern")
    if not isinstance(pattern, str) or not pattern:
        raise ValueError("args.pattern must be a non-empty string")
    path_arg = args.get("path", ".")
    if not isinstance(path_arg, str):
        raise ValueError("args.path must be a string")
    glob_pat = args.get("glob")
    if glob_pat is not None and not isinstance(glob_pat, str):
        raise ValueError("args.glob must be a string")
    max_results = int(args.get("max_results", 50))
    if max_results < 1:
        raise ValueError("args.max_results must be >= 1")

    try:
        regex = re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"Invalid regex pattern: {exc}") from exc

    target = policy.resolve_path(path_arg)
    if not target.exists():
        raise FileNotFoundError(f"Path not found: {path_arg}")

    matches: list[dict[str, Any]] = []
    truncated = False
    for file_path in _iter_files(target, policy.workspace):
        if is_sensitive_path(file_path, policy.workspace):
            continue
        if glob_pat and not fnmatch.fnmatch(file_path.name, glob_pat):
            continue
        try:
            text = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = str(file_path.relative_to(policy.workspace))
        for line_no, line in enumerate(text.splitlines(), start=1):
            if regex.search(line):
                matches.append({"path": rel, "line": line_no, "text": line})
                if len(matches) >= max_results:
                    truncated = True
                    return {"ok": True, "matches": matches, "truncated": truncated}
    return {"ok": True, "matches": matches, "truncated": truncated}


def _tool_file_find(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    pattern = args.get("pattern", "*")
    if not isinstance(pattern, str) or not pattern:
        raise ValueError("args.pattern must be a non-empty string")
    path_arg = args.get("path", ".")
    if not isinstance(path_arg, str):
        raise ValueError("args.path must be a string")
    max_depth = args.get("max_depth", 3)
    if max_depth is not None:
        max_depth = int(max_depth)
        if max_depth < 0:
            raise ValueError("args.max_depth must be >= 0")
    max_results = int(args.get("max_results", 100))
    if max_results < 1:
        raise ValueError("args.max_results must be >= 1")

    target = policy.resolve_path(path_arg)
    if not target.is_dir():
        raise NotADirectoryError(f"Directory not found: {path_arg}")

    found: list[str] = []
    truncated = False
    name_pat = pattern.split("/")[-1]
    for file_path in _iter_files(target, policy.workspace, max_depth=max_depth):
        rel = str(file_path.relative_to(policy.workspace))
        if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(file_path.name, name_pat):
            found.append(rel)
            if len(found) >= max_results:
                truncated = True
                break
    return {"ok": True, "paths": sorted(found), "truncated": truncated}


def _tool_file_mkdir(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    path_arg = args.get("path")
    if not isinstance(path_arg, str) or not path_arg:
        raise ValueError("args.path must be a non-empty string")
    target = policy.resolve_path(path_arg)
    target.mkdir(parents=True, exist_ok=True)
    return {"ok": True, "path": str(target.relative_to(policy.workspace)), "created": True}


def _tool_file_move(policy: Policy, args: dict[str, Any]) -> dict[str, Any]:
    src_arg = args.get("src")
    dst_arg = args.get("dst")
    overwrite = bool(args.get("overwrite", False))
    if not isinstance(src_arg, str) or not src_arg:
        raise ValueError("args.src must be a non-empty string")
    if not isinstance(dst_arg, str) or not dst_arg:
        raise ValueError("args.dst must be a non-empty string")
    src = policy.resolve_path(src_arg)
    dst = policy.resolve_path(dst_arg)
    if not src.exists():
        raise FileNotFoundError(f"Source not found: {src_arg}")
    if dst.exists() and not overwrite:
        return {
            "ok": False,
            "error": f"Destination already exists: {dst_arg}",
            "error_type": "FileExistsError",
        }
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    return {
        "ok": True,
        "src": str(src.relative_to(policy.workspace)),
        "dst": str(dst.relative_to(policy.workspace)),
    }


FS_TOOL_HANDLERS = {
    "file_search": _tool_file_search,
    "file_find": _tool_file_find,
    "file_mkdir": _tool_file_mkdir,
    "file_move": _tool_file_move,
}
