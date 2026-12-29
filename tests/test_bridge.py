import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from agent_bridge.policy import Policy
from agent_bridge.server import make_server
from agent_bridge.tools import execute_tool


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmpdir.name)
        self.log_path = self.workspace / "audit.jsonl"
        self.token = "test-secret-token"
        self.policy = Policy(
            workspace=self.workspace,
            token=self.token,
            log_path=self.log_path,
            mode="allowlist",
        )
        self.server = make_server(self.policy, host="127.0.0.1", port=0)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmpdir.cleanup()

    def _post(self, path, payload, token=None):
        headers = {"Content-Type": "application/json"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        req = Request(
            self.url + path,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        return urlopen(req)

    def test_refuses_non_loopback_bind(self):
        with self.assertRaises(ValueError):
            make_server(self.policy, host="0.0.0.0", port=0)

    def test_health_is_accessible_without_token(self):
        with urlopen(self.url + "/health") as resp:
            data = json.load(resp)
            self.assertTrue(data["ok"])
            self.assertEqual(data["mode"], "allowlist")

    def test_execute_requires_valid_token(self):
        with self.assertRaises(HTTPError) as caught:
            self._post("/execute", {"tool": "file_list", "args": {}}, token="wrong")
        self.assertEqual(caught.exception.code, 401)
        caught.exception.close()

    def test_file_write_read_list_roundtrip(self):
        with self._post(
            "/execute",
            {"tool": "file_write", "args": {"path": "notes/hello.txt", "content": "hi"}},
            token=self.token,
        ) as resp:
            self.assertTrue(json.load(resp)["ok"])

        with self._post(
            "/execute",
            {"tool": "file_read", "args": {"path": "notes/hello.txt"}},
            token=self.token,
        ) as resp:
            data = json.load(resp)
            self.assertTrue(data["ok"])
            self.assertEqual(data["content"], "hi")

        with self._post(
            "/execute",
            {"tool": "file_list", "args": {"path": "notes"}},
            token=self.token,
        ) as resp:
            entries = json.load(resp)["entries"]
            self.assertEqual([e["name"] for e in entries], ["hello.txt"])

    def test_path_traversal_is_blocked(self):
        with self.assertRaises(HTTPError) as caught:
            self._post(
                "/execute",
                {"tool": "file_read", "args": {"path": "../secret.txt"}},
                token=self.token,
            )
        self.assertEqual(caught.exception.code, 403)
        caught.exception.close()

    def test_shell_allowlist_allows_safe_and_blocks_unsafe(self):
        with self._post(
            "/execute",
            {"tool": "shell_exec", "args": {"command": "echo hello"}},
            token=self.token,
        ) as resp:
            data = json.load(resp)
            self.assertTrue(data["ok"])
            self.assertEqual(data["stdout"].strip(), "hello")

        with self.assertRaises(HTTPError) as caught:
            self._post(
                "/execute",
                {"tool": "shell_exec", "args": {"command": "rm -rf /tmp/nope"}},
                token=self.token,
            )
        self.assertEqual(caught.exception.code, 403)
        caught.exception.close()

        # Shell chaining operators are rejected even when prefix is allowlisted
        res = execute_tool(self.policy, "shell_exec", {"command": "echo ok ; id"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_type"], "permission_denied")

    def test_full_mode_allows_arbitrary_commands(self):
        full_policy = Policy(
            workspace=self.workspace,
            token=self.token,
            log_path=self.log_path,
            mode="full",
        )
        res = execute_tool(full_policy, "shell_exec", {"command": "echo a ; echo b"})
        self.assertTrue(res["ok"])
        self.assertIn("a", res["stdout"])
        self.assertIn("b", res["stdout"])

    def test_audit_log_records_events(self):
        execute_tool(self.policy, "file_list", {"path": "."}, source="test")
        lines = [json.loads(line) for line in self.log_path.read_text().splitlines()]
        self.assertTrue(any(entry.get("tool") == "file_list" and entry.get("ok") for entry in lines))


if __name__ == "__main__":
    unittest.main()
