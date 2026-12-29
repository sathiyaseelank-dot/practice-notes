import json
import tempfile
import unittest
from pathlib import Path

from agent_bridge.orca_loop import OrcaAgentLoop, OrcaLoopConfig
from agent_bridge.policy import Policy
from agent_bridge.safety import is_sensitive_path, redact_secrets
from agent_bridge.tools import execute_tool


class SafetyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name)
        self.log_path = self.workspace / ".agent-bridge" / "audit.jsonl"
        self.policy = Policy(workspace=self.workspace, token="tok", log_path=self.log_path, mode="allowlist")
        (self.workspace / ".env").write_text("API_KEY=supersecretvalue\n", encoding="utf-8")
        (self.workspace / "server.key").write_text("PRIVATE KEY", encoding="utf-8")
        (self.workspace / ".agent-bridge" / "token").write_text("tok\n", encoding="utf-8")
        (self.workspace / "notes.txt").write_text("token is sk-1234567890abcdefghijklmnop\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_sensitive_file_blocking(self):
        self.assertTrue(is_sensitive_path(self.workspace / ".env", self.workspace))
        self.assertTrue(is_sensitive_path(self.workspace / ".env.local", self.workspace))
        self.assertTrue(is_sensitive_path(self.workspace / "server.key", self.workspace))
        self.assertTrue(is_sensitive_path(self.workspace / "id_rsa", self.workspace))
        self.assertTrue(is_sensitive_path(self.workspace / "credentials.json", self.workspace))
        self.assertTrue(is_sensitive_path(self.workspace / ".agent-bridge" / "token", self.workspace))
        self.assertFalse(is_sensitive_path(self.workspace / "notes.txt", self.workspace))

        for path in (".env", "server.key", ".agent-bridge/token"):
            res = execute_tool(self.policy, "file_read", {"path": path})
            self.assertFalse(res["ok"])
            self.assertEqual(res["error_type"], "permission_denied")

        wr = execute_tool(self.policy, "file_write", {"path": ".env.prod", "content": "x=1"})
        self.assertFalse(wr["ok"])
        self.assertEqual(wr["error_type"], "permission_denied")

        # file_search silently skips sensitive files
        search = execute_tool(self.policy, "file_search", {"pattern": "supersecretvalue"})
        self.assertTrue(search["ok"])
        self.assertEqual(search["matches"], [])

    def test_secret_masking(self):
        sample = {
            "stdout": "Bearer abcdefghijklmnopqrstuvwxyz123456 sk-1234567890abcdefghijklmnop",
            "nested": ["ghp_1234567890abcdefghij", "API_KEY=my_secret_key_123", "PASSWORD=hunter2"],
        }
        redacted = redact_secrets(sample)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz123456", redacted["stdout"])
        self.assertNotIn("sk-1234567890abcdefghijklmnop", redacted["stdout"])
        self.assertNotIn("ghp_1234567890abcdefghij", redacted["nested"][0])
        self.assertNotIn("my_secret_key_123", redacted["nested"][1])
        self.assertNotIn("hunter2", redacted["nested"][2])

        res = execute_tool(self.policy, "file_read", {"path": "notes.txt"})
        self.assertTrue(res["ok"])
        self.assertIn("[REDACTED]", res["content"])
        self.assertNotIn("sk-1234567890abcdefghijklmnop", res["content"])

    def test_deny_mode_blocks_mutating_tools(self):
        deny = Policy(workspace=self.workspace, token="tok", log_path=self.log_path, mode="deny")
        for tool, args in (
            ("file_write", {"path": "x.txt", "content": "hi"}),
            ("file_delete", {"path": "notes.txt"}),
            ("file_mkdir", {"path": "dir"}),
            ("file_move", {"src": "notes.txt", "dst": "notes2.txt"}),
        ):
            res = execute_tool(deny, tool, args)
            self.assertFalse(res["ok"])
            self.assertEqual(res["error_type"], "permission_denied")

    def test_loop_detection_stops_repeated_identical_calls(self):
        sent: list[str] = []
        msgs = [
            f'Attempt {i}\n```tool_call\n{{"tool": "file_list", "args": {{"path": "."}}}}\n```'
            for i in range(4)
        ]

        class FakeOrca:
            def __init__(self):
                self.i = 0

            def is_generating(self) -> bool:
                return False

            def read_latest_message(self, selector: str = "") -> str:
                msg = msgs[min(self.i, len(msgs) - 1)]
                self.i += 1
                return msg

            def send_chat_message(self, text: str, *, input_selector: str = "", submit_selector: str | None = None) -> None:
                sent.append(text)

            def list_terminals(self) -> list[dict]:
                return []

        loop = OrcaAgentLoop(self.policy, FakeOrca(), OrcaLoopConfig(max_repeats=3, poll_interval_s=0.0))
        outcomes = [loop.step()["status"] for _ in range(4)]
        self.assertEqual(outcomes, ["executed", "executed", "executed", "loop_detected"])
        self.assertEqual(len(sent), 3)

        events = [json.loads(line) for line in self.log_path.read_text().splitlines()]
        self.assertTrue(any(e.get("event") == "loop_detected" for e in events))


if __name__ == "__main__":
    unittest.main()
