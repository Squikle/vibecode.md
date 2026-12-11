"""`tools/work/ext_lane.py`: the launcher commits from `.bt/lane/commit.txt` and runs the gate; it fails a lane that
wrote outside its worktree, during the CLI's run or the gate's (the CLI's sandbox is no guard, the detector is), but
notes another committer's commits; `--accept-outside` finishes a falsely failed lane; the report carries the usage
drop, the transcript lines and the verdict; the effort and the conversations (a handoff starts a fresh one) follow
the model's profile. No real CLI or gate runs: `call`
fakes both. `python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_ext_lane.py`."""
import contextlib
import io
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

HERE = kit_tree.WORK
sys.path.insert(0, str(HERE))
import ext_lane  # noqa: E402
import provider  # noqa: E402

AGY = provider.ADAPTERS["agy"]
USAGE = ('{{"status": "SUCCESS", "command": {{"data": {{"groups": [{{"name": "Gemini Models", "buckets": [{{"window": '
         '"5h", "remaining_fraction": {five}}}, {{"window": "weekly", "remaining_fraction": {week}}}]}}]}}}}}}')  # agy 1.5.28
LANE = {"src.txt": "x\n", ".bt/lane/commit.txt": "Add src.", ".bt/lane/report.md": "# b1\n\ndone"}
INSIDE = {f"proj-wt/b1/{k}": v for k, v in LANE.items()}


def sh(cwd, *args, env=None):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          env=env).stdout.strip()


def repo(path, branch):
    path.mkdir(parents=True)
    sh(path, "init", "-q", "-b", branch)
    sh(path, "config", "user.name", "t")
    sh(path, "config", "user.email", "t@t")
    (path / ".gitignore").write_text(".work/\n.bt/\nnode_modules/\n.venv/\n", encoding="utf-8")
    (path / "notes.md").write_text("x\n", encoding="utf-8")
    sh(path, "add", "-A")
    sh(path, "commit", "-qm", "start")


class Lane(unittest.TestCase):
    def trees(self):
        """A main checkout `proj` (branch `home`), its `main` worktree and the lane's `b1` beside it."""
        t = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, t, ignore_errors=True)
        repo(t / "proj", "home")
        sh(t / "proj", "branch", "main")
        sh(t / "proj", "worktree", "add", "-q", str(t / "proj-wt" / "main"), "main")
        sh(t / "proj", "worktree", "add", "-q", "-b", "b1", str(t / "proj-wt" / "b1"), "main")
        return t, t / "proj-wt" / "b1"

    def lane(self, t, wt, files, gate=0, commit_in=None, brief="", other=None, gate_files=None, accept=None):
        """The launcher with a fake CLI that writes `files` (paths from `t`), commits in `commit_in` (as the CLI: its
        env) and in `other` (as another session: `commit -a`, committer `integrator`), and a fake gate that writes
        `gate_files` and exits `gate`; with `accept`, a second run `--accept-outside <accept>`. (exit, last line,
        every argv called)."""
        (t / "brief.md").write_text(brief, encoding="utf-8")
        seen, usages = [], [USAGE.format(five=0.75, week=0.9)] * 2 + [USAGE.format(five=0.3, week=0.875)]

        def call(argv, **kw):
            seen.append(argv)
            if argv[1:3] == ["usage", "--json"]:
                return subprocess.CompletedProcess(argv, 0, usages.pop(0), "")
            if argv[1] == "-p":
                for rel, text in files.items():
                    (t / rel).parent.mkdir(parents=True, exist_ok=True)
                    (t / rel).write_text(text, encoding="utf-8")
                if commit_in:
                    sh(t / commit_in, "commit", "-q", "--allow-empty", "-m", "stray", env=kw.get("env"))
                if other:
                    sh(t / other, "commit", "-qa", "--allow-empty", "-m", "merge",
                       env={**os.environ, "GIT_COMMITTER_NAME": "integrator"})
                (t / "brain" / "c1" / ".system_generated" / "logs").mkdir(parents=True, exist_ok=True)
                (t / "brain" / "c1" / ".system_generated" / "logs" / "transcript.jsonl").write_text('{"step": 1}\n')
                return subprocess.CompletedProcess(argv, 0, json.dumps({"status": "SUCCESS", "conversation_id": "c1"}), "")
            if str(argv[4]).endswith("gate.py"):
                for rel, text in (gate_files or {}).items():
                    (t / rel).parent.mkdir(parents=True, exist_ok=True)
                    (t / rel).write_text(text, encoding="utf-8")
                return subprocess.CompletedProcess(argv, gate, "GATE x " + ("RED" if gate else "GREEN"), "")
            raise AssertionError(argv)

        args = ["b1", "--worktree", str(wt), "--brief", str(t / "brief.md"), "--provider", "agy",
                "--model", "gemini-4-carbon-high"]
        with mock.patch.object(AGY, "exe", lambda: "agy"), mock.patch.object(AGY, "brain", t / "brain"), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = ext_lane.main(args, call)
            if accept:
                self.assertEqual(code, 1)
                self.assertIn("wrote outside", out.getvalue())
                code = ext_lane.main(args + ["--accept-outside", accept], call)
        return code, out.getvalue().strip().splitlines()[-1], seen

    def report(self, t):
        return (t / "proj" / ".work" / "b1" / "report.md").read_text(encoding="utf-8")

    def test_a_lane_that_wrote_inside_is_committed_gated_and_reported(self):
        t, wt = self.trees()
        code, line, seen = self.lane(t, wt, INSIDE)
        self.assertEqual((code, line.split(" base=")[0]), (0, "READY FOR REVIEW b1"))
        self.assertEqual(sh(wt, "log", "-1", "--format=%s"), "Add src.")
        self.assertEqual(sh(wt, "show", "--name-only", "--format=", "HEAD"), "src.txt")  # `.bt/` stays out
        clis = [a for a in seen if a[1] == "-p"]
        self.assertEqual(len(clis), 1)  # no handoff written: one conversation
        cli = clis[0]
        self.assertNotIn("--effort", cli)  # the id's suffix is its only effort
        self.assertIn(["--model", "gemini-4-carbon-high"], [cli[i:i + 2] for i in range(len(cli))])
        out = t / "proj" / ".work" / "b1"
        report = self.report(t)
        self.assertTrue(report.startswith("# b1\n\ndone\n") and report.rstrip().endswith(line), report)
        self.assertIn("\nagy usage drop: Gemini Models 5h 45.0%, Gemini Models weekly 2.5%\ntranscript: "
                      "transcript-1.jsonl\n", report)
        self.assertEqual((out / "transcript-1.jsonl").read_text(encoding="utf-8"), '{"step": 1}\n')
        self.assertTrue((out / "usage-before.json").is_file() and (out / "usage-after.json").is_file())
        self.assertIn("Stop after 20 tool steps: if the job is not done by then, write .bt/lane/handoff.md", cli[2])
        cost = json.loads((out / "cost.json").read_text(encoding="utf-8"))
        self.assertEqual((cost["model"], cost["effort"], cost["drop"]), ("gemini-4-carbon-high", "high", {
            "Gemini Models 5h": 45.0, "Gemini Models weekly": 2.5}))

    def test_a_profile_effort_runs_the_suffixed_id_at_that_effort(self):
        """Switching a model's effort is a data change: its `PROFILES` row's `effort` swaps the id's suffix."""
        t, wt = self.trees()
        row = {**provider.PROFILES["gemini-4-carbon-high"], "effort": "medium"}
        with mock.patch.dict(provider.PROFILES, {"gemini-4-carbon-high": row}):
            code, line, seen = self.lane(t, wt, INSIDE)
        cli = next(a for a in seen if a[1] == "-p")
        self.assertEqual(code, 0)
        self.assertIn(["--model", "gemini-4-carbon-medium"], [cli[i:i + 2] for i in range(len(cli))])
        self.assertNotIn("--effort", cli)
        out = t / "proj" / ".work" / "b1"
        self.assertEqual(json.loads((out / "builder.json").read_text(encoding="utf-8"))["model"], "gemini-4-carbon-medium")
        self.assertEqual(json.loads((out / "cost.json").read_text(encoding="utf-8"))["effort"], "medium")

    def test_a_handoff_starts_a_fresh_conversation_and_a_model_without_compact_runs_one(self):
        """The owner 2026-12-10, "compact sooner for gemini": agy has no headless compaction key, so the profile's
        `compact` cuts the step budget into fresh conversations, each started from the last one's handoff."""
        t, wt = self.trees()
        code, line, seen = self.lane(t, wt, {**INSIDE, "proj-wt/b1/.bt/lane/handoff.md": "half done"})
        self.assertEqual((code, line.split(" base=")[0]), (0, "READY FOR REVIEW b1"))
        clis = [a[2] for a in seen if a[1] == "-p"]
        self.assertEqual(len(clis), 2)
        self.assertNotIn(".bt/lane/handoff-", clis[0])
        self.assertIn("read .bt/lane/handoff-1.md first", clis[1])
        self.assertIn("Do it in at most 20 tool steps.", clis[1])
        out = t / "proj" / ".work" / "b1"
        self.assertEqual((out / "handoff-1.md").read_text(encoding="utf-8"), "half done")
        self.assertTrue(all((out / f).is_file() for f in ("agy-1.json", "agy-2.json", "transcript-2.jsonl")))
        self.assertIn("\ntranscript: transcript-1.jsonl\nhandoff: conversation 1 stopped after its 20 steps: "
                      "handoff-1.md\ntranscript: transcript-2.jsonl\n", self.report(t))
        self.assertEqual(sh(wt, "show", "--name-only", "--format=", "HEAD"), "src.txt")  # handoffs stay out
        t, wt = self.trees()
        row = {**provider.PROFILES["gemini-4-carbon-high"], "compact": None}
        with mock.patch.dict(provider.PROFILES, {"gemini-4-carbon-high": row}):
            code, line, seen = self.lane(t, wt, {**INSIDE, "proj-wt/b1/.bt/lane/handoff.md": "half done"})
        clis = [a[2] for a in seen if a[1] == "-p"]
        self.assertEqual((code, len(clis)), (0, 1))
        self.assertIn("Do it in at most 40 tool steps.", clis[0])
        self.assertNotIn("handoff", clis[0])

    def test_a_path_another_committer_touched_counts_while_it_stays_changed(self):
        """The source project's gemini-sandbox review 2, finding 1: a lane's write after another session's commit of the same path."""
        notes, before = [], {"T": ("h1", {"a.md": (" M", 1), "b.md": (" M", 1)})}
        with mock.patch.object(ext_lane, "moved", lambda tree, old, new, lane: {"a.md", "b.md"}):
            self.assertEqual(ext_lane.outside(before, {"T": ("h2", {"b.md": (" M", 2)})}, "ext-lane-b1", notes),
                             ["T b.md"])
        self.assertTrue(notes[0].startswith("note: T HEAD h1..h2 by another committer (2 paths)"))

    def test_a_brief_over_the_models_cap_is_refused_with_its_fix(self):
        t, wt = self.trees()
        code, line, seen = self.lane(t, wt, {}, brief="x" * (8 * 1024 + 1))
        self.assertEqual(code, 2)
        self.assertIn("over gemini-4-carbon-high's 8 KB cap: split the job, or raise its `brief_kb`", line)
        self.assertFalse(any(a[1] == "-p" for a in seen))

    def test_a_lane_fails_on_a_red_gate_a_missing_message_or_a_write_outside(self):
        stray = {"proj/stray.txt": "x"}
        for name, files, gate, commit_in, pre, gate_files, want in [
            ("red gate", INSIDE, 1, None, None, None, "LANE FAILED b1 gate: GATE x RED"),
            ("no message", {"proj-wt/b1/src.txt": "x"}, 0, None, None, None, "LANE FAILED b1 no .bt/lane/commit.txt"),
            ("main checkout", {**INSIDE, **stray}, 0, None, None, None, "wrote outside: {t}/proj stray.txt"),
            ("changed before, written again", {**INSIDE, "proj-wt/main/notes.md": "z"}, 0, None, "proj-wt/main/notes.md",
             None, "wrote outside: {t}/proj-wt/main notes.md"),
            ("main worktree's HEAD", INSIDE, 0, "proj-wt/main", None, None, "wrote outside: {t}/proj-wt/main HEAD "),
            ("an install's sentinel", {**INSIDE, "proj/web/node_modules/.package-lock.json": "{}"}, 0, None,
             "proj/web/node_modules/.package-lock.json", None,
             "wrote outside: {t}/proj web/node_modules/.package-lock.json"),
            ("a venv's config", {**INSIDE, "proj/.venv/pyvenv.cfg": "home = x"}, 0, None, "proj/.venv/pyvenv.cfg",
             None, "wrote outside: {t}/proj .venv/pyvenv.cfg"),
            ("the shared hooks", {**INSIDE, "proj/.git/hooks/pre-commit": "x"}, 0, None, None, None,
             "wrote outside: {t}/proj .git/hooks/pre-commit"),  # every session's commit runs them
            ("during the gate", INSIDE, 0, None, None, stray, "LANE FAILED b1 wrote outside: gate: {t}/proj stray.txt"),
        ]:
            with self.subTest(name):
                t, wt = self.trees()
                if pre:
                    (t / pre).parent.mkdir(parents=True, exist_ok=True)
                    (t / pre).write_text("y\n", encoding="utf-8")
                start = sh(wt, "rev-parse", "HEAD")
                code, line, seen = self.lane(t, wt, files, gate, commit_in, gate_files=gate_files)
                self.assertEqual(code, 1)
                self.assertIn(want.format(t=t).replace("\\", "/"), line.replace("\\", "/"))
                gated = any(str(a[4]).endswith("gate.py") for a in seen if len(a) > 4)
                self.assertEqual(gated, name in ("red gate", "during the gate"))
                committed = sh(wt, "rev-parse", "HEAD") != start
                self.assertEqual(committed, gated)
                self.assertTrue(self.report(t).rstrip().endswith(line))

    def test_another_committers_commit_is_a_note_and_accept_outside_finishes_a_false_fail(self):
        t, wt = self.trees()
        (t / "proj-wt" / "main" / "notes.md").write_text("y\n", encoding="utf-8")  # another session's edit, committed
        code, line, seen = self.lane(t, wt, INSIDE, other="proj-wt/main")
        self.assertEqual(code, 0, line)
        self.assertIn("by another committer (1 paths): not the lane's", self.report(t))
        t, wt = self.trees()
        code, line, seen = self.lane(t, wt, {**INSIDE, "proj/stray.txt": "x"}, accept="a stray of mine")
        self.assertEqual((code, line.split(" base=")[0]), (0, "READY FOR REVIEW b1"))
        self.assertEqual(sum(1 for a in seen if a[1] == "-p"), 1)  # the CLI ran once
        report = self.report(t)
        self.assertIn("\naccepted outside: a stray of mine (set aside by hand: LANE FAILED b1 wrote outside: ", report)
        self.assertIn("\nagy usage drop: Gemini Models 5h 45.0%", report)
        self.assertEqual(sh(wt, "log", "-1", "--format=%s"), "Add src.")

    def test_accept_outside_with_no_earlier_run_fails_and_a_vanished_file_has_no_mtime(self):
        t, wt = self.trees()
        self.assertIsNone(ext_lane.mtime(t / "gone"))
        (t / "brief.md").write_text("", encoding="utf-8")
        with mock.patch.object(AGY, "exe", lambda: "agy"), contextlib.redirect_stdout(io.StringIO()) as out:
            code = ext_lane.main(["b1", "--worktree", str(wt), "--brief", str(t / "brief.md"), "--provider", "agy",
                                  "--model", "gemini-4-carbon-high", "--accept-outside", "x"], lambda *a, **k: None)
        self.assertEqual(code, 1)
        self.assertIn("LANE FAILED b1 --accept-outside: no earlier run", out.getvalue())


if __name__ == "__main__":
    unittest.main()
