"""core-keep: the beat names the coordinator (`.work/watch/coordinator-id`), `core_state.py` prints the live state part
by part, and the plugin pushes the core with it into a coordinator session's compaction, nothing elsewhere.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import importlib.util
import json
import os
import shutil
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
import compaction_proof  # noqa: E402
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


@unittest.skipUnless(shutil.which("node") and PLUGIN.exists(), "node and the deployed plugin")
class Plugin(unittest.TestCase):
    def compact(self, agent, session, named, work=None):
        js = (f"import {{ onCompaction }} from {json.dumps(PLUGIN.as_uri())};"
              f"const d = {{ agent: {json.dumps(agent)}, sessionID: {json.dumps(session)}, messages: [] }};"
              f"await onCompaction(d, () => {json.dumps(named)}, {json.dumps(str(work)) if work else 'undefined'});"
              "console.log(JSON.stringify(d.messages))")
        got = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, encoding="utf-8",
                             env={**os.environ, "CORE_KEEP_PYTHON": "no-such-python-here"}, timeout=60)
        self.assertEqual(got.returncode, 0, got.stderr)
        return json.loads(got.stdout)

    def test_only_a_coordinator_session_gets_the_core(self):
        for agent, session, named, pushed in (("coordinator", "s1", "", True), ("build", "s2", "s2", True),
                                              ("build", "s3", "s2", False), ("builder", "", "", False)):
            with self.subTest(agent=agent, session=session):
                msgs = self.compact(agent, session, named)
                self.assertEqual(len(msgs), int(pushed))
                if pushed:
                    text = msgs[0]["content"][0]["text"]
                    self.assertTrue(text.startswith("core-keep: this is the coordinator's session"), text[:80])
                    self.assertIn("## Coordinator core", text)
                    self.assertIn("state not read: no python", text)
                    # the core alone let a coordinator run on the summary (a project, 2026-12-09): the summary ends
                    # with the files to read again, each by its full path, before anything else
                    first = text.split("\n## First after this summary\n")[1]
                    for f in ("docs/workflow/coordinator.md", "docs/workflow/coordinator-mistakes.md",
                              ".work/coordinator-now.md"):
                        self.assertIn(f, first.replace("\\", "/"))
                    # "before any spawn" read as leave to do role work inline (2026-12-16): before any step
                    self.assertIn("Before any other step", first)

    def test_the_checkpoint_goes_whole_or_on_the_reread_list(self):
        """The checkpoint is pushed whole with its end line, within the 50 KB budget (a longer summary fails the
        compaction), else named to re-read; each push logs its bytes."""
        for name, body, whole, why in (("fits", "## Rules\n- keep A\n- LAST LINE\n", True, "- LAST LINE"),
                                       ("over the budget", "x" * 60000, False, "checkpoint not pushed: "),
                                       # what the head takes counts: one that fits the budget alone still overshoots
                                       ("over beside the head", "x" * 50000, False, "checkpoint not pushed: "),
                                       ("none", None, False, "checkpoint not read: ")):
            with self.subTest(name):
                work = Path(tempfile.mkdtemp())
                self.addCleanup(shutil.rmtree, work, True)
                (work / "watch").mkdir()
                if body is not None:
                    (work / "coordinator-now.md").write_text(body, encoding="utf-8")
                text = self.compact("coordinator", "s1", "", work)[0]["content"][0]["text"]
                self.assertLessEqual(len(text.encode("utf-8")), 51200)
                self.assertIn(why, text)
                self.assertEqual("core-keep: checkpoint end (" in text, whole)
                first = text.split("\n## First after this summary\n")[1]
                self.assertEqual("coordinator-now.md" in first, not whole)
                log = (work / "watch" / "core-keep.log").read_text(encoding="utf-8").splitlines()
                self.assertEqual((len(log), json.loads(log[-1])["whole"]), (1, whole))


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
