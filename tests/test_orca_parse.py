import json
import unittest

from agent_bridge.orca_loop import (
    format_tool_result,
    hash_message,
    parse_tool_call,
)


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


if __name__ == "__main__":
    unittest.main()
