"""Claude Code's files and hooks: role_envs.py (what `roles.py gen` writes under `.claude/`) and claude_hook.py (the
twins of core-keep.js and spawn-gate.js). Run: python3 -X utf8 -m unittest discover -s tools/work/tests"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import claude_hook  # noqa: E402
import role_envs  # noqa: E402


class Model(unittest.TestCase):
    def test_a_registry_model_as_claude_code_takes_it(self):
        for given, want in (("anthropic/claude-sonnet-4-5", "claude-sonnet-4-5"), ("claude-agent/haiku#low", "haiku"),
                            ("openrouter/anthropic/claude-opus-4.5", "opus"), ("other/gpt-5", "inherit"),
                            ("{{" + "M_COORD}}", "inherit"),  # split: a deploy fills the whole placeholder ("", "inherit"), (None, "inherit")):
            with self.subTest(given=given):
                self.assertEqual(role_envs.claude_model(given), want)


class Command(unittest.TestCase):
    TEXT = "---\ndescription: Do it\nagent: x\nsubtask: true\nmodel: anthropic/claude-haiku-4-5\n---\nBody $ARGUMENTS\n"

    def test_the_head_and_the_line_each_kind_of_owner_gets(self):
        sub = ("helper", {"agent": {"file": True, "mode": "subagent"}})
        primary = ("coordinator", {"agent": {"file": True, "mode": "primary"}})
        for owner, has, model in ((sub, "`subagent_type: helper`", None),
                                  (primary, "claude --agent coordinator", "model: claude-haiku-4-5"),
                                  (None, None, "model: claude-haiku-4-5")):
            with self.subTest(owner=owner and owner[0]):
                out = role_envs.claude_command("c", self.TEXT, owner)
                head, body = role_envs.split_head(out)
                self.assertEqual([l for l in head if not l.startswith("model:")], ["description: Do it"])
                self.assertEqual(next((l for l in head if l.startswith("model:")), None), model)
                self.assertTrue(body.endswith("Body $ARGUMENTS\n"), body)
                if has:
                    self.assertIn(has, body)


class Hooks(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.work = self.root / ".work"
        (self.root / "docs/workflow").mkdir(parents=True)
        self.work.mkdir()
        (self.root / "docs/workflow/coordinator-core.md").write_text("CORE-RULE-1", encoding="utf-8")
        (self.work / "coordinator-now.md").write_text("CHECKPOINT-2", encoding="utf-8")

    def test_session_start_speaks_to_the_coordinator_alone(self):
        (self.work / "seat.json").write_text(json.dumps({"env": "claude", "session": "s-seat"}), encoding="utf-8")
        for event, told in (({"agent_type": "coordinator", "session_id": "a"}, True),
                            ({"session_id": "s-seat", "source": "compact"}, True),
                            ({"session_id": "other"}, False), ({"agent_type": "builder", "session_id": "b"}, False)):
            with self.subTest(event=event):
                out = claude_hook.session_start(event, self.root, self.work)
                self.assertEqual(all(m in out for m in ("CORE-RULE-1", "CHECKPOINT-2", "coordinator.md")), told, out)
                self.assertEqual(out == "", not told)

    def test_a_checkpoint_over_the_cap_becomes_a_pointer_to_read(self):
        (self.work / "coordinator-now.md").write_text("x" * (claude_hook.CAP + 1), encoding="utf-8")
        out = claude_hook.session_start({"agent_type": "coordinator"}, self.root, self.work)
        self.assertIn("checkpoint not pushed", out)
        self.assertIn("coordinator-now.md", out.rsplit("## First after this", 1)[1])
        self.assertLess(len(out), claude_hook.CAP)

    def test_pre_tool_blocks_a_refusal_and_passes_the_rest(self):
        (self.root / "tools/work").mkdir(parents=True)
        (self.root / "tools/work/roles.py").write_text("", encoding="utf-8")
        seen = []

        def gate(result):
            def call(args, root):
                seen.append(args)
                return result
            return call

        task = {"tool_name": "Task", "session_id": "c1", "tool_input": {"subagent_type": "general-purpose", "prompt": "p"}}
        for event, result, want in ((task, (1, "gate: general is no role\n", ""), (2, "gate: general is no role")),
                                    (task, (0, "", ""), (0, "")),
                                    (task, (3, "", "Traceback\nBoom"), (0, "")),
                                    ({"tool_name": "Read"}, (1, "gate: never asked", ""), (0, ""))):
            with self.subTest(result=result, tool=event["tool_name"]):
                seen.clear()
                self.assertEqual(claude_hook.pre_tool(event, self.root, self.work, gate(result)), want)
                if event["tool_name"] == "Task":
                    self.assertEqual(seen[0][:4], ["--agent", "general", "--caller", "c1"])
        self.assertIn("ERROR (exit 3: Boom)", (self.work / "telemetry/spawn-gate.log").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
