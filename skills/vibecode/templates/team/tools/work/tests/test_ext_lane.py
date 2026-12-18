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
import flow  # noqa: E402
import provider  # noqa: E402

AGY = provider.ADAPTERS["agy"]
USAGE = ('{{"status": "SUCCESS", "command": {{"data": {{"groups": [{{"name": "Gemini Models", "buckets": [{{"window": '
         '"5h", "remaining_fraction": {five}}}, {{"window": "weekly", "remaining_fraction": {week}}}]}}]}}}}}}')  # agy 1.5.28
LANE = {"src.txt": "x\n", ".bt/lane/commit.txt": "Add src.", ".bt/lane/report.md": "# b1\n\ndone"}

def brief_of(wt, cause="From: `b1`\n", spec=True):
    """A lane brief as `flow.py prompt lane` writes it (flow-templates/lane.md, filled as `flow.facts` fills it): the
    spec an absolute path in the main tree before the `**Worktree:**` one (no spec: its `<fill: ..>` hole); `cause`
    after it, the coordinator's `From:` line."""
    main = Path(wt).parent.parent / "proj"
    return flow.prompt("lane", {"id": "b1", "worktree": str(wt), "base": "main", "main_tree": str(main),
                                "work": str(main / ".work"), "review": "",
                                "spec": str(main / "docs" / "specs" / "b1.md") if spec else "<fill: spec path>"}) + cause

INSIDE = {f"proj-wt/b1/{k}": v for k, v in LANE.items()}
OWED = "FAIL gate          NO GATE ON HEAD 1: no run\nREADY-CHECK b1 FAIL 1 (0s)"  # no gate of the head yet
RED_CHECK = "\n".join(["READY-CHECK b1 head=1 base=2 tree=x",  # ready_check.main's rows
                       f"{'PASS':4} {'diff':13} 1 files",
                       f"{'FAIL':4} {'row':13} no Row: line", "     fix: `Row: <n>|none` on line 2",
                       f"{'FAIL':4} {'tests':13} lk test: 1 red", "     fix: python3 -I tools/work/lk.py test tests",
                       "READY-CHECK b1 FAIL 2 (3s)"])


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

    def lane(self, t, wt, files, gate=0, commit_in=None, brief=None, other=None, gate_files=None, accept=None,
             ready=(0, "READY-CHECK b1 PASS", None), status="SUCCESS", extra=(), cli_error=None):
        """The launcher with a fake CLI that writes `files` (paths from `t`), commits in `commit_in` (as the CLI: its
        env) and in `other` (as another session: `commit -a`, committer `integrator`) and replies `status` (or
        raises `cli_error`: the launcher killed during it), a fake `flow.py ready-check` (`ready`: its exit, stdout
        and the files it writes) and a fake gate that writes `gate_files` and exits `gate`; `brief` defaults to
        `BRIEF` for `wt`; `extra` args; with `accept`, a second run `--accept-outside <accept>`. (exit, last line,
        every argv called)."""
        (t / "brief.md").write_text(brief_of(wt) if brief is None else brief, encoding="utf-8")
        seen, usages = [], [USAGE.format(five=0.75, week=0.9)] * 2 + [USAGE.format(five=0.3, week=0.875)]

        def call(argv, **kw):
            seen.append(argv)
            if argv[1:3] == ["usage", "--json"]:
                return subprocess.CompletedProcess(argv, 0, usages.pop(0), "")
            if argv[1] == "-p":
                if cli_error:
                    raise cli_error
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
                return subprocess.CompletedProcess(argv, 0, json.dumps({"status": status, "conversation_id": "c1"}), "")
            if str(argv[4]).endswith("gate.py"):
                for rel, text in (gate_files or {}).items():
                    (t / rel).parent.mkdir(parents=True, exist_ok=True)
                    (t / rel).write_text(text, encoding="utf-8")
                return subprocess.CompletedProcess(argv, gate, "GATE x " + ("RED" if gate else "GREEN"), "")
            if str(argv[4]).endswith("flow.py"):
                for rel, text in (ready[2] or {}).items():
                    (t / rel).parent.mkdir(parents=True, exist_ok=True)
                    (t / rel).write_text(text, encoding="utf-8")
                return subprocess.CompletedProcess(argv, ready[0], ready[1], "")
            raise AssertionError(argv)

        args = ["b1", "--worktree", str(wt), "--brief", str(t / "brief.md"), "--provider", "agy",
                "--model", "gemini-4-carbon-high", *extra]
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
        runs = [str(a[4]) for a in seen if len(a) > 4 and str(a[4]).endswith(("flow.py", "gate.py"))]
        self.assertEqual([Path(r).name for r in runs], ["flow.py", "gate.py"])  # the quick check before the gate
        check = next(a for a in seen if len(a) > 4 and str(a[4]).endswith("flow.py"))
        self.assertEqual(check[5:], ["ready-check", "b1", "--head", sh(wt, "rev-parse", "HEAD"), "--base",
                                     line.split(" base=")[1].split()[0], "--tree", str(wt)])
        self.assertIn("runs `flow.py ready-check b1` and the gate", cli[2])
        self.assertNotIn("--add-dir", cli)  # no `ready_tests` python: the lane runs python3

    def test_the_ready_tests_python_is_the_lanes_test_python(self):
        """The source project's lesson 714: a lane could not run the venv python its tests need. The kit's: the
        `--python` of `ready_tests` in tools/ci/ci.json (what `flow.py ready-check` runs `lk.py test` with)."""
        t, wt = self.trees()
        venv = t / "env"
        (venv / "bin").mkdir(parents=True)
        (venv / "pyvenv.cfg").write_text("home = x\n", encoding="utf-8")
        py = venv / "bin" / "python"
        for name, tests, want in [
            ("none", None, None), ("no python", [["tests"]], None),
            ("its flag", [["tests"], ["--python", str(py)]], py),
            ("flag=value: not lk.py test's form", [["--python=" + str(py), "-k", "x"]], None),
            ("relative: from the tree, as lk.py test", [["--python", "env/bin/python"]], wt / "env" / "bin" / "python"),
        ]:
            with self.subTest(name):
                (wt / "tools" / "ci").mkdir(parents=True, exist_ok=True)
                (wt / "tools" / "ci" / "ci.json").write_text(json.dumps({"ready_tests": tests} if tests else {}))
                self.assertEqual(ext_lane.test_python(wt), want)
        (wt / "tools" / "ci" / "ci.json").write_text(json.dumps({"ready_tests": [["--python", str(py), "tests"]]}))
        sh(wt, "add", "-A")
        sh(wt, "commit", "-qm", "ready tests")
        code, line, seen = self.lane(t, wt, INSIDE)
        self.assertEqual(code, 0, line)
        cli = next(a for a in seen if a[1] == "-p")
        self.assertIn(["--add-dir", str(venv)], [cli[i:i + 2] for i in range(len(cli))])
        self.assertIn(f"Run the tests with {py}: run and read it, never install into it", cli[2])
        pol = json.loads((t / "proj" / ".work" / "b1" / "agy-settings.json").read_text(encoding="utf-8"))["permissions"]
        self.assertIn(f"command({py})", pol["allow"])
        self.assertIn(f"read_file({venv})", pol["allow"])
        self.assertIn(f"write_file({venv})", pol["deny"])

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

    def test_a_lone_fail_gate_is_owed_to_the_gate_this_launcher_runs(self):
        """The source project's gemini-gate-owed: the ready-check runs before any gate of the head, so its `FAIL gate`
        (NO GATE ON HEAD) alone passes; the launcher's gate runs next and decides."""
        t, wt = self.trees()
        code, line, seen = self.lane(t, wt, INSIDE, ready=(1, OWED, None))
        self.assertEqual((code, line.split(" base=")[0]), (0, "READY FOR REVIEW b1"))
        self.assertTrue(any(str(a[4]).endswith("gate.py") for a in seen if len(a) > 4))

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
        for name, files, gate, commit_in, pre, gate_files, want, *ready in [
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
            ("ready-check FAIL", INSIDE, 0, None, None, None, "LANE FAILED b1 ready-check exit=1: FAIL row, tests "
             "(ready-1.log) soft-denied=0", (1, RED_CHECK, None)),
            ("gate owed, then red", INSIDE, 1, None, None, None, "LANE FAILED b1 gate: GATE x RED", (1, OWED, None)),
            ("ready-check FAIL gate and from", INSIDE, 0, None, None, None, "LANE FAILED b1 ready-check exit=1: FAIL "
             "gate, from (ready-1.log)", (1, "FAIL gate  NO GATE ON HEAD 1\nFAIL from  no From: line\nREADY-CHECK b1 "
                                         "FAIL 2 (0s)", None)),
            ("ready-check exit 2", INSIDE, 0, None, None, None, "LANE FAILED b1 ready-check exit=2: FAIL gate (ready-1.log)",
             (2, OWED, None)),
            ("during the ready-check", INSIDE, 0, None, None, None,
             "LANE FAILED b1 wrote outside: ready-check: {t}/proj stray.txt", (0, "READY-CHECK b1 PASS", stray)),
        ]:
            with self.subTest(name):
                t, wt = self.trees()
                if pre:
                    (t / pre).parent.mkdir(parents=True, exist_ok=True)
                    (t / pre).write_text("y\n", encoding="utf-8")
                start = sh(wt, "rev-parse", "HEAD")
                code, line, seen = self.lane(t, wt, files, gate, commit_in, gate_files=gate_files,
                                             **({"ready": ready[0]} if ready else {}))
                self.assertEqual(code, 1)
                self.assertIn(want.format(t=t).replace("\\", "/"), line.replace("\\", "/"))
                gated = any(str(a[4]).endswith("gate.py") for a in seen if len(a) > 4)
                self.assertEqual(gated, name in ("red gate", "during the gate", "gate owed, then red"))
                committed = sh(wt, "rev-parse", "HEAD") != start
                self.assertEqual(committed, gated or name.startswith(("ready-check", "during the ready")))
                self.assertTrue(self.report(t).rstrip().endswith(line))
                if name == "ready-check FAIL":
                    self.assertIn("\n" + "\n".join(RED_CHECK.splitlines()[2:6]) + "\n\n", self.report(t))
                    self.assertIn(RED_CHECK, (t / "proj" / ".work" / "b1" / "ready-1.log").read_text(encoding="utf-8"))

    def test_another_committers_commit_is_a_note_and_accept_outside_finishes_a_false_fail(self):
        t, wt = self.trees()
        m = t / "proj-wt" / "main"
        (m / "café.md").write_text("x\n", encoding="utf-8")  # a non-ASCII path: git quotes it unless `-z`
        sh(m, "add", "-A")
        sh(m, "commit", "-qm", "add")
        for f in ("notes.md", "café.md"):
            (m / f).write_text("y\n", encoding="utf-8")  # another session's edits, committed
        code, line, seen = self.lane(t, wt, INSIDE, other="proj-wt/main")
        self.assertEqual(code, 0, line)
        self.assertIn("by another committer (2 paths): not the lane's", self.report(t))
        t, wt = self.trees()
        code, line, seen = self.lane(t, wt, {**INSIDE, "proj/stray.txt": "x"}, accept="a stray of mine")
        self.assertEqual((code, line.split(" base=")[0]), (0, "READY FOR REVIEW b1"))
        self.assertEqual(sum(1 for a in seen if a[1] == "-p"), 1)  # the CLI ran once
        report = self.report(t)
        self.assertIn("\naccepted outside: a stray of mine (set aside by hand: LANE FAILED b1 wrote outside: ", report)
        self.assertIn("\nagy usage drop: Gemini Models 5h 45.0%", report)
        self.assertEqual(sh(wt, "log", "-1", "--format=%s"), "Add src.")

    def test_the_brief_names_this_worktree_and_its_cause_and_no_main_tree_is_a_lane(self):
        """The source project's lessons 842 (a lane relaunched with `--worktree` at the main tree: the launcher
        commits there) and 813 (a brief whose `From:` line named no known ref). A slash command's one-part path is no
        worktree, nor is the spec's absolute path named before the `**Worktree:**` one (the review of the port: every
        templated brief was refused); a brief with no `From:` line passes when its batch has a spec or its own BACKLOG
        or HANDOVER row (each its cause, `cause.row_cause`): a templated brief carries no `From:` line."""
        for name, where, brief, want in [
            ("the main checkout", "proj", None, "is a main tree"),
            ("the main worktree", "proj-wt/main", None, "is a main tree"),
            ("no path", None, "From: `b1`\n", "names no worktree; fix: **Worktree:** `<its absolute path>`"),
            ("another tree", None, "b2", "is not the brief's worktree"),
            ("another batch", None, "b9", "the brief is for batch b9, not b1"),
            ("a slash command first", None, "Run `/ask` when stuck.\n", None),
            ("an unknown From: ref", None, "endpoint", "brief From: line names no ref: From: `endpoint`; fix: From: `b1`"),
            ("no From: line, no spec and no row", None, "", "brief has no From: line, and b1 no spec and no BACKLOG"),
            ("no From: line and a spec", None, "", None),
            ("no From: line, no spec and a BACKLOG row", None, "nospec", None),
            ("no From: line, no spec and a HANDOVER row", None, "nospec", None),
        ]:
            with self.subTest(name):
                t, wt = self.trees()
                at = t / where if where else wt
                text = {"b2": brief_of(t / "proj-wt" / "b2"), "endpoint": brief_of(wt, "From: `endpoint`\n"),
                        "b9": brief_of(wt).replace("**Batch:** `b1`", "**Batch:** `b9`", 1),
                        "": brief_of(wt, ""), "nospec": brief_of(wt, "", spec=False)}.get(brief, brief)
                if brief and brief.startswith("Run"):
                    text = brief + brief_of(wt)
                if name.endswith("a spec"):
                    (wt / "docs" / "specs").mkdir(parents=True)
                    (wt / "docs" / "specs" / "b1.md").write_text("# b1\n", encoding="utf-8")
                if name.endswith("row") and "no row" not in name:
                    (wt / "docs").mkdir(parents=True, exist_ok=True)
                    (wt / "docs" / f"{name.split()[-2]}.md").write_text("| Id | Why |\n|---|---|\n| `b1` | x |\n",
                                                                         encoding="utf-8")
                start = sh(at, "rev-parse", "HEAD")
                code, line, seen = self.lane(t, at, INSIDE, brief=text)
                if want is None:
                    self.assertEqual((code, line.split(" base=")[0]), (0, "READY FOR REVIEW b1"))
                    continue
                self.assertEqual(code, 1)
                self.assertTrue(line.startswith("LANE FAILED b1 ") and want in line, line)
                self.assertFalse(any(a[1] == "-p" for a in seen))  # refused before the CLI starts
                self.assertEqual(sh(at, "rev-parse", "HEAD"), start)

    def test_a_build_round_keeps_the_report_and_drops_the_last_message_and_research_commits_nothing(self):
        """The source project's lesson 723: a build round appends to `.bt/lane/report.md`; an earlier run's
        `commit.txt` is not this run's message. `--research`: no commit, ready-check or gate; its report alone, fresh
        each run; a commit or an edit fails it."""
        t, wt = self.trees()
        (wt / ".bt" / "lane").mkdir(parents=True)
        (wt / ".bt" / "lane" / "report.md").write_text("# round 1\n", encoding="utf-8")
        (wt / ".bt" / "lane" / "commit.txt").write_text("Old message.", encoding="utf-8")
        code, line, seen = self.lane(t, wt, {"proj-wt/b1/src.txt": "x\n"})
        self.assertIn("LANE FAILED b1 no .bt/lane/commit.txt", line)
        self.assertTrue(self.report(t).startswith("# round 1\n"), self.report(t))
        found = {"proj-wt/b1/.bt/lane/report.md": "# found\n"}
        for name, files, old, commit_in, want in [
            ("a report", found, None, None, "RESEARCH DONE b1 report="),
            ("an old report only", {}, "# old\n", None, "LANE FAILED b1 no report soft-denied=0"),
            ("an edit", {**found, "proj-wt/b1/notes.md": "y\n"}, None, None, "LANE FAILED b1 research wrote notes.md"),
            ("a commit", found, None, "proj-wt/b1", "LANE FAILED b1 research made a commit"),
            ("cut off", found, None, None, "LANE FAILED b1 status=QUOTA"),
        ]:
            with self.subTest(name):
                t, wt = self.trees()
                if old:
                    (wt / ".bt" / "lane").mkdir(parents=True)
                    (wt / ".bt" / "lane" / "report.md").write_text(old, encoding="utf-8")
                code, line, seen = self.lane(t, wt, files, commit_in=commit_in, extra=["--research"],
                                             status="QUOTA" if name == "cut off" else "SUCCESS")
                self.assertEqual(code, 0 if name == "a report" else 1, line)
                self.assertTrue(line.startswith(want), line)
                self.assertFalse(any(len(a) > 4 and str(a[4]).endswith(("flow.py", "gate.py")) for a in seen))
                cli = next(a for a in seen if a[1] == "-p")
                self.assertIn("This job is research only: write your findings to .bt/lane/report.md", cli[2])
                self.assertIn("Stop after 20 tool steps", cli[2])  # the profile's conversations, as a build's
                self.assertNotIn("--add-dir", cli)  # no test python: research runs no tests
                if name == "a report":
                    out = t / "proj" / ".work" / "b1" / "report.md"
                    self.assertEqual(line, f"RESEARCH DONE b1 report={out}")
                    self.assertTrue(self.report(t).startswith("# found\n") and self.report(t).rstrip().endswith(line))
                    self.assertEqual(sh(wt, "status", "--porcelain"), "")

    def test_a_cut_run_is_neither_committed_nor_checked_and_its_number_stays_taken(self):
        """The source project's gemini-lane-fixes: a run with no SUCCESS (quota, crash) leaves its changes
        uncommitted and runs no check; a launcher killed during the CLI still holds run n (`<cli>-<n>.err` first),
        so `--accept-outside` never finishes on an earlier run's reply."""
        t, wt = self.trees()
        start = sh(wt, "rev-parse", "HEAD")
        code, line, seen = self.lane(t, wt, INSIDE, status="QUOTA")
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("LANE FAILED b1 status=QUOTA soft-denied=0"), line)
        self.assertEqual(sh(wt, "rev-parse", "HEAD"), start)
        self.assertFalse(any(len(a) > 4 and str(a[4]).endswith(("flow.py", "gate.py")) for a in seen))
        out = t / "proj" / ".work" / "b1"
        with self.assertRaises(RuntimeError):
            self.lane(t, wt, {}, cli_error=RuntimeError("killed"))
        self.assertEqual(((out / "agy-2.err").is_file(), (out / "agy-2.json").is_file()), (True, False))
        self.assertEqual(ext_lane.last_run(out, "agy"), 2)
        with mock.patch.object(AGY, "exe", lambda: "agy"), contextlib.redirect_stdout(io.StringIO()) as said:
            code = ext_lane.main(["b1", "--worktree", str(wt), "--brief", str(t / "brief.md"), "--provider", "agy",
                                  "--model", "gemini-4-carbon-high", "--accept-outside", "x"], lambda *a, **k: None)
        self.assertEqual(code, 1)
        self.assertIn(f"LANE FAILED b1 --accept-outside: run 2 left no reply, {out / 'agy-2.json'} is missing",
                      said.getvalue())

    def test_accept_outside_with_no_earlier_run_fails_and_a_vanished_file_has_no_mtime(self):
        t, wt = self.trees()
        self.assertIsNone(ext_lane.mtime(t / "gone"))
        (t / "brief.md").write_text(brief_of(wt), encoding="utf-8")
        with mock.patch.object(AGY, "exe", lambda: "agy"), contextlib.redirect_stdout(io.StringIO()) as out:
            code = ext_lane.main(["b1", "--worktree", str(wt), "--brief", str(t / "brief.md"), "--provider", "agy",
                                  "--model", "gemini-4-carbon-high", "--accept-outside", "x"], lambda *a, **k: None)
        self.assertEqual(code, 1)
        self.assertIn("LANE FAILED b1 --accept-outside: no earlier run", out.getvalue())


if __name__ == "__main__":
    unittest.main()
