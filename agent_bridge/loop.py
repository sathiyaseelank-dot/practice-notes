"""Automated tool-call loop between a web chat tab in Orca's browser and agent_bridge."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from .policy import DEFAULT_ALLOWLIST, LOG_FILENAME, STATE_DIR_NAME, Policy, load_or_create_token
from .tools import execute_tool

JSON_BLOCK_RE = re.compile(r"\{\s*\"tool\"\s*:\s*\"[^\"]+\"\s*,\s*\"args\"\s*:\s*\{.*?\}\s*\}", re.DOTALL)


def _run_orca(args: list[str], expect_json: bool = True) -> Any:
    proc = subprocess.run(
        ["orca-ide", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    if not expect_json:
        return proc.stdout
    return json.loads(proc.stdout)


def find_page_id(url_substring: str = "gemini.google.com") -> str:
    data = _run_orca(["tab", "list", "--json"])
    for tab in data.get("result", {}).get("tabs", []):
        if url_substring in (tab.get("url") or ""):
            return tab["browserPageId"]
    raise RuntimeError(f"No embedded browser tab matching {url_substring!r}")


def read_page_text(page_id: str) -> str:
    data = _run_orca(["exec", "--page", page_id, "--command", "read", "--json"])
    return data.get("result", {}).get("content", "")


def extract_latest_tool_call(text: str) -> dict[str, Any] | None:
    marker = "###### Gemini said"
    if marker in text:
        text = text.split(marker)[-1]
    matches = JSON_BLOCK_RE.findall(text)
    if not matches:
        return None
    candidate = matches[-1]
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, dict) and isinstance(parsed.get("tool"), str) and isinstance(parsed.get("args", {}), dict):
        return parsed
    return None


def find_prompt_ref(page_id: str) -> str:
    snap = _run_orca(["snapshot", "--page", page_id, "--interactive"], expect_json=False)
    for line in snap.splitlines():
        if 'textbox "Enter a prompt for Gemini"' in line or "textbox" in line and "prompt" in line.lower():
            m = re.search(r"\[ref=([a-zA-Z0-9]+)\]", line)
            if m:
                return f"@{m.group(1)}"
    raise RuntimeError("Could not find prompt textbox ref in snapshot")


def dismiss_signin_dialog_if_present(page_id: str) -> None:
    snap = _run_orca(["snapshot", "--page", page_id, "--interactive"], expect_json=False)
    for line in snap.splitlines():
        if 'button "Not now"' in line:
            m = re.search(r"\[ref=([a-zA-Z0-9]+)\]", line)
            if m:
                _run_orca(["click", "--page", page_id, "--element", f"@{m.group(1)}", "--json"])
                return


def send_tool_result(page_id: str, result: dict[str, Any]) -> None:
    ref = find_prompt_ref(page_id)
    message = "Tool result: " + json.dumps(result, ensure_ascii=False)
    _run_orca(["fill", "--page", page_id, "--element", ref, "--value", message, "--json"])
    _run_orca(["focus", "--page", page_id, "--element", ref, "--json"])
    _run_orca(["keypress", "--page", page_id, "--key", "Enter", "--json"])
    time.sleep(0.5)
    dismiss_signin_dialog_if_present(page_id)


def run_loop(
    policy: Policy,
    page_id: str,
    max_steps: int = 5,
    poll_interval_s: float = 2.0,
    reply_wait_s: float = 6.0,
) -> int:
    last_seen: str | None = None
    waiting_logged = False
    steps_run = 0

    while steps_run < max_steps:
        text = read_page_text(page_id)
        if "Stop response" in text:
            waiting_logged = False
            time.sleep(poll_interval_s)
            continue

        tool_call = extract_latest_tool_call(text)
        if tool_call is None:
            if not waiting_logged:
                print("[loop] Waiting for next JSON tool call from Gemini... (Ctrl+C to stop)")
                waiting_logged = True
            time.sleep(poll_interval_s)
            continue

        signature = json.dumps(tool_call, sort_keys=True)
        if signature == last_seen:
            time.sleep(poll_interval_s)
            continue

        waiting_logged = False
        last_seen = signature
        steps_run += 1
        print(f"[loop] Step {steps_run}/{max_steps}: {signature}")

        result = execute_tool(
            policy,
            tool_name=tool_call["tool"],
            args=tool_call.get("args", {}),
            source="browser-loop",
        )
        print(f"[loop] Result ok={result.get('ok')} exit_code={result.get('exit_code')}")

        send_tool_result(page_id, result)
        time.sleep(reply_wait_s)

    print(f"[loop] Reached max steps ({max_steps}).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Automate Gemini browser <-> agent_bridge loop")
    parser.add_argument("--workspace", default=".", help="Workspace root directory")
    parser.add_argument("--page", default=None, help="Orca browserPageId (auto-detected if omitted)")
    parser.add_argument("--url-match", default="gemini.google.com", help="URL substring for auto-detection")
    parser.add_argument("--mode", choices=["allowlist", "confirm", "deny"], default="allowlist")
    parser.add_argument("--max-steps", type=int, default=5)
    parser.add_argument("--poll-interval", type=float, default=2.0)
    parser.add_argument("--reply-wait", type=float, default=6.0)
    args = parser.parse_args(argv)

    workspace = Path(args.workspace).resolve()
    state_dir = workspace / STATE_DIR_NAME
    token = load_or_create_token(state_dir)
    policy = Policy(
        workspace=workspace,
        token=token,
        log_path=state_dir / LOG_FILENAME,
        mode=args.mode,
        allowlist=DEFAULT_ALLOWLIST,
    )
    page_id = args.page or find_page_id(args.url_match)
    print(f"[loop] Attached to page {page_id} (mode={args.mode}, max_steps={args.max_steps})")
    return run_loop(
        policy,
        page_id=page_id,
        max_steps=args.max_steps,
        poll_interval_s=args.poll_interval,
        reply_wait_s=args.reply_wait,
    )


if __name__ == "__main__":
    raise SystemExit(main())
