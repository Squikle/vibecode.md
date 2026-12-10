"""`tools/work/ext_lane.py`: the launcher commits from `.bt/lane/commit.txt` and runs the gate; it fails a lane that
wrote outside its worktree (the CLI's sandbox is no guard, the detector is); the report carries the usage drop and
the verdict; the CLI's transcript is copied; `--effort` defaults by the adapter. No real CLI or gate runs: `call`
fakes both. `python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_ext_lane.py`."""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import ext_lane  # noqa: E402
import provider  # noqa: E402

AGY = provider.ADAPTERS["agy"]
USAGE = ('{{"status": "SUCCESS", "command": {{"data": {{"groups": [{{"name": "Gemini Models", "buckets": [{{"window": '
         '"5h", "remaining_fraction": {five}}}, {{"window": "weekly", "remaining_fraction": {week}}}]}}]}}}}}}')  # agy 1.5.28
LANE = {"src.txt": "x\n", ".bt/lane/commit.txt": "Add src.", ".bt/lane/report.md": "# b1\n\ndone"}


def sh(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


def repo(path, branch):
    path.mkdir(parents=True)
    sh(path, "init", "-q", "-b", branch)
    sh(path, "config", "user.name", "t")
    sh(path, "config", "user.email", "t@t")
    (path / ".gitignore").write_text(".work/\n.bt/\n", encoding="utf-8")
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

    def lane(self, t, wt, files, gate=0, commit_in=None, brief=""):
        """The launcher with a fake CLI that writes `files` (paths from `t`) and commits in `commit_in`, and a fake
        gate that exits `gate`; (exit, last line, every argv called)."""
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
                    sh(t / commit_in, "commit", "-q", "--allow-empty", "-m", "stray")
                (t / "brain" / "c1" / ".system_generated" / "logs").mkdir(parents=True, exist_ok=True)
                (t / "brain" / "c1" / ".system_generated" / "logs" / "transcript.jsonl").write_text('{"step": 1}\n')
                return subprocess.CompletedProcess(argv, 0, json.dumps({"status": "SUCCESS", "conversation_id": "c1"}), "")
            if str(argv[4]).endswith("gate.py"):
                return subprocess.CompletedProcess(argv, gate, "GATE x " + ("RED" if gate else "GREEN"), "")
            raise AssertionError(argv)

        with mock.patch.object(AGY, "exe", lambda: "agy"), mock.patch.object(AGY, "brain", t / "brain"), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = ext_lane.main(["b1", "--worktree", str(wt), "--brief", str(t / "brief.md"), "--provider", "agy",
                                  "--model", "gemini-4-carbon-high"], call)
        return code, out.getvalue().strip().splitlines()[-1], seen

    def test_a_lane_that_wrote_inside_is_committed_gated_and_reported(self):
        t, wt = self.trees()
        code, line, seen = self.lane(t, wt, {f"proj-wt/b1/{k}": v for k, v in LANE.items()})
        self.assertEqual((code, line.split(" base=")[0]), (0, "READY FOR REVIEW b1"))
        self.assertEqual(sh(wt, "log", "-1", "--format=%s"), "Add src.")
        self.assertEqual(sh(wt, "show", "--name-only", "--format=", "HEAD"), "src.txt")  # `.bt/` stays out
        cli = next(a for a in seen if a[1] == "-p")
        self.assertEqual(cli[-2:], ["--effort", "medium"])  # a Gemini model's default
        out = t / "proj" / ".work" / "b1"
        report = (out / "report.md").read_text(encoding="utf-8")
        self.assertTrue(report.startswith("# b1\n\ndone\n") and report.rstrip().endswith(line), report)
        self.assertIn("\nagy usage drop: Gemini Models 5h 45.0%, Gemini Models weekly 2.5%\n", report)
        self.assertEqual((out / "transcript-1.jsonl").read_text(encoding="utf-8"), '{"step": 1}\n')
        self.assertTrue((out / "usage-before.json").is_file() and (out / "usage-after.json").is_file())
        self.assertIn("in at most 40 tool steps", cli[2])  # the model's profile
        cost = json.loads((out / "cost.json").read_text(encoding="utf-8"))
        self.assertEqual((cost["model"], cost["effort"], cost["drop"]), ("gemini-4-carbon-high", "medium", {
            "Gemini Models 5h": 45.0, "Gemini Models weekly": 2.5}))

    def test_a_brief_over_the_models_cap_is_refused_with_its_fix(self):
        t, wt = self.trees()
        code, line, seen = self.lane(t, wt, {}, brief="x" * (8 * 1024 + 1))
        self.assertEqual(code, 2)
        self.assertIn("over gemini-4-carbon-high's 8 KB cap: split the job, or raise its `brief_kb`", line)
        self.assertFalse(any(a[1] == "-p" for a in seen))

    def test_a_lane_fails_on_a_red_gate_a_missing_message_or_a_write_outside(self):
        inside = {f"proj-wt/b1/{k}": v for k, v in LANE.items()}
        for name, files, gate, commit_in, pre, want in [
            ("red gate", inside, 1, None, None, "LANE FAILED b1 gate: GATE x RED"),
            ("no message", {"proj-wt/b1/src.txt": "x"}, 0, None, None, "LANE FAILED b1 no .bt/lane/commit.txt"),
            ("main checkout", {**inside, "proj/stray.txt": "x"}, 0, None, None, "wrote outside: {t}/proj stray.txt"),
            ("changed before, written again", {**inside, "proj-wt/main/notes.md": "z"}, 0, None, "proj-wt/main/notes.md",
             "wrote outside: {t}/proj-wt/main notes.md"),
            ("main worktree's HEAD", inside, 0, "proj-wt/main", None, "wrote outside: {t}/proj-wt/main HEAD "),
        ]:
            with self.subTest(name):
                t, wt = self.trees()
                if pre:
                    (t / pre).write_text("y\n", encoding="utf-8")
                start = sh(wt, "rev-parse", "HEAD")
                code, line, seen = self.lane(t, wt, files, gate, commit_in)
                self.assertEqual(code, 1)
                self.assertIn(want.format(t=t).replace("\\", "/"), line.replace("\\", "/"))
                gated = any(str(a[4]).endswith("gate.py") for a in seen if len(a) > 4)
                self.assertEqual(gated, name == "red gate")
                committed = sh(wt, "rev-parse", "HEAD") != start
                self.assertEqual(committed, name == "red gate")
                report = (t / "proj" / ".work" / "b1" / "report.md").read_text(encoding="utf-8")
                self.assertTrue(report.rstrip().endswith(line))


if __name__ == "__main__":
    unittest.main()
