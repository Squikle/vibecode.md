"""guards_owed.py: each lesson whose guard is still owed, `built`, `missing` or `unclear` by the names its guard text
brings in, read on `main` only, and coord-watch.py's `WATCH[guards-owed]`; python_stub.py: a `python` first on
PATH that is a store stub. The names are made up, so real lessons never match them.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import kit_tree

WORK = kit_tree.WORK


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, WORK / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guards_owed, python_stub, watch = (load("guards_owed", "guards_owed.py"), load("python_stub", "python_stub.py"),
                                   load("coord_watch", "coord-watch.py"))
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
NOW = float(int(time.time()))
FLOW = 'VERBS = ("note", "status", "zz-prune",\n         "zz-ready")\n'
LESSONS = """# Coordinator, now

## 801. A stale pin (2026-12-01)
- Guard: owed, `flow.py zz-pins` flags a stale pin.

## 802. Trees pile up (2026-12-01)
- Guard: to-do, `python3 tools/work/flow.py zz-prune` lists them.

## 803. Main's tree dirtied by a lane
- Rule: lanes write with absolute paths.
- Guard: owed, a watchdog line `WATCH[zz-dirt]` when main has a change no merge made.

## 804. The stub
- Guard: owed, lane `zz-stub-watch` each run.

## 805. A brief misses a step
- Guard: owed, one line in `tools/work/zz-brief.md`.

## 806. No check
- Guard: candidate, `tools/ci/zz_new_check.py` refuses it.

## 807. A reviewer slip
- Guard: to-do, a reviewer-brief line.

## 808. Two names
- Guard: owed, lane `zz-built-lane` and `flow.py zz-ready` say so.

## 809. Same as lesson 801 again
- Guard: `test_x.py`.

## 810. The pins once more, repeats 801
- Guard: none
"""
WANT = {  # lesson: (status, the names that decided it)
    "801": ("missing", ["flow.py zz-pins missing"]),
    "802": ("built", ["flow.py zz-prune found"]),
    "803": ("missing", ["WATCH[zz-dirt] missing"]),
    "804": ("built", ["zz-stub-watch found"]),
    "805": ("built", ["tools/work/zz-brief.md found", "lesson 805's guard found"]),  # main's code cites it
    "806": ("missing", ["tools/ci/zz_new_check.py missing"]),
    "807": ("unclear", []),
    "808": ("built", ["zz-built-lane found", "flow.py zz-ready found"]),
}


class Guards(unittest.TestCase):
    """A repo whose `main` has `flow.py`'s verbs, a brief, code naming `zz-stub-watch` and a merge of `zz-built-lane`;
    checked out on another branch that has more (never read), and its untracked `.work` lessons."""

    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, True)
        self.git("init", "-q", "-b", "main")
        self.put("tools/work/flow.py", FLOW)
        self.put("tools/work/zz-brief.md", "# brief\n")
        self.put("tools/work/zz_stub.py", '"""zz-stub-watch: the watch."""\n# lesson 805\'s guard\n'
                 "# lesson L806's guard\n")
        self.put("docs/BACKLOG.md", "| 9 | `zz-dirt` WATCH[zz-dirt] | lesson 807's guard |\n")  # a row is no guard
        self.commit("Add the tools.")
        self.commit("Merge zz-built-lane: the branch's work.")
        self.git("checkout", "-q", "-b", "explorer")
        self.put("tools/work/flow.py", FLOW.replace('"zz-ready"', '"zz-ready", "zz-pins"'))
        self.put("tools/zz_off.py", "# lesson 807's guard\n")
        self.commit("Add zz-pins off main.")
        self.work = self.repo / ".work"
        self.put(".work/coordinator-now.md", LESSONS)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True,
                       env={**os.environ, **GIT_ENV})

    def put(self, rel, text):
        (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / rel).write_text(text, encoding="utf-8", newline="\n")

    def commit(self, subject):
        self.git("add", "-A", "--", ":!.work")
        self.git("commit", "-q", "--allow-empty", "-m", subject)

    def sweep(self):
        return guards_owed.sweep(self.work / "coordinator-now.md", self.repo)

    def test_each_owed_guard_is_built_missing_or_unclear_on_main(self):
        self.assertEqual({g.lesson: (g.status, g.names) for g in self.sweep()}, WANT)

    def test_cited_counts_the_later_lessons_that_name_it(self):
        self.assertEqual({g.lesson: g.cited for g in self.sweep()}, {**dict.fromkeys(WANT, 0), "801": 2})

    def test_the_command_lists_missing_first_by_recurrence(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(guards_owed.main(["--lessons", str(self.work / "coordinator-now.md")]), 0)
        rows = out.getvalue().splitlines()
        self.assertTrue(rows[0].startswith("guards 8: 4 built, 3 missing, 1 unclear"), rows)
        self.assertEqual([r.split()[:2] for r in rows[1:]], [
            ["missing", "801"], ["missing", "803"], ["missing", "806"], ["built", "802"], ["built", "804"],
            ["built", "805"], ["built", "808"], ["unclear", "807"]])
        self.assertIn("cited 2", rows[1])
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(guards_owed.main(["--lessons"]), 2)
            self.assertEqual(guards_owed.main(["--days", "1"]), 2)

    def test_a_guard_built_by_a_commit_and_its_line(self):
        """A coordinator's own commit added the guard (a line in a brief): `commit <sha>` is built when the sha is in
        main's history and each `'phrase'` of the guard is in one of its paths at main."""
        self.git("checkout", "-q", "main")
        self.put("tools/work/zz-brief.md", "# brief\nOne zz rule: never twice.\n")
        self.commit("Add the zz rule to the brief.")
        self.git("checkout", "-q", "explorer")
        sha = {rev: subprocess.run(["git", "-C", str(self.repo), "rev-parse", rev], capture_output=True, text=True,
                                   check=True).stdout.strip() for rev in ("main", "explorer")}
        for rev, phrase, want in (("main", "One zz rule: never twice", "built"),
                                  ("main", "One zz rule: always", "missing"),  # not in the file at main
                                  ("explorer", "One zz rule: never twice", "missing"),  # a commit off main
                                  ("0123456789abc", "One zz rule: never twice", "missing")):  # no such commit
            with self.subTest(rev=rev, phrase=phrase):
                short = sha.get(rev, rev)[:9]
                self.put(".work/coordinator-now.md", f"## 811. A brief line\n- Guard: owed, built: commit `{short}`, "
                                                     f"line in `tools/work/zz-brief.md` '{phrase}'.\n")
                got = self.sweep()
                self.assertEqual([(g.lesson, g.status) for g in got], [("811", want)], [g.names for g in got])
                self.assertTrue(got[0].names[0].startswith(f"commit {short} "), got[0].names)
                self.assertTrue(got[0].names[-1].startswith(f"'{phrase}' "), got[0].names)

    def test_a_line_and_its_phrase_near_it(self):
        """`<file:line>` is judged by the file's length at main, never built alone; the backticked word after it stands
        within NEAR lines of that line (a range: of its two ends; a bare `:n` after a path: that path again), and builds
        nothing either: an owed guard's phrase may be the code its check goes beside (absent: `missing`)."""
        self.git("checkout", "-q", "main")
        self.put("tools/work/zz_long.py", "".join(f"x{n} = {n}\n" for n in range(1, 61)) + "def zz_check():\n")
        self.commit("Add the long tool.")
        self.git("checkout", "-q", "explorer")
        near = guards_owed.NEAR
        for said, want in ((f"`tools/work/zz_long.py:61` `def zz_check`", "unclear"),
                           (f"`zz_long.py:{61 - near}` (`def zz_check`)", "unclear"),  # the edge, a bare name
                           (f"`zz_long.py:{60 - near}` `def zz_check`", "missing"),  # one line past it
                           (f"`zz_long.py:1-{61 - near}` `def zz_check`", "unclear"),  # a range: its end
                           ("`tools/work/zz_long.py` `def zz_check`", "unclear"),  # no line: the whole file
                           ("`tools/work/zz_long.py` `def zz_gone`", "missing"),  # ... and a phrase not in it
                           ("`zz_long.py:1` `:62`", "missing"),  # past the end
                           ("`zz_long.py:1-61`", "unclear"),  # a line alone builds nothing
                           ("`tools/work/zz_long.py:3` and later `def zz_check`", "unclear")):  # not right after
            with self.subTest(said=said):
                self.put(".work/coordinator-now.md", f"## 812. A check\n- Guard: owed, {said}.\n")
                got = self.sweep()
                self.assertEqual([(g.lesson, g.status) for g in got], [("812", want)], [g.names for g in got])

    def test_the_watchdog_says_n_unbuilt_till_acked(self):
        """Its count leads the text (`coord-watch.COUNTED`): an ack holds till N grows; an old-shape `guards-owed-<N>`
        ack reads as that count; a drop stays quiet; a fresh ack keeps the 4 it saw."""
        for acked, want in ((None, ["guards-owed"]), ("guards-owed-4", []), ("guards-owed-3", ["guards-owed"]),
                            ("guards-owed-5", []), ("guards-owed", [])):
            with self.subTest(acked=acked):
                (self.work / "watch").mkdir(exist_ok=True)
                until = time.strftime("%Y-%m-%dT%H:%M", time.localtime(NOW + 86400))
                (self.work / "watch" / "ack.json").write_text(json.dumps({acked: until} if acked else {}),
                                                              encoding="utf-8")
                got = [p for p in watch.problems(self.work, None, NOW) if "guards-owed" in p]
                self.assertEqual([p[6:p.index("]")] for p in got], want)
                self.assertTrue(all("4 unbuilt (3 missing, 1 unclear)" in p and "guards_owed.py" in p for p in got))
        self.put("docs/LESSONS.md", "# Lessons\n\n## L2. [merge] Gate twice.\n- Guard: owed, `WATCH[zz-none]`\n"
                 "\n## L805. [plan] A brief line.\n- Guard: owed, a line in `tools/work/zz-brief.md`\n"
                 "\n## L806. [spawn] Another brief line.\n- Guard: owed, a line in `tools/work/zz-brief.md`\n")
        got = guards_owed.watch(self.work)
        self.assertTrue(got and "6 unbuilt (4 missing, 2 unclear)" in got[0] and "`docs/LESSONS.md`" in got[0], got)
        # main's `lesson 805's guard` is not L805's; its `lesson L806's guard` is L806's (a register lesson is `L<n>`)
        self.assertEqual([(g.lesson, g.status) for g in guards_owed.sweep(self.repo / "docs/LESSONS.md", self.repo)],
                         [("L2", "missing"), ("L805", "unclear"), ("L806", "built")])
        (self.work / "coordinator-now.md").unlink()
        (self.repo / "docs/LESSONS.md").unlink()
        self.assertEqual(guards_owed.watch(self.work), [])

    def test_an_unreadable_main_says_nothing(self):
        self.git("branch", "-m", "main", "old")
        self.assertEqual(guards_owed.watch(self.work), [])
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(guards_owed.main(["--lessons", str(self.work / "coordinator-now.md")]), 1)
        self.assertIn("main", err.getvalue())


def fake_python(folder: Path, says: str, code: int) -> str:
    """A `python` on PATH that prints `says` and exits `code`."""
    folder.mkdir(parents=True)
    if os.name == "nt":
        (folder / "python.cmd").write_text(f"@echo {says}\r\n@exit /b {code}\r\n", encoding="utf-8")
    else:
        (folder / "python").write_text(f"#!/bin/sh\necho '{says}'\nexit {code}\n", encoding="utf-8")
        (folder / "python").chmod(0o755)
    return str(folder)


class Stub(unittest.TestCase):
    def test_a_stub_first_on_path_raises_python_stub(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        for where, says, code, want in (
                ("WindowsApps", "Python 3.14.6", 0, "under WindowsApps"),  # never run
                ("bin1", "Python was not found; run without arguments to install from the store", 9009, "was not"),
                ("bin2", "Python 3.14.6", 0, None),
                (None, "", 0, None)):  # no `python` on PATH: nothing to say
            with self.subTest(where=where):
                path = fake_python(tmp / where, says, code) if where else str(tmp / "empty")
                got = python_stub.lines(path)
                self.assertEqual([p[6:p.index("]")] for p in got], ["python-stub"] if want else [])
                self.assertTrue(all(want in p for p in got), got)


if __name__ == "__main__":
    unittest.main()
