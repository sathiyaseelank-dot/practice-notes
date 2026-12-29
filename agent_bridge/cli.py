"""CLI entrypoint for the local agent-tools bridge."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .orca_loop import (
    DEFAULT_INPUT_SELECTOR,
    DEFAULT_MESSAGE_SELECTOR,
    OrcaAgentLoop,
    OrcaCLI,
    OrcaLoopConfig,
)
from .policy import DEFAULT_ALLOWLIST, LOG_FILENAME, STATE_DIR_NAME, Policy, load_or_create_token
from .server import make_server
from .tools import execute_tool


def _interactive_confirm(command: str) -> bool:
    payload = json.dumps({"command": command}, ensure_ascii=False)
    print(f"[agent-bridge] APPROVAL_REQUIRED: {payload}", flush=True)
    try:
        answer = input(f"[agent-bridge] Allow shell command? {command!r} [y/N]: ")
    except EOFError:
        return False
    return answer.strip().lower() in {"y", "yes"}


def _build_policy(args: argparse.Namespace) -> Policy:
    workspace = Path(args.workspace).resolve()
    state_dir = workspace / STATE_DIR_NAME
    token = load_or_create_token(state_dir, explicit_token=args.token)
    log_path = Path(args.log_file).resolve() if args.log_file else state_dir / LOG_FILENAME
    allowlist = (
        tuple(item.strip() for item in args.allowlist.split(",") if item.strip())
        if args.allowlist is not None
        else DEFAULT_ALLOWLIST
    )
    allowed_origins = tuple(
        item.strip() for item in (args.allowed_origin or []) if item.strip()
    )
    return Policy(
        workspace=workspace,
        token=token,
        log_path=log_path,
        mode=args.mode,
        allowlist=allowlist,
        allowed_origins=allowed_origins,
        confirm_fn=_interactive_confirm if args.mode == "confirm" else None,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local agent-tools bridge")
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--workspace", default=".", help="Workspace root directory")
    common.add_argument("--mode", choices=["allowlist", "confirm", "deny", "full"], default="allowlist")
    common.add_argument("--allowlist", default=None, help="Comma-separated allowed command prefixes")
    common.add_argument("--token", default=None, help="Override local auth token")
    common.add_argument("--log-file", default=None, help="Path to JSONL audit log")
    common.add_argument("--allowed-origin", action="append", help="Exact CORS origin to allow")

    serve_p = sub.add_parser("serve", parents=[common], help="Start localhost HTTP server")
    serve_p.add_argument("--host", default="127.0.0.1")
    serve_p.add_argument("--port", type=int, default=8765)

    run_p = sub.add_parser("run", parents=[common], help="Execute a single tool call JSON")
    run_p.add_argument("payload", nargs="?", help='JSON string like \'{"tool":"file_list","args":{}}\'')

    token_p = sub.add_parser("token", parents=[common], help="Print or create the local auth token")

    orca_p = sub.add_parser(
        "orca-loop",
        parents=[common],
        help="Run the Orca embedded browser + terminal agent loop (no HTTP server)",
    )
    orca_p.add_argument("--page", default=None, help="Orca browser page id from `orca tab list --json`")
    orca_p.add_argument("--worktree", default=None, help="Orca worktree selector")
    orca_p.add_argument("--terminal", default=None, help="Orca terminal handle from `orca terminal list --json`")
    orca_p.add_argument(
        "--transport",
        choices=["auto", "terminal", "local"],
        default="auto",
        help="Command execution transport (default: auto = terminal with tools.py fallback)",
    )
    orca_p.add_argument("--message-selector", default=DEFAULT_MESSAGE_SELECTOR, help="CSS selector for AI messages")
    orca_p.add_argument("--input-selector", default=DEFAULT_INPUT_SELECTOR, help="CSS selector for chat input")
    orca_p.add_argument("--submit-selector", default=None, help="Optional CSS selector for submit button")
    orca_p.add_argument("--poll-interval", type=float, default=1.5, help="Seconds between polls")
    orca_p.add_argument("--command-timeout", type=float, default=30.0, help="Seconds before terminal command timeout")
    orca_p.add_argument("--max-steps", type=int, default=20, help="Maximum number of tool calls to execute")
    orca_p.add_argument("--resume", action="store_true", help="Resume state from .agent-bridge/session.json")
    orca_p.add_argument("--once", action="store_true", help="Run a single poll/execute cycle and exit")
    orca_p.add_argument("--dry-run", action="store_true", help="Parse tool calls without executing or submitting")

    args = parser.parse_args(argv)
    policy = _build_policy(args)

    if args.command == "token":
        print(policy.token)
        return 0

    if args.command == "run":
        raw = args.payload if args.payload is not None else sys.stdin.read()
        data = json.loads(raw)
        result = execute_tool(policy, data["tool"], data.get("args", {}), source="cli")
        print(json.dumps(result, indent=2))
        return 0 if result.get("ok") else 1

    if args.command == "serve":
        server = make_server(policy, host=args.host, port=args.port)
        print(f"agent-bridge listening on http://{args.host}:{server.server_port}")
        print(f"workspace: {policy.workspace}")
        print(f"mode: {policy.mode}")
        print(f"audit log: {policy.log_path}")
        print(f"token: {policy.token}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nShutting down...")
        finally:
            server.server_close()
        return 0

    if args.command == "orca-loop":
        orca = OrcaCLI(page=args.page, worktree=args.worktree)
        config = OrcaLoopConfig(
            message_selector=args.message_selector,
            input_selector=args.input_selector,
            submit_selector=args.submit_selector,
            terminal_handle=args.terminal,
            transport=args.transport,
            poll_interval_s=args.poll_interval,
            command_timeout_s=args.command_timeout,
            max_steps=args.max_steps,
            session_path=str(policy.workspace / STATE_DIR_NAME / "session.json") if args.resume else None,
            once=args.once,
            dry_run=args.dry_run,
        )
        loop = OrcaAgentLoop(policy=policy, orca=orca, config=config)
        print(f"agent-bridge orca-loop started (mode={policy.mode}, transport={config.transport}, max_steps={config.max_steps})")
        print(f"workspace: {policy.workspace}")
        print(f"audit log: {policy.log_path}")
        summary = loop.run()
        print(json.dumps(summary, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
