import json
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from agent_bridge.policy import Policy
from agent_bridge.tools import TOOL_HANDLERS, execute_tool


class ExtraToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name)
        self.log_path = self.workspace / ".agent-bridge" / "audit.jsonl"
        self.policy = Policy(workspace=self.workspace, token="tok", log_path=self.log_path, mode="allowlist")

        (self.workspace / "a.py").write_text("line1\nhello world\nline3\nline4\n", encoding="utf-8")
        (self.workspace / "sub").mkdir()
        (self.workspace / "sub" / "b.txt").write_text("hello sub\n", encoding="utf-8")
        (self.workspace / "node_modules").mkdir()
        (self.workspace / "node_modules" / "skip.py").write_text("hello skip\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_file_read_range_and_invalid_ranges(self):
        full = execute_tool(self.policy, "file_read", {"path": "a.py"})
        self.assertTrue(full["ok"])
        self.assertIn("line4", full["content"])

        sliced = execute_tool(self.policy, "file_read", {"path": "a.py", "start_line": 2, "end_line": 3})
        self.assertTrue(sliced["ok"])
        self.assertEqual(sliced["total_lines"], 4)
        self.assertEqual(sliced["start_line"], 2)
        self.assertEqual(sliced["end_line"], 3)
        self.assertEqual(sliced["content"], "hello world\nline3")

        bad_start = execute_tool(self.policy, "file_read", {"path": "a.py", "start_line": 0})
        bad_end = execute_tool(self.policy, "file_read", {"path": "a.py", "start_line": 3, "end_line": 2})
        self.assertFalse(bad_start["ok"])
        self.assertFalse(bad_end["ok"])

    def test_file_search_and_find(self):
        search = execute_tool(self.policy, "file_search", {"pattern": "hello", "glob": "*.py"})
        self.assertTrue(search["ok"])
        self.assertEqual(len(search["matches"]), 1)
        self.assertEqual(search["matches"][0]["path"], "a.py")
        self.assertEqual(search["matches"][0]["line"], 2)

        escape = execute_tool(self.policy, "file_search", {"pattern": "x", "path": "../"})
        self.assertFalse(escape["ok"])
        self.assertEqual(escape["error_type"], "permission_denied")

        found = execute_tool(self.policy, "file_find", {"pattern": "*.py"})
        self.assertTrue(found["ok"])
        self.assertEqual(found["paths"], ["a.py"])

    def test_file_mkdir_and_move_and_overwrite_refusal(self):
        mk = execute_tool(self.policy, "file_mkdir", {"path": "nested/dir"})
        self.assertTrue(mk["ok"])
        self.assertTrue((self.workspace / "nested" / "dir").is_dir())

        mv = execute_tool(self.policy, "file_move", {"src": "sub/b.txt", "dst": "nested/dir/b.txt"})
        self.assertTrue(mv["ok"])
        self.assertTrue((self.workspace / "nested" / "dir" / "b.txt").is_file())

        (self.workspace / "c.txt").write_text("new", encoding="utf-8")
        refused = execute_tool(self.policy, "file_move", {"src": "c.txt", "dst": "nested/dir/b.txt"})
        self.assertFalse(refused["ok"])
        self.assertEqual(refused["error_type"], "FileExistsError")

        esc = execute_tool(self.policy, "file_move", {"src": "c.txt", "dst": "../outside.txt"})
        self.assertFalse(esc["ok"])
        self.assertEqual(esc["error_type"], "permission_denied")

    def test_git_info(self):
        subprocess.run(["git", "init"], cwd=self.workspace, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=self.workspace, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.workspace, check=True)
        subprocess.run(["git", "add", "a.py"], cwd=self.workspace, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=self.workspace, check=True, capture_output=True)

        st = execute_tool(self.policy, "git_info", {"action": "status"})
        self.assertTrue(st["ok"])
        lg = execute_tool(self.policy, "git_info", {"action": "log", "limit": 5})
        self.assertTrue(lg["ok"])
        self.assertIn("init", lg["stdout"])
        df = execute_tool(self.policy, "git_info", {"action": "diff"})
        self.assertTrue(df["ok"])
        bad = execute_tool(self.policy, "git_info", {"action": "push"})
        self.assertFalse(bad["ok"])

    def test_run_tests_deny_and_invalid_runner(self):
        deny = Policy(workspace=self.workspace, token="tok", log_path=self.log_path, mode="deny")
        res = execute_tool(deny, "run_tests", {"runner": "unittest"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_type"], "permission_denied")

        bad = execute_tool(self.policy, "run_tests", {"runner": "unknown"})
        self.assertFalse(bad["ok"])

    def test_batch_exec(self):
        ok_batch = execute_tool(
            self.policy,
            "batch_exec",
            {"calls": [{"tool": "file_list", "args": {"path": "."}}, {"tool": "file_read", "args": {"path": "a.py"}}]},
        )
        self.assertTrue(ok_batch["ok"])
        self.assertEqual(len(ok_batch["results"]), 2)

        bad_batch = execute_tool(
            self.policy,
            "batch_exec",
            {"calls": [{"tool": "file_delete", "args": {"path": "a.py"}}]},
        )
        self.assertFalse(bad_batch["ok"])
        self.assertEqual(bad_batch["results"][0]["error_type"], "permission_denied")
        self.assertTrue((self.workspace / "a.py").is_file())

    def test_http_fetch_loopback_and_block_external(self):
        ext = execute_tool(self.policy, "http_fetch", {"url": "https://example.com"})
        self.assertFalse(ext["ok"])
        self.assertEqual(ext["error_type"], "permission_denied")

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"hello loopback")

            def log_message(self, format, *args):
                return

        server = HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            res = execute_tool(self.policy, "http_fetch", {"url": f"http://127.0.0.1:{port}/"})
            self.assertTrue(res["ok"])
            self.assertEqual(res["status"], 200)
            self.assertEqual(res["body"], "hello loopback")
        finally:
            server.shutdown()
            server.server_close()

        for name in ("file_search", "file_find", "file_mkdir", "file_move", "git_info", "run_tests", "http_fetch", "batch_exec"):
            self.assertIn(name, TOOL_HANDLERS)


if __name__ == "__main__":
    unittest.main()
