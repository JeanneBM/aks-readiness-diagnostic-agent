"""Operational checks only; no real held-out cases or preparer calls are made."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from experiments.phase4_irreplaceability import prepare_authors as prep


def stream(session="session", model="claude-sonnet-example", tools=None, tool_use=False):
    return [
        {"type": "system", "subtype": "init", "session_id": session,
         "model": model, "tools": tools or [], "mcp_servers": []},
        {"type": "assistant", "message": {"content": (
            [{"type": "tool_use", "name": "Read"}] if tool_use else [{"type": "text", "text": "{}"}])}},
        {"type": "result", "subtype": "success", "is_error": False,
         "session_id": session, "result": "{}", "total_cost_usd": 0},
    ]


class PreparerIsolationTests(unittest.TestCase):
    def parse(self, messages):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "stream.jsonl"
            p.write_text("\n".join(json.dumps(m) for m in messages), encoding="utf-8")
            return prep.parse_response(p, "session", "sonnet")

    def test_tools_or_tool_use_are_rejected_even_when_text_is_valid(self):
        for messages in (stream(tools=["Read"]), stream(tool_use=True)):
            with self.subTest(messages=messages):
                with self.assertRaisesRegex(ValueError, "tools|tool"):
                    self.parse(messages)

    def test_changed_session_and_substituted_model_are_rejected(self):
        for messages in (stream(session="different"), stream(model="claude-opus-example")):
            with self.subTest(messages=messages):
                with self.assertRaises(ValueError):
                    self.parse(messages)

    def test_valid_text_is_preserved_without_rewriting(self):
        messages = stream()
        messages[-1]["result"] = '  {"example": true}  '
        text, metadata = self.parse(messages)
        self.assertEqual(text, '  {"example": true}  ')
        self.assertEqual(metadata["tool_calls"], 0)

    def test_rendered_cards_use_only_the_frozen_assignment(self):
        for author in prep.AUTHORS:
            card = prep.prompt_for(author)
            language, port, path, controls, _ = prep.build.ASSIGNMENTS[author]
            self.assertIn(f'"author": "{author}"', card)
            self.assertIn(f"{language};", card)
            self.assertIn(str(port), card)
            self.assertIn(path, card)
            for name in controls:
                self.assertIn(f'"{name}":', card)
            for placeholder in ("author", "language", "probe_port", "probe_path", "control_cases"):
                self.assertNotIn("{" + placeholder + "}", card)

    def test_two_validation_corrections_resume_same_author_and_then_stop(self):
        commands = []

        def fake_run(command, **kwargs):
            commands.append(command)
            messages = stream(session=command[-1])
            kwargs["stdout"].write(("\n".join(json.dumps(m) for m in messages) + "\n").encode())
            class Result:
                returncode = 0
            return Result()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(prep, "RAW", root / "raw"), patch.object(prep, "META", root / "meta"), \
                 patch.object(prep, "SPECS", root / "specs"), patch.object(prep.subprocess, "run", side_effect=fake_run):
                with self.assertRaisesRegex(ValueError, "exhausted"):
                    prep.run_author("T01", "test-claude")
                self.assertFalse((root / "specs/T01.json").exists())
                record = json.loads((root / "meta/T01.json").read_text())
                self.assertEqual(record["status"], "VALIDATION_FAILED")
        self.assertEqual(len(commands), 3)
        self.assertEqual(len({command[-1] for command in commands}), 1)
        self.assertIn("--session-id", commands[0])
        self.assertTrue(all("--resume" in command for command in commands[1:]))
        for command in commands:
            self.assertEqual(command[command.index("--tools") + 1], "")
            self.assertIn("--safe-mode", command)


if __name__ == "__main__":
    unittest.main()
