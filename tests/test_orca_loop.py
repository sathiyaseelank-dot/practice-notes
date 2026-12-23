import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_bridge.orca_loop import (
    OrcaAgentLoop,
    OrcaCLI,
    OrcaCLIError,
    OrcaLoopConfig,
    execute_in_orca_terminal,
    format_tool_result,
    hash_message,
    parse_tool_call,
)
from agent_bridge.policy import Policy


class FakeCompletedProcess:
    def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


class ParseAndFormatTest(unittest.TestCase):
    def test_parse_valid_tool_call(self):
        msg = 'Sure!\n```tool_call\n{"tool": "shell_exec", "args": {"command": "git status"}}\n```'
        parsed = parse_tool_call(msg)
        self.assertEqual(parsed, {"tool": "shell_exec", "args": {"command": "git status"}})

    def test_parse_defaults_missing_args_to_empty_dict(self):
        msg = '```TOOL_CALL\n{"tool": "file_list"}\n```'
        self.assertEqual(parse_tool_call(msg), {"tool": "file_list", "args": {}})

    def test_parse_returns_last_block_when_multiple_present(self):
        msg = (
            '```tool_call\n{"tool": "file_list"}\n```\n'
            'Actually:\n'
            '```tool_call\n{"tool": "file_read", "args": {"path": "README.md"}}\n```'
        )
        self.assertEqual(
            parse_tool_call(msg),
            {"tool": "file_read", "args": {"path": "README.md"}},
        )

    def test_parse_rejects_invalid_or_missing_blocks(self):
        self.assertIsNone(parse_tool_call("plain text response"))
        self.assertIsNone(parse_tool_call("```tool_call\n{bad json}\n```"))
        self.assertIsNone(parse_tool_call('```tool_call\n["not", "an", "object"]\n```'))
        self.assertIsNone(parse_tool_call('```tool_call\n{"args": {}}\n```'))
        self.assertIsNone(parse_tool_call('```tool_call\n{"tool": "file_list", "args": "nope"}\n```'))

    def test_hash_and_format_tool_result(self):
        self.assertEqual(hash_message("  hello  "), hash_message("hello"))
        formatted = format_tool_result({"ok": True, "stdout": "hi"})
        self.assertTrue(formatted.startswith("```tool_result\n"))
        self.assertTrue(formatted.endswith("\n```"))
        inner = formatted.split("\n", 1)[1].rsplit("\n```", 1)[0]
        self.assertEqual(json.loads(inner), {"ok": True, "stdout": "hi"})


class MockedOrcaCLITest(unittest.TestCase):
    def test_orca_cli_browser_and_terminal_commands(self):
        calls: list[tuple[list[str], str | None]] = []

        def fake_runner(cmd, input=None, capture_output=True, text=True, timeout=15.0):
            calls.append((cmd, input))
            if cmd[:3] == ["orca", "tab", "list"]:
                return FakeCompletedProcess(json.dumps({"result": {"tabs": [{"browserPageId": "page_1"}]}}))
            if cmd[:2] == ["orca", "eval"]:
                return FakeCompletedProcess(json.dumps({"result": {"value": "assistant reply"}}))
            if cmd[:2] == ["orca", "fill"]:
                return FakeCompletedProcess("")
            if cmd[:2] == ["orca", "click"]:
                return FakeCompletedProcess("")
            if cmd[:2] == ["orca", "keypress"]:
                return FakeCompletedProcess("")
            if cmd[:3] == ["orca", "terminal", "list"]:
                return FakeCompletedProcess(json.dumps({"result": {"terminals": [{"handle": "term_1"}]}}))
            if cmd[:3] == ["orca", "terminal", "send"]:
                return FakeCompletedProcess(json.dumps({"ok": True}))
            if cmd[:3] == ["orca", "terminal", "read"]:
                return FakeCompletedProcess(json.dumps({"result": {"terminal": {"tail": ["ok"], "nextCursor": 5}}}))
            return FakeCompletedProcess("", "unknown", returncode=1)

        orca = OrcaCLI(page="page_1", worktree="active", runner=fake_runner)
        self.assertEqual(orca.list_tabs(), [{"browserPageId": "page_1"}])
        self.assertEqual(orca.read_latest_message(), "assistant reply")
        orca.send_chat_message("hello\nworld", input_selector="#chat")
        orca.send_chat_message("btn", input_selector="#chat", submit_selector="#send")
        self.assertEqual(orca.list_terminals(), [{"handle": "term_1"}])
        orca.terminal_send("term_1", "echo hi", enter=True)
        term = orca.terminal_read("term_1", cursor=2)
        self.assertEqual(term["nextCursor"], 5)

        fill_calls = [(cmd, inp) for cmd, inp in calls if cmd[:2] == ["orca", "fill"]]
        self.assertEqual(fill_calls[0][1], "hello\nworld")
        self.assertIn("--value-stdin", fill_calls[0][0])
        self.assertIn("--page", fill_calls[0][0])
        self.assertTrue(any(cmd[:2] == ["orca", "keypress"] for cmd, _ in calls))
        self.assertTrue(any(cmd[:2] == ["orca", "click"] for cmd, _ in calls))

    def test_execute_in_orca_terminal_sentinel_and_truncation(self):
        sent: list[str] = []
        read_count = 0

        def fake_runner(cmd, input=None, capture_output=True, text=True, timeout=15.0):
            nonlocal read_count
            if cmd[:3] == ["orca", "terminal", "send"]:
                sent.append(cmd[cmd.index("--text") + 1])
                return FakeCompletedProcess(json.dumps({"ok": True}))
            if cmd[:3] == ["orca", "terminal", "read"]:
                read_count += 1
                if read_count == 1:
                    return FakeCompletedProcess(json.dumps({"result": {"terminal": {"tail": [], "nextCursor": 10}}}))
                sentinel = sent[0].split("echo ", 1)[1].split(":$?", 1)[0]
                tail = ["x" * 100, f"{sentinel}:0"]
                return FakeCompletedProcess(json.dumps({"result": {"terminal": {"tail": tail, "nextCursor": 12}}}))
            return FakeCompletedProcess("", "unexpected", returncode=1)

        orca = OrcaCLI(runner=fake_runner)
        result = execute_in_orca_terminal(
            orca,
            "term_1",
            "echo long",
            timeout_s=2.0,
            poll_interval_s=0.0,
            max_output_bytes=20,
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["stdout"].encode("utf-8")), 20)
        self.assertEqual(result["transport"], "terminal")


class OrcaAgentLoopTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmpdir.name)
        self.log_path = self.workspace / "audit.jsonl"
        self.policy = Policy(
            workspace=self.workspace,
            token="tok",
            log_path=self.log_path,
            mode="allowlist",
            max_output_bytes=32,
        )

    def tearDown(self):
        self.tmpdir.cleanup()

    def _make_fake_orca(self, messages: list[str], sent: list[str], terminals: list[dict] | None = None):
        idx = {"i": 0}

        class FakeOrca(OrcaCLI):
            def read_latest_message(self, selector: str = "") -> str:
                i = min(idx["i"], len(messages) - 1)
                idx["i"] += 1
                return messages[i]

            def send_chat_message(self, text: str, *, input_selector: str = "", submit_selector: str | None = None) -> None:
                sent.append(text)

            def list_terminals(self) -> list[dict]:
                return terminals if terminals is not None else []

        return FakeOrca()

    def test_deduplicates_by_message_hash(self):
        msg = '```tool_call\n{"tool": "echo", "args": {}}\n```'
        msg = '```tool_call\n{"tool": "file_list", "args": {"path": "."}}\n```'
        sent: list[str] = []
        orca = self._make_fake_orca([msg, msg], sent)
        loop = OrcaAgentLoop(self.policy, orca, OrcaLoopConfig(poll_interval_s=0.0))

        first = loop.step()
        second = loop.step()
        self.assertEqual(first["status"], "executed")
        self.assertEqual(second["status"], "duplicate")
        self.assertEqual(len(sent), 1)

    def test_policy_deny_and_allowlist_and_audit(self):
        blocked_msg = '```tool_call\n{"tool": "shell_exec", "args": {"command": "rm -rf /tmp/nope"}}\n```'
        sent: list[str] = []
        orca = self._make_fake_orca([blocked_msg], sent)
        loop = OrcaAgentLoop(self.policy, orca, OrcaLoopConfig(transport="local"))

        outcome = loop.step()
        self.assertEqual(outcome["status"], "executed")
        self.assertFalse(outcome["result"]["ok"])
        self.assertEqual(outcome["result"]["error_type"], "permission_denied")

        # Audit log recorded the blocked attempt
        entries = [json.loads(line) for line in self.log_path.read_text().splitlines()]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["source"], "orca-loop")
        self.assertFalse(entries[0]["ok"])

        # Deny mode blocks even allowlisted commands
        deny_policy = Policy(
            workspace=self.workspace,
            token="tok",
            log_path=self.log_path,
            mode="deny",
        )
        safe_msg = '```tool_call\n{"tool": "shell_exec", "args": {"command": "echo hi"}}\n```'
        deny_loop = OrcaAgentLoop(deny_policy, self._make_fake_orca([safe_msg], []), OrcaLoopConfig(transport="auto"))
        res = deny_loop.step()
        self.assertFalse(res["result"]["ok"])
        self.assertEqual(res["result"]["error_type"], "permission_denied")

    def test_auto_transport_falls_back_to_local_tools_with_truncation(self):
        msg = '```tool_call\n{"tool": "shell_exec", "args": {"command": "echo 0123456789012345678901234567890123456789"}}\n```'
        sent: list[str] = []
        orca = self._make_fake_orca([msg], sent, terminals=[])
        loop = OrcaAgentLoop(self.policy, orca, OrcaLoopConfig(transport="auto"))

        outcome = loop.step()
        self.assertTrue(outcome["result"]["ok"])
        self.assertTrue(outcome["result"]["truncated"])
        self.assertEqual(outcome["result"]["transport"], "local-fallback")
        self.assertEqual(len(sent), 1)

    def test_max_steps_cap(self):
        msgs = [
            f'```tool_call\n{{"tool": "file_list", "args": {{"path": ".", "_n": {i}}}}}\n```'
            for i in range(5)
        ]
        sent: list[str] = []
        orca = self._make_fake_orca(msgs, sent)
        loop = OrcaAgentLoop(self.policy, orca, OrcaLoopConfig(max_steps=2, poll_interval_s=0.0))

        summary = loop.run()
        self.assertEqual(summary["stop_reason"], "max_steps")
        self.assertEqual(summary["steps_executed"], 2)
        self.assertEqual(len(sent), 2)

    def test_clean_ctrl_c_stop(self):
        orca = self._make_fake_orca(["no tool call"], [])
        loop = OrcaAgentLoop(self.policy, orca, OrcaLoopConfig(max_steps=5, poll_interval_s=0.0))

        with patch.object(loop, "step", side_effect=KeyboardInterrupt):
            summary = loop.run()
        self.assertEqual(summary["stop_reason"], "interrupted")
        self.assertEqual(summary["steps_executed"], 0)


if __name__ == "__main__":
    unittest.main()
