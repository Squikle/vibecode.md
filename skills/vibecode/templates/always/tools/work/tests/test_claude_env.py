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
                            ("{{" + "M_COORD}}", "inherit"),  # split: a deploy fills the whole placeholder
                            ("", "inherit"), (None, "inherit")):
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


class Lane(unittest.TestCase):
    """claude_lane.py: a lane started from a chat lives on when the chat's whole process tree is killed. `claude` is a
    stand-in Python loop that beats into a file; no paid run."""
    BEAT = "import pathlib, sys, time\nfor _ in range(600):\n    pathlib.Path(sys.argv[1]).write_text(str(time.time()))\n" \
           "    time.sleep(0.1)\n"

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        (self.root / "lane").mkdir()
        (self.root / "brief.md").write_text("do it", encoding="utf-8")

    def beats(self, f):
        try:
            return float(f.read_text())
        except (OSError, ValueError):
            return 0.0

    def stop(self, pid):
        import os
        import signal
        try:
            os.kill(pid, signal.SIGTERM)  # Windows: TerminateProcess
        except OSError:
            pass

    def test_a_lane_outlives_the_killed_tree_of_the_chat_that_started_it(self):
        # (env, the seat's env in .work/seat.json, the argv after the program, the log's suffix, the resume line)
        for env, seat, tail, suffix, look in (
                ("claude", None, ["-p", "--agent", "builder", "--session-id", "{sid}", "--permission-mode",
                                  "acceptEdits", "--output-format", "stream-json", "--verbose"], ".jsonl",
                 "claude --resume {sid}"),
                ("pi", "pi", ["-p", "--session-id", "pi1", "--approve", "/builder do it"], ".log",
                 "pi --session-id pi1")):
            with self.subTest(env=env):
                if seat:
                    (self.root / ".work").mkdir(exist_ok=True)
                    (self.root / ".work/seat.json").write_text(json.dumps({"env": seat}), encoding="utf-8")
                lane = "pi1" if env == "pi" else "c1"
                rec = self.outlives(lane)
                spec = json.loads((self.root / f".work/lanes/{lane}.spec.json").read_text(encoding="utf-8"))
                self.assertEqual([env, spec["argv"][4:]], [rec["env"], [t.format(sid=rec["session"]) for t in tail]])
                self.assertEqual([rec["log"], rec["look"]], [str(self.root / f".work/lanes/{lane}{suffix}"),
                                                             look.format(sid=rec["session"])])

    def outlives(self, lane):
        """Starts `lane` from a chat process (a stand-in program as `claude` or `pi`), kills the chat's whole tree,
        asserts the lane still beats: its record."""
        import os
        import signal
        import subprocess
        import time
        beat = self.root / f"{lane}.beat"
        chat = self.root / "chat.py"  # the chat: starts the lane, prints its record, then waits to be killed
        chat.write_text(
            f"import json, sys\nsys.path.insert(0, {str(HERE)!r})\nimport claude_lane\n"
            f"code, rec = claude_lane.start({lane!r}, {str(self.root / 'lane')!r}, {str(self.root / 'brief.md')!r},"
            f" root=__import__('pathlib').Path({str(self.root)!r}), work={str(self.root / '.work')!r},"
            f" exe=[sys.executable, '-c', {self.BEAT!r}, {str(beat)!r}])\n"
            "print(json.dumps([code, rec]), flush=True)\nimport time\ntime.sleep(120)\n", encoding="utf-8")
        win = sys.platform == "win32"
        p = subprocess.Popen([sys.executable, "-I", str(chat)], stdout=subprocess.PIPE, text=True,
                             **({} if win else {"start_new_session": True}))
        code, rec = json.loads(p.stdout.readline())
        self.assertEqual(code, 0, rec)
        self.addCleanup(self.stop, rec["pid"])
        if win:  # what closing the chat does at worst: its whole tree
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            os.killpg(p.pid, signal.SIGKILL)
        p.wait(10)
        p.stdout.close()
        time.sleep(0.5)
        first = self.beats(beat)
        time.sleep(1.0)
        self.assertGreater(self.beats(beat), first, "the lane stopped with its chat")
        self.assertEqual(json.loads((self.root / f".work/lanes/{lane}.json").read_text(encoding="utf-8"))["pid"],
                         rec["pid"])
        return rec

    def test_a_missing_prompt_file_or_two_briefs_stop_with_a_line_not_a_traceback(self):
        import subprocess
        tools = self.root / "copy/tools/work"  # the script in a tree of its own: no git, so its `.work` is the copy's
        tools.mkdir(parents=True)
        for f in HERE.glob("*.py"):  # its imports, and theirs
            shutil.copy(f, tools / f.name)
        for args, said in ((["do the thing"], "no prompt file do the thing (literal text goes in --prompt-text)"),
                           ([str(self.root / "brief.md"), "--prompt-text", "x"], "give the brief once"),
                           ([], "give the brief once")):
            with self.subTest(args=args):
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(tools / "claude_lane.py"), "start", "l3",
                                       str(self.root / "lane"), *args], capture_output=True, text=True, timeout=60)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn(f"claude_lane: lane l3 not started: {said}", done.stderr)
                self.assertNotIn("Traceback", done.stderr)
                self.assertFalse((self.root / "copy/.work/lanes/l3.json").exists())
        import claude_lane
        self.assertEqual(claude_lane.start("l3", self.root / "lane", self.root / "gone.md", root=self.root,
                                           work=self.root / ".work")[0], 1)  # the function too: no traceback

    def test_prompt_text_becomes_the_lanes_brief(self):
        import claude_lane
        work = self.root / ".work"
        prompt, why = claude_lane.prompt_of(work, "t1", text="fix the login, then stop")
        self.assertEqual((prompt, why), (work / "lanes/t1.prompt.md", None))
        code, rec = claude_lane.start("t1", self.root / "lane", prompt, root=self.root, work=work, env="pi",
                                      exe=[sys.executable, "-c", self.BEAT, str(self.root / "t1.beat")])
        self.assertEqual(code, 0, rec)
        self.addCleanup(self.stop, rec["pid"])
        spec = json.loads((work / "lanes/t1.spec.json").read_text(encoding="utf-8"))
        self.assertEqual(spec["argv"][-1], "/builder fix the login, then stop")

    def test_a_refused_gate_starts_nothing(self):
        import claude_lane
        (self.root / "tools/work").mkdir(parents=True)
        (self.root / "tools/work/roles.py").write_text("", encoding="utf-8")
        code, why = claude_lane.start("l2", self.root / "lane", self.root / "brief.md", root=self.root,
                                      work=self.root / ".work", gate=lambda a, r: (1, "gate: builder is busy\n", ""))
        self.assertEqual((code, why), (1, "gate: builder is busy"))
        self.assertFalse((self.root / ".work/lanes").exists())


if __name__ == "__main__":
    unittest.main()
