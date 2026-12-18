"""flow.py: a spawn prompt filled from git and `.work` (a missing fact shows as `<fill: ...>`, exit 1), a log line
stamped by the clock, and one status line per in-flight branch. `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import kit_tree

WORK = kit_tree.WORK
sys.path.insert(0, str(WORK))
import flow  # noqa: E402
import role_gate  # noqa: E402
import sid  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}


class CoordFacts:
    """The spawn gate's facts for the coordinator `top` after its brief's read: no database for budgets (a `skip`)."""
    def parent(self, sid):  # the database knows the stock follow-up's child: resume-id passes it
        return {"top": (True, None), "ses_lane0000001": (True, "top")}.get(sid, (False, None))

    def context(self, sid):  # no last turn's context read: ctx-cap passes
        return None

    def role(self, sid):
        return {"top": "coordinator", "ses_lane0000001": "builder"}.get(sid)

    def spend(self):
        raise role_gate.NoData("no database")

    def may(self, *a):
        return 0, ""

    def spent(self, sid, days):
        return 0.0

    def now_size(self):
        return "now.md", 0

    def brief_read(self, sid):
        return [0, 5]


def gate_says(agent, text, session=None):
    """The decision `roles.py gate` gives the coordinator's call with this prompt (`refuse (<rule>)`, `pass`, `skip`)."""
    reg = json.loads((WORK / "roles.json").read_text(encoding="utf-8"))
    c = {"agent": agent, "session": session, "caller": "top", "prompt": text, "model": None}
    return role_gate.gate(reg, c, CoordFacts())[2]


def sh(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], env=ENV,
                          check=True, capture_output=True, text=True).stdout.strip()


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class Repo(unittest.TestCase):
    """A main tree, the lane `ui-fix` in a worktree with one commit, `.work/ui-fix/report.md` and its spec; the
    `test_flow_*.py` files build on it."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.main = self.tmp / "main"
        self.main.mkdir()
        sh(self.main, "init", "-q", "-b", "main")
        (self.main / "a.txt").write_text("a\n", encoding="utf-8")
        sh(self.main, "add", "-A")
        sh(self.main, "commit", "-q", "-m", "a")
        self.base = sh(self.main, "rev-parse", "HEAD")
        self.tree = self.tmp / "lane"
        sh(self.main, "worktree", "add", "-q", "-b", "ui-fix", str(self.tree))
        (self.tree / "b.txt").write_text("b\n", encoding="utf-8")
        sh(self.tree, "add", "-A")
        sh(self.tree, "commit", "-q", "-m", "b")
        self.head = sh(self.tree, "rev-parse", "HEAD")
        self.work = self.main / ".work"
        (self.work / "ui-fix").mkdir(parents=True)
        (self.work / "ui-fix" / "report.md").write_text("r\n", encoding="utf-8")
        (self.main / "docs" / "specs").mkdir(parents=True)
        (self.main / "docs" / "specs" / "ui-fix.md").write_text("s\n", encoding="utf-8")


class Flow(Repo):
    def test_each_prompt_is_filled_from_git_and_work(self):
        f = flow.facts(self.tree, flow.main_work(self.tree), "ui-fix")
        self.assertEqual((f["head"], f["base"], Path(f["worktree"])), (self.head[:9], self.base[:9], self.tree))
        self.assertEqual(Path(f["main_tree"]).resolve(), self.main)
        self.assertEqual(f["gate"], f"`{self.head[:8]}` no gate")
        for kind in flow.KINDS:
            with self.subTest(kind=kind):
                text = flow.prompt(kind, f, focus="the empty list")
                self.assertNotIn("<fill:", text)
                self.assertIn("**Focus:** the empty list", text)
                self.assertNotIn("{", text)
                agent = {"lane": "builder", "resume": "builder", "review": "reviewer", "integrate": "integrator"}[kind]
                self.assertFalse(gate_says(agent, text).startswith("refuse"), (kind, gate_says(agent, text)))
                bare = "\n".join(ln for ln in text.splitlines() if not ln.startswith("fresh:"))
                self.assertEqual(gate_says(agent, bare), "refuse (spawn-line)", kind)

    def test_the_stock_follow_ups_pass_the_gate_and_fail_without_their_reuse_line(self):
        """A new coordinator's adopt message (coordinator-more.md) and the usage-limit resume (coordinator-ops.md), each
        sent to a live child by its session id, pass the gate; without their `reuse:` line, `spawn-line` refuses."""
        docs = WORK.parents[1] / "docs" / "workflow"
        for doc, start in (("coordinator-more.md", "- **Adopt the children:**"),
                           ("coordinator-ops.md", "- **The plan's usage limit")):
            with self.subTest(doc):
                line = next(ln for ln in (docs / doc).read_text(encoding="utf-8").splitlines() if ln.startswith(start))
                said = [m[1] for m in re.finditer(r"[\"`]((?:reuse: )?[a-z][^\"`]*)[\"`]", line) if " " in m[1]]
                text = "\n".join(said)
                self.assertTrue(any(s.startswith("reuse: ") for s in said), line)
                self.assertFalse(gate_says("builder", text, "ses_lane0000001").startswith("refuse"), text)
                bare = "\n".join(s for s in said if not s.startswith("reuse: "))
                self.assertEqual(gate_says("builder", bare, "ses_lane0000001"), "refuse (spawn-line)", bare)

    def test_a_review_round_points_at_the_last_and_writes_the_next(self):
        (self.work / "ui-fix" / "review.md").write_text("CHANGES NEEDED\n", encoding="utf-8")
        (self.work / "ui-fix" / "review-2.md").write_text("CHANGES NEEDED\n", encoding="utf-8")
        f = flow.facts(self.tree, self.work, "ui-fix")
        self.assertEqual((Path(f["review"]).name, Path(f["next_review"]).name, f["round"]), ("review-2.md", "review-3.md", 3))
        self.assertIn("round 3", flow.prompt("review", f))
        self.assertIn("A first review.", flow.prompt("review", flow.facts(self.tree, self.work, "ui-fix-2")))

    def test_a_missing_fact_is_named_and_exits_1(self):
        f = flow.facts(self.tree, self.work, "no-such-branch")
        text = flow.prompt("resume", f)
        for hole in ("<fill: worktree>", "<fill: head sha>", "<fill: spec path>", "<fill: progress.md or report>"):
            self.assertIn(hole, text)
        old = Path.cwd()
        os.chdir(self.tree)
        try:
            self.assertEqual(flow.main(["prompt", "lane", "no-such-branch"]), 1)
            self.assertEqual(flow.main(["prompt", "nonsense", "ui-fix"]), 2)
        finally:
            os.chdir(old)

    def test_a_prompt_ends_with_the_lessons_of_its_spawn(self):
        """The lessons tagged for the spawned role print on stderr and their ids end the prompt (the gate's `lessons`
        rule); a role no lesson names gets no line."""
        (self.main / "docs" / "LESSONS.md").write_text("# Lessons\n\n## L1. [spawn:builder] Name the gate.\n\n"
                                                      "## L2. [spawn:reviewer merge] Name the base.\n", encoding="utf-8")
        old = Path.cwd()
        os.chdir(self.tree)
        try:
            for kind, line in (("lane", "Lessons: L1"), ("resume", "Lessons: L1"), ("review", "Lessons: L2"),
                               ("integrate", "")):
                with self.subTest(kind=kind):
                    out, err = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
                        flow.main(["prompt", kind, "ui-fix"])
                    self.assertEqual(out.getvalue().rstrip("\n").rsplit("\n", 1)[-1] == line, bool(line), out.getvalue())
                    self.assertEqual(f"- {line[9:]}: Name the" in err.getvalue(), bool(line), err.getvalue())
        finally:
            os.chdir(old)

    def test_each_verb_reaches_its_code_and_a_usage_error_exits_2(self):
        """One case per verb: the usage text says which code read the arguments (its own module's for `prompt
        ses_...`, `sessions`, `prune`, `backlog-stale`, `ready-check`)."""
        old = Path.cwd()
        os.chdir(self.tree)
        try:
            for argv, said in ((["note"], "flow.py note <TYPE>"), (["note", "MERGE", "x", "--at", "06:25"],
                               "one quoted text"), (["note", "lesson", "always x"], "lessons.py add"), (["status"], ""), (["prompt", "nonsense", "ui-fix"],
                               "flow.py prompt lane|"), (["prompt", "ses_x", "--warm"], "flow.py prompt <ses_id>"),
                               (["broadcast"], "flow.py broadcast"), (["sessions", "--bogus"], "flow.py sessions"),
                               (["prune", "--bogus"], "flow.py prune"), (["backlog-stale", "--days", "x"], "--days"),
                               (["ready-check", "--bogus"], "flow.py ready-check"),
                               (["nonsense"], "replayable routines")):
                with self.subTest(argv=argv):
                    err = io.StringIO()
                    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                        code = flow.main(argv)
                    self.assertEqual(code, 2 if said else 0)
                    self.assertIn(said, err.getvalue())
            self.assertFalse((self.work / "coordinator-log.md").exists())  # a refused note wrote nothing
        finally:
            os.chdir(old)

    def test_a_gate_shows_its_verdict_and_why_it_does_not_count(self):
        ci = self.work / "ci"
        ci.mkdir()
        for mode, want in (("auto", "GREEN"), ("parts", "GREEN (")):
            with self.subTest(mode=mode):
                (ci / f"{self.head[:8]}.json").write_text(json.dumps({"sha": self.head, "verdict": "GREEN", "mode": mode}),
                                                          encoding="utf-8")
                word = flow.gate_word(self.work, self.head)
                self.assertTrue(word.startswith(want), word)
                self.assertEqual(word == "GREEN", mode == "auto")

    def test_the_log_line_is_stamped_by_the_clock(self):
        line = flow.note("spawn", "ui-fix  executor ses_1", self.work, datetime.datetime(2026, 1, 2, 3, 4))
        self.assertEqual(line, "2026-01-02 03:04 SPAWN ui-fix executor ses_1")
        self.assertEqual((self.work / "coordinator-log.md").read_text(encoding="utf-8"), line + "\n")
        with self.assertRaises(SystemExit):
            flow.note("two words", "x", self.work)

    def test_the_log_line_never_joins_the_last_one(self):
        """The twin of the source's ledger test: a log with no newline at its end, an empty one, a missing one."""
        at = datetime.datetime(2026, 12, 1, 6, 25)
        for before, want in [(None, ""), ("", ""), ("old line", "old line\n"), ("old line\n", "old line\n"),
                             ("old\r\nline\r\n", "old\r\nline\r\n")]:
            with self.subTest(before=before):
                log = self.work / "coordinator-log.md"
                log.unlink(missing_ok=True)
                if before is not None:
                    log.write_bytes(before.encode("utf-8"))
                flow.note("MERGED", "ui-fix (the event at 22:30)", self.work, at)
                self.assertEqual(log.read_bytes().decode("utf-8"),
                                 want + "2026-12-01 06:25 MERGED ui-fix (the event at 22:30)\n")
        for text in ("", "  \n "):
            with self.subTest(text=text), self.assertRaises(SystemExit):
                flow.note("MERGED", text, self.work)

    def test_status_lists_the_branch_in_flight_until_it_merges(self):
        db = self.tmp / "none.db"
        (row,) = flow.status(self.tree, self.work, db=db)
        self.assertTrue(row.startswith(f"ui-fix {self.head[:8]} | gate no gate | session no db"), row)
        self.assertEqual(flow.status(self.tree, self.work, "other", db=db), [])
        sh(self.main, "merge", "-q", "--no-ff", "-m", "Merge ui-fix", "ui-fix")
        self.assertEqual(flow.status(self.tree, self.work, db=db), [])

    def test_a_branch_is_a_whole_token_of_a_title(self):
        for title, want in (("Review ui-fix round 2", True), ("ui-fix-2 lane", False), ("aui-fix", False)):
            with self.subTest(title=title):
                self.assertEqual(flow.token("ui-fix", title), want)

    def test_broadcast_prints_one_prompt_per_live_lane(self):
        now = 1_800_000_000.0
        for title, busy, quiet_h, live, branch in (
                ("build x", True, 30, False, "<your branch>"),           # a busy child, whatever it builds
                ("build ui-fix", False, 0.5, False, "ui-fix"),            # between two steps
                ("build ui-fix", False, 5, True, "ui-fix"),               # idle on its gate's wait, the gate live
                ("build ui-fix", False, 5, False, None),                  # done and quiet
                ("build pre-ui-fix", False, 0.5, False, "<your branch>"),  # `ui-fix` is no whole token of it
                ("Distill the lessons", False, 0.5, False, "<your branch>")):
            with self.subTest(title=title, quiet_h=quiet_h, live=live):
                kids = [("ses_lane0000001", title, (now - quiet_h * 3600) * 1000, busy, None)]
                got = flow.broadcast(self.tree, self.work, "gate runs need --queue now", kids=kids, now=now,
                                     live=lambda sha: live)
                text = "\n".join(got)
                if branch is None:
                    self.assertEqual(got, ["broadcast: no live lane"])
                    continue
                self.assertTrue(got[0].startswith("broadcast: 1 lane") and got[1].startswith(f"--- ses_lane0000001 {title}"))
                self.assertTrue("gate runs need --queue now" in text and f"branch `{branch}`" in text and f"ACK {branch}" in text)
                self.assertEqual(got[1].endswith(", maybe done)"), not busy and not live)
                self.assertFalse(gate_says("builder", got[2], "ses_lane0000001").startswith("refuse"), got[2])
                if branch == "ui-fix":
                    self.assertIn(f"gate {'live' if live else 'not live'}", text)
        sh(self.main, "merge", "-q", "--no-ff", "-m", "Merge ui-fix", "ui-fix")
        kids = [("ses_lane0000001", "build ui-fix", now * 1000, True, None)]
        self.assertEqual(flow.broadcast(self.tree, self.work, "m", kids=kids, now=now), ["broadcast: no live lane"])
        self.assertFalse(flow.gate_live(self.work, self.head))                          # no `.work/ci`: no gate


class Sid(unittest.TestCase):
    """`flow.py sid <prefix>` (`sid.py`): the one full id a prefix names, from `expect.json` then the coordinator's
    log; none and ambiguous say so (follow-ups once went to ids made up from 12-character prefixes)."""

    def test_a_prefix_gives_its_one_full_id(self):
        a, b = "ses_dcc677014ffeNmIU6XCM1Ixy2K", "ses_dcc677014ffeQ3rTzz0aa1b2c3"  # one 12-character prefix
        c, d = "ses_d9d5a9cccffe1Bo7mInPcTvXKA", "ses_d8989d270ffeM0vx1wiBGf4qXN"  # only the log's; an expect value
        work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, work)
        (work / "watch").mkdir()
        (work / "watch" / "expect.json").write_text(json.dumps({a: "owes READY", "rev": f"after {d} answers"}),
                                                    encoding="utf-8")
        (work / "coordinator-log.md").write_text(f"2026-01-02 18:20 SPAWN {b}; {a} again; {c} idle\n"
                                                 "2026-01-02 18:30 NOTE cut: ses_aaaa1111bbbbCCCC\n", encoding="utf-8")
        for prefix, code, said in (("ses_dcc677014ffeN", 0, a), ("dcc677014ffeQ", 0, b),  # `ses_` optional
                                   ("ses_d9d5a9", 0, c), ("d8989d27", 0, d),
                                   ("ses_dcc677014ffe", 2, f"{a}  (watch/expect.json)\n{b}  (coordinator-log.md)"),
                                   ("ses_dcc677014ffeX", 1, ""), ("ses_aaaa1111", 1, ""),  # a cut id never matches
                                   ("ses_dc", 2, ""), ("", 2, "")):                       # usage: too short
            out = io.StringIO()
            with self.subTest(prefix=prefix), contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(sid.main([prefix], work=work), code)
            self.assertEqual(out.getvalue().strip(), said, prefix)
        for verb in ("sid", "ready"):  # flow.py routes both to their own module: usage there, nothing read
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(flow.main([verb]), 2)
            self.assertIn(f"usage: flow.py {verb} ", err.getvalue())


if __name__ == "__main__":
    unittest.main()
