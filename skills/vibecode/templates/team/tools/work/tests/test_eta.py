"""eta.py: an estimate from measured merges, never a guess ("2-3 days" for 13 rows where 3 merges an hour were
measured), on a planted `main` with `--no-ff` merges. `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import importlib.util
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
T0 = 1_796_000_000  # a planted history's first commit
H, MIN = 3600, 60
EVERY_20 = [(i * 20 * MIN - H, i * 20 * MIN) for i in range(1, 7)]  # 6 merges 20 min apart, each lane 1 h


def module():
    spec = importlib.util.spec_from_file_location("eta", WORK / "eta.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rmtree(path):
    """Git's object files are read-only: some systems remove them only after a chmod."""
    for f in Path(path).rglob("*"):
        if f.is_file():
            os.chmod(f, stat.S_IWRITE)
    shutil.rmtree(path, True)


def git(repo, *args, at=T0):
    env = {**os.environ, "GIT_AUTHOR_DATE": f"@{at} +0000", "GIT_COMMITTER_DATE": f"@{at} +0000",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "-C", str(repo), "-c", "core.autocrlf=false", *args], check=True, env=env,
                   capture_output=True)


class Eta(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree, self.tmp)

    def tool(self, *args):
        env = {k: v for k, v in os.environ.items() if k not in ("PACER_PY", "OPENCODE_SESSION_ID")}
        env["XDG_CONFIG_HOME"] = str(self.tmp / "config")  # no pacer installed
        return subprocess.run([sys.executable, "-I", "-X", "utf8", str(WORK / "eta.py"), *args], capture_output=True,
                              text=True, encoding="utf-8", timeout=120, env=env)

    def plant(self, lanes, pull_at=None):
        """A `main` with one `--no-ff` merge per (lane start, merge) in seconds after T0; a pull's merge at `pull_at`."""
        repo = Path(tempfile.mkdtemp(dir=self.tmp)) / "repo"  # one per call: a subtest plants its own
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        (repo / "f").write_text("0", encoding="utf-8")
        git(repo, "add", "f")
        git(repo, "commit", "-q", "-m", "root")
        merges = [(s, m, f"Merge branch 'b{i}'") for i, (s, m) in enumerate(lanes)]
        if pull_at is not None:
            merges.append((pull_at - 50 * H, pull_at, "Merge remote-tracking branch 'origin/main'"))
        for i, (start, at, subject) in enumerate(sorted(merges, key=lambda x: x[1])):
            git(repo, "checkout", "-q", "-b", f"x{i}")
            (repo / f"x{i}").write_text(str(i), encoding="utf-8")
            git(repo, "add", f"x{i}")
            git(repo, "commit", "-q", "-m", f"work {i}", at=T0 + int(start))
            git(repo, "checkout", "-q", "main")
            git(repo, "merge", "-q", "--no-ff", f"x{i}", "-m", subject, at=T0 + int(at))
        return repo

    def eta(self, lanes, *args, rows=None, results=(), pull_at=None):
        repo = self.plant(lanes, pull_at)
        work = repo.parent / ".work"
        lines = ["# Backlog", "", "| # | Batch | What | Status | Waits on | Spec |", "|---|---|---|---|---|---|"]
        lines += [f"| {n} | `{i}` a row | x | ready | {w} | x |" for n, (i, w) in enumerate((rows or {}).items(), 1)]
        (repo / "docs").mkdir()
        (repo / "docs" / "BACKLOG.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        for folder, verdict, seconds in results:
            (work / "ci" / folder).mkdir(parents=True)
            (work / "ci" / folder / "result.json").write_text(json.dumps({"verdict": verdict, "seconds": seconds}),
                                                               encoding="utf-8")
        work.mkdir(exist_ok=True)
        return self.tool(*args, "--repo", str(repo), "--work", str(work))

    def test_six_merges_give_the_medians_and_a_chain_is_their_sum(self):
        """6 merges and 2 gate results; a pull, a part's run (`<sha8>.only`) and a red gate are left out."""
        lanes = [(m - h * H, m) for (_, m), h in zip(EVERY_20, (1, 1, 1, 2, 0.5, 1))]
        results = [("aaaaaaa1", "GREEN", 600), ("aaaaaaa2", "GREEN", 1200), ("aaaaaaa3", "NEW-RED", 9000),
                   ("aaaaaaa4.only", "GREEN", 9000)]
        out = self.eta(lanes, "a", "2", "--sessions", "2", rows={"a": "`b` merged", "b": "nothing"},
                       results=results, pull_at=7 * 20 * MIN)  # row `b` given by its number, 2
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        lines = out.stdout.splitlines()
        self.assertTrue(lines[0].startswith("sample: 6 merges in 1.7 h, "), out.stdout)
        for want in ("lane: median 1.0 h over 6 lanes (first commit to merge)",
                     "gate: median 15 min over 2 GREEN gates (in no bound: a lane's time holds its gates)",
                     "limits: no pacer.py",
                     "first lane: 1.0 h (the lane's median: no merge comes before it; the bounds count the rows after it)",
                     "chain: 1.0 h = b (first lane) -> a 1.0 h",
                     "width: 0.5 h = 1 rows x 1.0 h / 2 sessions",
                     "rate: 0.3 h = 1 rows / 3.0 merges an hour (5 steps in 1.67 h)"):
            self.assertIn(want, lines, out.stdout)
        self.assertEqual(lines[-1], "ETA 2.0 h for 2 rows = 1.0 h first lane + 1.0 h: the chain decides")
        self.assertNotIn(" day", out.stdout)

    def test_the_rate_decides_13_rows(self):
        """13 rows, no waits, 11 sessions, 3 merges an hour, lanes of 1 h: not "2-3 days", 1 h + 12 rows at 3 an hour."""
        ids = [f"r{n}" for n in range(1, 14)]
        out = self.eta(EVERY_20, *ids, "--sessions", "11", rows={i: "nothing" for i in ids})
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        lines = out.stdout.splitlines()
        for want in ("chain: 0.0 h = r1 (first lane)", "width: 1.1 h = 12 rows x 1.0 h / 11 sessions",
                     "rate: 4.0 h = 12 rows / 3.0 merges an hour (5 steps in 1.67 h)"):
            self.assertIn(want, lines, out.stdout)
        self.assertEqual(lines[-1], "ETA 5.0 h for 13 rows = 1.0 h first lane + 4.0 h: the rate decides")

    def test_a_night_gap_is_left_out_and_named_a_stall_kept(self):
        for at, want in (
                ([20, 40, 60, 660, 680, 700],
                 "rate: 0.3 h = 1 rows / 3.0 merges an hour (4 steps in 1.33 h; 1 gap of 10.0 h left out)"),
                ([20, 40, 60, 240, 260, 280], "rate: 0.9 h = 1 rows / 1.2 merges an hour (5 steps in 4.33 h)")):
            with self.subTest(want=want):
                out = self.eta([(m * MIN - H, m * MIN) for m in at], "a", "b", "--sessions", "1",
                               rows={"a": "nothing", "b": "nothing"})
                self.assertIn(want, out.stdout.splitlines(), out.stdout + out.stderr)

    def test_an_unknown_row_and_no_sessions_are_named(self):
        out = self.eta(EVERY_20, "a", "zz", rows={"a": "nothing"})
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("not in docs/BACKLOG.md (no waits read): zz", out.stdout.splitlines())
        self.assertIn("width: not counted (no busy child of $OPENCODE_SESSION_ID): give --sessions <n>",
                      out.stdout.splitlines())

    def test_too_few_merges_give_no_estimate(self):
        for lanes, args, want in ((EVERY_20[:4], (), "no estimate: 4 merges measured, 5 needed"),
                                  (EVERY_20, ("--last", "3"), "no estimate: 3 merges measured, 5 needed")):
            with self.subTest(want=want):
                out = self.eta(lanes, "a", "--sessions", "1", *args, rows={"a": "nothing"})
                self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
                self.assertEqual(out.stdout.strip().splitlines()[-1], want)

    def test_bad_arguments_are_refused(self):
        for args in ((), ("a", "--sessions"), ("a", "--sessions", "0"), ("a", "--last", "x"), ("a", "--days", "3")):
            with self.subTest(args=args):
                out = self.tool(*args)
                self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
                self.assertIn("usage:", out.stderr)

    def test_the_width_counts_the_parents_busy_children(self):
        """`--sessions` by default: the children of `$OPENCODE_SESSION_ID` busy now (`coord-beat.py`'s query)."""
        db = self.tmp / "oc.db"
        con = sqlite3.connect(db)
        con.execute("create table session_v2 (id, parent_id, time_busy, time_idle)")
        con.executemany("insert into session_v2 values (?,?,?,?)", [
            ("k1", "boss", 5, None), ("k2", "boss", 9, 3), ("k3", "boss", 3, 9), ("k4", "other", 5, None)])
        con.commit()
        con.close()
        mod = module()
        self.assertEqual(mod.busy_children(db, "boss"), 2)
        self.assertIsNone(mod.busy_children(self.tmp / "none.db", "boss"))
        self.assertIsNone(mod.busy_children(db, None))


if __name__ == "__main__":
    unittest.main()
