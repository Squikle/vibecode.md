"""core-keep: the beat names the coordinator (`.work/watch/coordinator-id`), `core_state.py` prints the live state part
by part, `core_keep.py push` builds the text per env for a coordinator session alone, and each env's shim carries it.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import kit_tree

WORK = kit_tree.WORK
PLUGIN = WORK.parents[1] / ".opencode" / "plugins" / "core-keep.js"
sys.path.insert(0, str(WORK))
import claude_hook  # noqa: E402
import compaction_proof  # noqa: E402
import core_keep  # noqa: E402
import core_state  # noqa: E402

spec = importlib.util.spec_from_file_location("coord_beat", WORK / "coord-beat.py")
beat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(beat)


class Naming(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work, True)
        self.db = self.work / "none.db"  # no database: `children` says None

    def pick(self, arg, env, top=()):
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": env} if env else {}, clear=False):
            if not env:
                os.environ.pop("OPENCODE_SESSION_ID", None)
            return beat.pick_parent(arg, list(top), self.db, self.work, now_ms=3)  # `updated` 1 and 2: live

    def test_who_is_named(self):
        for arg, env, named in (("ses_a", None, "ses_a"), ("ses_a", "ses_a", "ses_a"), ("ses_old", "ses_me", None)):
            with self.subTest(arg=arg, env=env):
                (self.work / beat.COORDINATOR_ID).unlink(missing_ok=True)
                self.assertEqual(self.pick(arg, env), arg)
                self.assertEqual(beat.coordinator_id(self.work), named)

    def test_a_guess_prefers_the_named_session_and_writes_nothing(self):
        beat.name_coordinator(self.work, "ses_named")
        top = [{"id": "ses_named", "title": "x", "updated": 1}, {"id": "ses_c", "title": "coordinator", "updated": 2}]
        self.assertEqual(self.pick(None, None, top), "ses_named")
        self.assertEqual(self.pick(None, None, top[1:]), "ses_c")
        self.assertEqual(beat.coordinator_id(self.work), "ses_named")


class State(unittest.TestCase):
    def test_each_part_on_its_own(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "coordinator-log.md").write_text("".join(f"line {i}\n" for i in range(30)), encoding="utf-8")
        news = tmp / "news"
        news.mkdir()
        items = {"a": {"tag": "a", "kind": "bug", "text": "open", "sessionID": "s", "updated": 1},
                 "b": {"tag": "b", "kind": "waits on you", "text": "checked", "sessionID": "s"},
                 "c": {"tag": "c", "kind": "bug", "text": "other", "sessionID": "t"},
                 "d": {"tag": "d", "kind": "news", "text": "not a pin kind", "sessionID": "s"}}
        (news / "items.json").write_text(json.dumps({"items": items}), encoding="utf-8")
        (news / "checks.json").write_text(json.dumps({"checks": {"b": {"kind": "waits on you", "text": "checked"}}}),
                                          encoding="utf-8")

        def broken(session, work):
            raise RuntimeError("exit 2: boom")

        out = core_state.block("s", tmp, news, read_beat=broken).splitlines()
        self.assertIn("state not read: beat: RuntimeError: exit 2: boom", out)
        self.assertEqual(out[out.index("line 10") - 1][:7], "### log")
        self.assertEqual(out[-1], "\U0001F4CC [a] bug: open")
        self.assertFalse(any("[b]" in x or "[c]" in x or "[d]" in x for x in out))


class Push(unittest.TestCase):
    """`core_keep.py push`, once per env: who gets the text, its order of right within the env's cap, its log."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.work = self.root / ".work"
        (self.root / "docs/workflow").mkdir(parents=True)
        (self.root / "tools/work").mkdir(parents=True)
        (self.work / "watch").mkdir(parents=True)
        (self.root / "docs/workflow/coordinator-core.md").write_text("CORE-RULE-1", encoding="utf-8")

    def state_prints(self, code):
        (self.root / "tools/work/core_state.py").write_text(code, encoding="utf-8")

    def push(self, env, agent="coordinator", sid="s1"):
        return core_keep.push(env, agent, sid, self.root, self.work, "compact", self.root / "opencode.db")

    def test_only_a_coordinator_session_gets_it(self):
        (self.work / "watch/coordinator-id").write_text("s-beat", encoding="utf-8")
        (self.work / "seat.json").write_text(json.dumps({"env": "claude", "session": "s-seat"}), encoding="utf-8")
        (self.work / "coordinator-now.md").write_text("CHECKPOINT-2", encoding="utf-8")
        for env in core_keep.ENVS:
            for agent, sid, pushed in (("coordinator", "s1", True), ("build", "s-beat", True),
                                       ("build", "s-seat", True), ("build", "s3", False), ("builder", "", False)):
                with self.subTest(env=env, agent=agent, sid=sid):
                    text = self.push(env, agent, sid)
                    self.assertEqual(text != "", pushed)
                    if pushed:
                        self.assertTrue(text.startswith("core-keep: this is the coordinator's session"), text[:80])
                        self.assertIn("## Coordinator core\n\nCORE-RULE-1", text)
                        self.assertIn("CHECKPOINT-2", text)
                        # the core alone let a coordinator run on the summary (a project, 2026-12-09): the text ends
                        # with the files to read again, each by its full path, before any other step (2026-12-16)
                        first = text.split(f"\n{core_keep.ENVS[env]['first']}\n")[1]
                        self.assertIn("Before any other step", first)
                        for f in ("docs/workflow/coordinator.md", "docs/workflow/coordinator-mistakes.md"):
                            self.assertIn(f, first.replace("\\", "/"))

    def test_the_checkpoint_goes_whole_or_on_the_reread_list(self):
        """Whole with its end line within the env's cap, else named to re-read; each push logs its sizes."""
        # OpenCode: a longer summary fails the compaction; Claude Code cuts a longer hook text
        self.assertEqual({k: (e["cap"], e["unit"]) for k, e in core_keep.ENVS.items()},
                         {"opencode": (51200, "B"), "claude": (10000, "characters")})
        for env, e in core_keep.ENVS.items():
            for name, body, whole, why in (("fits", "## Rules\n- keep A\n- LAST LINE\n", True, "- LAST LINE"),
                                           ("over the cap", "x" * (e["cap"] + 1000), False, "checkpoint not pushed: "),
                                           # what the head takes counts: one that fits the cap alone still overshoots
                                           ("over beside the head", "x" * (e["cap"] - 400), False,
                                            "checkpoint not pushed: "),
                                           ("none", None, False, "checkpoint not read: ")):
                with self.subTest(env=env, case=name):
                    now = self.work / "coordinator-now.md"
                    now.unlink(missing_ok=True)
                    (self.work / "watch/core-keep.log").unlink(missing_ok=True)
                    if body is not None:
                        now.write_text(body, encoding="utf-8")
                    text = self.push(env)
                    self.assertLessEqual(e["size"](text), e["cap"])
                    self.assertIn(why, text)
                    self.assertEqual(f"{core_keep.END} (" in text, whole)
                    self.assertEqual("coordinator-now.md" in text.split(f"\n{e['first']}\n")[1], not whole)
                    log = (self.work / "watch/core-keep.log").read_text(encoding="utf-8").splitlines()
                    self.assertEqual([(json.loads(x)["env"], json.loads(x)["whole"]) for x in log], [(env, whole)])

    def test_the_live_state_goes_first(self):
        (self.work / "coordinator-now.md").write_text("CHECKPOINT-2", encoding="utf-8")
        for env, e in core_keep.ENVS.items():
            for name, code, want in (("read", "print('STATE-3')", "STATE-3"),
                                     ("over the cap", f"print('y' * {e['cap']})", "state not pushed: "),
                                     ("broken", "import sys; print('boom', file=sys.stderr); sys.exit(3)",
                                      "state not read: exit 3: boom")):
                with self.subTest(env=env, case=name):
                    self.state_prints(code)
                    text = self.push(env)
                    self.assertIn(want, text)
                    self.assertIn(f"{core_keep.END} (", text)  # the checkpoint outranks the state

    def chat(self, *messages):
        """This chat's messages in a database of OpenCode's shape: (text, typed by a person, more fields)."""
        (self.root / "opencode.db").unlink(missing_ok=True)
        con = sqlite3.connect(self.root / "opencode.db")
        con.execute("create table session_message (session_id text, type text, seq integer, time_created integer, data text)")
        for i, (text, typed, more) in enumerate(messages):
            data = {"text": text, **({"agents": []} if typed else {}), **more}
            con.execute("insert into session_message values ('s1', 'user', ?, ?, ?)", (i, i * 1000, json.dumps(data)))
        con.execute("insert into session_message values ('s2', 'user', 5, 5, ?)", (json.dumps({"text": "OTHER-CHAT", "agents": []}),))
        con.commit()
        con.close()

    def test_the_owners_last_messages_come_back_word_for_word(self):
        (self.work / "coordinator-now.md").write_text("CHECKPOINT-2", encoding="utf-8")
        self.state_prints(f"print('y' * {core_keep.ENVS['opencode']['cap']})")  # his words outrank the state
        his = 'why is it "so long"?\n\n- and\tkeep  my `spaces` \U0001F600'
        self.chat(("first " + "x" * core_keep.WORDS, True, {}), ("polished", True, {"metadata": {"promptPolish": {"original": his}}}),
                  ("<background-result>done</background-result>", False, {}), ("Go on with row 4.", False, {}),
                  ("<system-reminder>ours</system-reminder>\nno, the key is sk-" + "a1" * 12, True, {}))
        text = self.push("opencode")
        self.assertIn("\n## The owner's last messages", text)
        block = text.split("\n## The owner's last messages")[1].split("\n## First after")[0]
        self.assertIn("** " + his + "\n\n**", block)
        self.assertIn("** no, the key is [masked]\n", block + "\n")
        self.assertIn("(older ones are not here)", block)
        for not_his in ("polished", "background", "Go on with row 4.", "ours", "OTHER-CHAT"):
            self.assertNotIn(not_his, block)
        self.assertIn("state not pushed: ", text)
        self.assertLessEqual(len(text.encode("utf-8")), core_keep.ENVS["opencode"]["cap"])

    def test_one_message_too_long_comes_with_its_beginning_and_says_so(self):
        self.chat(("BEGINS " + "\u0436" * core_keep.WORDS, True, {}))
        block = self.push("opencode").split("\n## The owner's last messages")[1]
        self.assertIn("** BEGINS \u0436", block)
        self.assertIn(" [cut here]", block)


class Shims(unittest.TestCase):
    """Each env's shim carries the core's text and adds nothing: OpenCode's plugin (through node) and Claude Code's
    `claude_hook.py session-start`."""

    def setUp(self):
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work, True)
        (self.work / "watch").mkdir()
        (self.work / "coordinator-now.md").write_text("CHECKPOINT-2", encoding="utf-8")

    def opencode(self, agent, session, python):
        js = (f"import {{ onCompaction }} from {json.dumps(PLUGIN.as_uri())};"
              f"const d = {{ agent: {json.dumps(agent)}, sessionID: {json.dumps(session)}, messages: [] }};"
              f"await onCompaction(d, {json.dumps(str(self.work))});"
              "console.log(JSON.stringify(d.messages.map((m) => m.content[0].text)))")
        got = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, encoding="utf-8",
                             env={**os.environ, "CORE_KEEP_PYTHON": python}, timeout=60)
        self.assertEqual(got.returncode, 0, got.stderr)
        return json.loads(got.stdout)

    def test_each_shim_carries_the_cores_text(self):
        root = WORK.parents[1]
        # the coordinator's push runs the beat, which names its session the coordinator's (`watch/coordinator-id`):
        # the builder runs in a session of its own
        for env, agent, sid in (("opencode", "coordinator", "s1"), ("opencode", "builder", "s2"),
                                ("claude", "coordinator", "s1"), ("claude", "builder", "s2")):
            with self.subTest(env=env, agent=agent):
                want = core_keep.push(env, agent, sid, root, self.work, "compact")
                if env == "claude":
                    got = claude_hook.session_start({"agent_type": agent, "session_id": sid, "source": "compact"},
                                                    root, self.work)
                elif not (shutil.which("node") and PLUGIN.exists()):
                    continue
                else:
                    got = "".join(self.opencode(agent, sid, sys.executable))
                # the live state reads the clock: compare all but its block
                self.assertEqual(got.split("## Live state")[0], want.split("## Live state")[0])
                self.assertEqual(got == "", agent != "coordinator")

    def failing_python(self):
        """A `python` that starts and fails as an old one does (exit 2); on Windows a `.cmd`, which node refuses to
        start at all (EINVAL, thrown at the call)."""
        if os.name == "nt":
            fake = self.work / "python.cmd"
            fake.write_text("@echo needs Python 3.10 1>&2\r\n@exit /b 2\r\n", encoding="utf-8")
        else:
            fake = self.work / "python"
            fake.write_text("#!/bin/sh\necho 'needs Python 3.10' >&2\nexit 2\n", encoding="utf-8")
            fake.chmod(0o755)
        return str(fake)

    @unittest.skipUnless(shutil.which("node") and PLUGIN.exists(), "node and the deployed plugin")
    def test_a_core_that_did_not_run_still_gives_the_coordinator_its_core(self):
        """Python missing or failing: a coordinator session (by agent, the beat's id or the seat) still gets its core
        rules whole, told to the summarizer to copy, and the files to read again by full path; others get nothing."""
        (self.work / "watch/coordinator-id").write_text("s-beat", encoding="utf-8")
        (self.work / "seat.json").write_text(json.dumps({"session": "s-seat"}), encoding="utf-8")
        core = (WORK.parents[1] / "docs/workflow/coordinator-core.md").read_text(encoding="utf-8").strip()
        for python in ("no-such-python-here", self.failing_python()):
            for agent, sid, said in (("coordinator", "s1", True), ("build", "s-beat", True), ("build", "s-seat", True),
                                     ("builder", "s9", False)):
                with self.subTest(python=Path(python).name, agent=agent, sid=sid):
                    msgs = self.opencode(agent, sid, python)
                    self.assertEqual(len(msgs), int(said), msgs)
                    if not said:
                        continue
                    self.assertTrue(msgs[0].startswith("core-keep: "), msgs[0][:120])
                    self.assertIn("verbatim", msgs[0].split("\n")[0])
                    self.assertIn(f"## Coordinator core\n\n{core}", msgs[0].replace("\r\n", "\n"))
                    again = re.findall(r"`([^`]+\.md)`", msgs[0].rsplit("## First after this summary", 1)[-1])
                    self.assertEqual([Path(p).name for p in again],
                                     ["coordinator.md", "coordinator-mistakes.md", "coordinator-now.md"])
                    self.assertTrue(all(Path(p).is_absolute() for p in again), again)
                    self.assertEqual(Path(again[-1]), self.work / "coordinator-now.md")


class Proof(unittest.TestCase):
    """`compaction_proof.py`: run by the coordinator after a compaction, one line on what the summary kept."""
    NOW = "## Rules\n\n- rule 1\n- LAST LINE\n"  # a blank line is no checkpoint line

    def test_the_line_names_status_tokens_end_line_and_the_share_copied(self):
        for name, data, line in (
                ("copied whole", {"status": "completed", "tokens": {"output": 21000},
                                  "summary": "x\n" + self.NOW + "core-keep: checkpoint end (p)\n"},
                 "completed | tokens.output 21000 | end line yes | checkpoint lines 3/3 (100%) | error -"),
                ("cut short", {"status": "completed", "tokens": {"output": 9000}, "summary": "- rule 1\n- LAST LINE"},
                 "completed | tokens.output 9000 | end line NO | checkpoint lines 2/3 (66%) | error -"),
                ("failed", {"status": "failed", "error": {"message": "summary reached the output token limit"}},
                 "failed | tokens.output None | end line NO | checkpoint lines 0/3 (0%) | error summary reached the "
                 "output token limit")):
            with self.subTest(name):
                self.assertEqual(compaction_proof.proof(data, self.NOW), line)


if __name__ == "__main__":
    unittest.main()
