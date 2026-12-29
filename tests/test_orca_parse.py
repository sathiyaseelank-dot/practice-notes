import json
import unittest

from agent_bridge.orca_loop import (
    format_tool_result,
    hash_message,
    parse_tool_call,
)
from agent_bridge.orca_parse import build_read_latest_js, should_auto_execute_bash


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

    def test_inferred_bash_block_and_smart_classifier(self):
        msg = "Let's check tests:\n```bash\ncargo test\n```"
        parsed = parse_tool_call(msg)
        self.assertEqual(parsed, {"tool": "shell_exec", "args": {"command": "cargo test"}, "_inferred": True})
        self.assertEqual(should_auto_execute_bash("cargo test", msg), (True, "safe_to_auto_run"))

        # Long-running server command should be skipped for the human
        srv_msg = "Start the server:\n```bash\ncd rust_adder\ncargo run -- serve\n```"
        ok, reason = should_auto_execute_bash("cd rust_adder\ncargo run -- serve", srv_msg)
        self.assertFalse(ok)
        self.assertEqual(reason, "interactive_or_long_running_command")

        # Human-directed prose should be skipped
        prose_msg = "For example, you can run this in your terminal:\n```bash\nls -la\n```"
        ok, reason = should_auto_execute_bash("ls -la", prose_msg)
        self.assertFalse(ok)
        self.assertEqual(reason, "prose_indicates_human_instruction")

        # JS reader preserves code block language decoration
        js = build_read_latest_js("model-response")
        self.assertIn(".code-block-decoration span", js)
        self.assertIn("code-block", js)


if __name__ == "__main__":
    unittest.main()
