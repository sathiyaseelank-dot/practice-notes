"""Localhost-only HTTP server for the agent-tools bridge."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .policy import Policy, is_loopback_host
from .tools import TOOL_SCHEMAS, execute_tool


def make_handler(policy: Policy):
    class BridgeHandler(BaseHTTPRequestHandler):
        def _apply_cors(self) -> None:
            origin = self.headers.get("Origin")
            if origin and origin in policy.allowed_origins:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

        def _reply(self, status: int, body: dict) -> None:
            data = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self._apply_cors()
            self.end_headers()
            self.wfile.write(data)

        def _extract_token(self) -> str | None:
            auth = self.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                return auth[len("Bearer ") :].strip()
            return self.headers.get("X-Agent-Bridge-Token")

        def _require_auth(self) -> bool:
            if policy.verify_token(self._extract_token()):
                return True
            policy.audit.record(
                {
                    "source": "http",
                    "event": "auth_failed",
                    "path": self.path,
                    "client": self.client_address[0],
                }
            )
            self._reply(401, {"ok": False, "error": "Unauthorized"})
            return False

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._apply_cors()
            self.end_headers()

        def do_GET(self) -> None:
            if self.path == "/health":
                self._reply(200, {"ok": True, "mode": policy.mode})
                return
            if self.path == "/tools":
                if not self._require_auth():
                    return
                self._reply(200, {"ok": True, "tools": TOOL_SCHEMAS})
                return
            self._reply(404, {"ok": False, "error": "Not found"})

        def do_POST(self) -> None:
            if self.path != "/execute":
                self._reply(404, {"ok": False, "error": "Not found"})
                return
            if not self._require_auth():
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length))
            except (ValueError, json.JSONDecodeError):
                self._reply(400, {"ok": False, "error": "Invalid JSON body"})
                return
            if not isinstance(payload, dict) or not isinstance(payload.get("tool"), str):
                self._reply(400, {"ok": False, "error": "Send JSON with a 'tool' string field"})
                return
            result = execute_tool(
                policy,
                tool_name=payload["tool"],
                args=payload.get("args", {}),
                source="http",
            )
            status = 200 if result.get("ok") else (
                403 if result.get("error_type") == "permission_denied" else 400
            )
            self._reply(status, result)

        def log_message(self, format: str, *args) -> None:
            pass

    return BridgeHandler


def make_server(
    policy: Policy,
    host: str = "127.0.0.1",
    port: int = 8765,
    allow_remote: bool = False,
) -> ThreadingHTTPServer:
    if not allow_remote and not is_loopback_host(host):
        raise ValueError(
            f"Refusing to bind to non-loopback host {host!r} without explicit allow_remote=True"
        )
    return ThreadingHTTPServer((host, port), make_handler(policy))
