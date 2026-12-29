import tempfile
import unittest
from pathlib import Path

from agent_bridge.orca_loop import OrcaAgentLoop, OrcaLoopConfig
from agent_bridge.policy import Policy
from agent_bridge.session import is_task_complete, load_project_instructions, load_session, save_session


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name)
        self.log_path = self.workspace / ".agent-bridge" / "audit.jsonl"
        self.policy = Policy(workspace=self.workspace, token="tok", log_path=self.log_path, mode="allowlist")

    def tearDown(self):
        self.tmp.cleanup()

    def test_completion_markers_and_project_instructions(self):
        self.assertTrue(is_task_complete("All done. [TASK_DONE]"))
        self.assertTrue(is_task_complete("[TASK_COMPLETE]"))
        self.assertTrue(is_task_complete("<!-- TASK_DONE -->"))
        self.assertFalse(is_task_complete("Still working..."))

        self.assertEqual(load_project_instructions(self.workspace), "")
        (self.workspace / ".agents.md").write_text("# Rules\nKeep files short.", encoding="utf-8")
        self.assertIn("Keep files short", load_project_instructions(self.workspace))
        (self.workspace / "AGENTS.md").write_text("# Top Rules", encoding="utf-8")
        self.assertEqual(load_project_instructions(self.workspace), "# Top Rules")

    def test_save_and_resume_session_and_complete_stop(self):
        s_path = self.workspace / ".agent-bridge" / "session.json"
        save_session(s_path, seen_hashes={"h1"}, recent_calls=["c1"], steps_executed=1)
        loaded = load_session(s_path)
        self.assertEqual(loaded["seen_hashes"], {"h1"})
        self.assertEqual(loaded["recent_calls"], ["c1"])
        self.assertEqual(loaded["steps_executed"], 1)

        class FakeOrca:
            def is_generating(self) -> bool:
                return False

            def read_latest_message(self, selector: str = "") -> str:
                return "Finished everything! [TASK_DONE]"

            def send_chat_message(self, text: str, *, input_selector: str = "", submit_selector: str | None = None) -> None:
                pass

            def list_terminals(self) -> list[dict]:
                return []

        loop = OrcaAgentLoop(self.policy, FakeOrca(), OrcaLoopConfig(max_steps=5, session_path=str(s_path), poll_interval_s=0.0))
        summary = loop.run()
        self.assertEqual(summary["stop_reason"], "completed")
        self.assertEqual(summary["steps_executed"], 1)
        self.assertEqual(summary["seen_count"], 1)


if __name__ == "__main__":
    unittest.main()
