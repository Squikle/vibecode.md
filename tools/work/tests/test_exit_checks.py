"""`exit_checks.py` and `exit_runs.py`: a lane's exit checks on git repositories made in the test.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_exit_checks.py`."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import kit_tree

WORK = kit_tree.WORK
sys.path.insert(0, str(WORK))
import exit_checks  # noqa: E402
import exit_runs  # noqa: E402
import lk_test  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
T = "DNEW-"  # split: no line here holds a whole decision token


class Repo:
    def __init__(self, path: Path):
        self.path = path
        path.mkdir(parents=True, exist_ok=True)
        self.run("init", "-q", "-b", "main")

    def run(self, *args, check=True):
        return subprocess.run(["git", "-C", str(self.path), "-c", "user.email=t@t", "-c", "user.name=t", "-c",
                               "core.autocrlf=false", *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=ENV, check=check)

    def git(self, *args):
        """`ready_check.git`'s shape: a CompletedProcess, never raising."""
        return self.run(*args, check=False)

    def write(self, rel, text):
        path = self.path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def commit(self, message="c"):
        self.run("add", "-A")
        self.run("commit", "-q", "--allow-empty", "-m", message)
        return self.run("rev-parse", "HEAD").stdout.strip()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.repo = Repo(self.dir / "r")


SWEPT = "Sweep: `\\.split\\(\\)`\n"
HITS = "x = out.split()\ny = 2\nz = err.split()\n"  # hits a.py:1 and a.py:3


class Siblings(Base):
    def test_lists_every_hit_of_the_briefs_sweep_as_fixed_or_skipped_with_a_why(self):
        self.repo.write("tools/a.py", HITS)
        head = self.repo.commit("head")
        for brief, listed, said in (
                ("no sweep here\n", None, "PASS no `Sweep:` line"),
                (SWEPT, "- `tools/a.py:1` fixed\n- `tools/a.py:3` skipped: a log line, never a path\n", "PASS 2 hit(s)"),
                (SWEPT, "- `a.py` skipped: only error text, no paths\n", "PASS 2 hit(s)"),  # the base name: every hit
                (SWEPT, "- `tools/a.py:1-3` fixed\n", "PASS 2 hit(s)"),  # a range
                (SWEPT, "- `tools/a.py:1` fixed\n", "FAIL ## Siblings misses: tools/a.py:3"),
                (SWEPT, "- `tools/a.py:1` fixed\n- `tools/a.py:3` skipped\n",
                 "FAIL ## Siblings misses: tools/a.py:3 (no fixed, or skipped + why)"),
                (SWEPT, "- `tools/a.py:13` fixed\n- `tools/ba.py:3` fixed\n",
                 "FAIL ## Siblings misses: tools/a.py:1, tools/a.py:3"),
                (SWEPT, None, "FAIL no `## Siblings` section for 2 hit(s)"),
                ("Sweep: `(`\n", "", "FAIL the brief's Sweep: git grep refused `(`")):
            with self.subTest(brief=brief, listed=listed):
                report = "## lane\n\n" + (f"### Siblings\n{listed}\n### Next\n- `tools/a.py:3` fixed\n"
                                          if listed is not None else "")
                self.assertTrue(exit_checks.siblings(self.repo.git, head, brief, report).startswith(said),
                                exit_checks.siblings(self.repo.git, head, brief, report))


GUARDED = ("def f(p):\n    try:\n        run(p, check=True)\n    except OSError as e:\n"
           "        raise SystemExit(e)\n    assert p\n")


class RemovedChecks(Base):
    def test_quotes_each_guard_line_the_diff_drops_with_a_why(self):
        self.repo.write("tools/g.py", GUARDED)
        self.repo.write("docs/x.md", "raise the bar\n")
        self.repo.write("tests/test_g.py", "def test_g():\n    assert f(1)\n")
        base = self.repo.commit("base")
        gone = GUARDED.replace("    assert p\n", "")
        for head_text, quoted, said in (
                (GUARDED, "", "PASS 0 removed"),
                (gone, "", "FAIL ## Removed checks misses: tools/g.py: `assert p`"),
                (gone, "- `assert p`: the caller checks p, see the brief\n", "PASS 1 removed"),
                (gone, "- `assert p`\n", "FAIL ## Removed checks misses"),  # no why
                (GUARDED.replace("check=True", "check=False"), "",
                 "FAIL ## Removed checks misses: tools/g.py: `run(p, check=True)`"),
                (GUARDED.replace("run(p, check=True)", "run(str(p), check=True)"), "", "PASS 0 removed"),  # an edit
                ("def f(p):\n    assert p\n    try:\n        run(p, check=True)\n    except OSError as e:\n"
                 "        raise SystemExit(e)\n", "", "PASS 0 removed"),  # a move
                ("def f(p):\n    run(p)\n", "", "FAIL ## Removed checks misses: tools/g.py: `run(p, check=True)`, "
                 "tools/g.py: `except OSError as e:`, tools/g.py: `raise SystemExit(e)` +1")):
            with self.subTest(head_text=head_text, quoted=quoted):
                self.repo.run("checkout", "-q", "-B", "lane", base)
                self.repo.write("tools/g.py", head_text)
                self.repo.write("docs/x.md", "")  # not .py: no guard
                self.repo.write("tests/test_g.py", "def test_g():\n    assert f(2)\n")  # a test's assert: no guard
                head = self.repo.commit("head")
                report = f"## lane\n\n## Removed checks\n{quoted}\n## Next\n- `assert p`: quoted under another heading\n"
                got = exit_checks.removed_checks(self.repo.git, base, head, report)
                self.assertTrue(got.startswith(said), got)


class Cited(Base):
    def test_cited_file_lines_exist_at_the_head(self):
        self.repo.write("tools/c.py", "a\nb\nc\n")
        self.repo.write("web/x.ts", "1\n2")
        head = self.repo.commit("head")
        work = self.dir / "work"
        for rel, text in (("work/review.md", "one\ntwo\n"), ("inbox/product.md", "a\nb\nc\n"),
                          ("inbox/c.py", "a\nb\nc\nd\n")):
            (self.dir / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / rel).write_text(text, encoding="utf-8")
        for report, said in (
                ("See `tools/c.py:3` and `c.py:1-2`, `web/x.ts:2`.", "PASS 3 file:line"),
                ("Line `tools/c.py:4` is past it.", "WARN cites missing at the head: tools/c.py:4 (past its end, 3 lines)"),
                ("`tools/gone.py:1` and `/x/.work/l/review.md:9`",
                 "WARN cites missing at the head: tools/gone.py:1 (no such file)"),  # an absolute path is no cite
                ("Its `review.md:2`, `.work/l/review.md:99`.", "PASS 1 file:line"),  # the batch's file; .work/ aside
                ("Its `review.md:5`.", "WARN cites missing at the head: review.md:5 (past its end)"),
                ("Inbox `inbox/product.md:3`, `product.md:1`.", "PASS 2 file:line"),  # another .work folder's file
                ("Its `c.py:3`, the inbox's `c.py:4`.", "PASS 2 file:line"),  # a tracked base name too short
                ("Inbox `product.md:4`.", "WARN cites missing at the head: product.md:4 (past its end)")):
            with self.subTest(report=report):
                got = exit_checks.cited(self.repo.git, head, report, work)
                self.assertTrue(got.startswith(said), got)


RUN = ("....F\n1 failed, 4 passed in 0.31s\n...\n5 passed, 1 skipped, 2 warnings in 0.30s\nRan 12 tests in 1.0s\n"
       "unittest tests 7 tests: OK\n")


class Results(Base):
    def test_results_quoted_in_the_report_appear_in_a_run(self):
        for report, said in (
                ("Red first: `1 failed, 4 passed in 0.2s`; then `5 passed`, unittest `Ran 12 tests`.", "PASS 3 quoted"),
                ("`5 passed, 1 skipped, 3 warnings`", "PASS 1 quoted"),  # timings and warnings are no fact of the run
                ("`lk test`: `7 tests: OK`, `Ran 7 tests`.", "PASS 2 quoted"),  # `lk test`'s row is unittest's count
                ("`6 passed`", "WARN quoted test results no run shows: 6 passed"),
                ("`8 tests: OK`", "WARN quoted test results no run shows: 8 ran"),
                ("`1 error, 4 passed`", "WARN quoted test results no run shows: 1 errors, 4 passed"),
                ("no counts", "PASS 0 quoted")):
            with self.subTest(report=report):
                self.assertTrue(exit_checks.results(report, RUN).startswith(said), exit_checks.results(report, RUN))

    def test_results_reads_the_summaries_lk_test_logged(self):
        """`lk test` in a lane's worktree appends its summary rows to `<main tree>/.work/<branch>/runs.log`;
        `results` reads them there, with the gate's logs of the head."""
        self.repo.commit("one")
        wt = self.dir / "wt"
        self.repo.run("worktree", "add", "-q", "-b", "lane-x", str(wt))
        lk_test.logged(wt, ["ran: tests/test_a.py", "unittest tests/test_a.py 5 tests: FAILED (failures=1)",
                            "  FAIL test_b (test_a.T.test_b)", "pytest docs 95 passed"])
        lk_test.logged(wt, ["unittest tests/test_a.py 5 tests: OK"])
        main = self.repo.path
        head = self.repo.run("rev-parse", "HEAD").stdout.strip()
        (main / ".work" / "ci" / head[:8]).mkdir(parents=True)
        (main / ".work" / "ci" / head[:8] / "unit.log").write_text("3 failed, 40 passed in 2s\n", encoding="utf-8")
        runs = exit_checks.logs(main / ".work" / "lane-x", main, head)
        self.assertTrue(exit_checks.results("Red `5 tests: FAILED`, green `5 tests: OK`, docs `95 passed`, gate "
                                            "`3 failed, 40 passed`.", runs).startswith("PASS 4 quoted"), runs)
        self.assertTrue(exit_checks.results("`3 passed`", runs).startswith(
            "WARN quoted test results no run shows: 3 passed"))
        for work, extra, quote, said in (  # a sibling `<id>-stamp` folder, a lane's own `r<n>-*.log`, no folder
                ("lane-x", {".work/lane-x-stamp/gate-deadbeef.log": "pytest tests/test_b.py 2 passed\n",
                            ".work/ci/deadbeef/api.log": "pytest tests/test_c.py 7 passed\n"},
                 "Stamp `2 passed`, ci `7 passed`.", "PASS 2 quoted"),
                ("lane-x", {".work/lane-x/r3-vitest.log": "      Tests  5087 passed (5087)\n"},
                 "Vitest `Tests 5087 passed (5087)`.", "PASS 1 quoted"),
                ("lane-z", {}, "`2 passed`", "WARN quoted test results no run shows: 2 passed")):
            with self.subTest(extra=extra):
                for rel, text in extra.items():
                    (main / rel).parent.mkdir(parents=True, exist_ok=True)
                    (main / rel).write_text(text, encoding="utf-8")
                got = exit_checks.results(quote, exit_checks.logs(main / ".work" / work, main, head))
                self.assertTrue(got.startswith(said), got)


class Tokens(Base):
    def test_fail_an_unsplit_decision_token_with_no_row_before_review(self):
        """`integrate.py`'s scan (`merge_text.unrowed`) on the lines the branch adds and on its report."""
        self.repo.write("docs/DECISIONS.md", "| 1 | old |\n")
        self.repo.write("tools/t.py", "Y = 0\n")
        base = self.repo.commit("base")
        for name, added, rows, report, said in (
                ("test-line", f'X = "{T}prev\\n"\n', "", "",
                 f"FAIL decision tokens with no DECISIONS row: {T}prev (tools/t.py)"),
                ("report", "X = 1\n", "", f"The test held `{T}prev`.",
                 f"FAIL decision tokens with no DECISIONS row: {T}prev (its report)"),
                ("both", f'X = "{T}a"\n', "", f"`{T}b`",
                 f"FAIL decision tokens with no DECISIONS row: {T}a (tools/t.py), {T}b (its report)"),
                ("split", f'T = "{T}"\nX = T + "prev"\n', "", "Split as `T = \"DNEW-\"`.", "PASS 0 token(s)"),
                ("own-row", f"# rule {T}lane-x\n", f"| {T}lane-x | a rule |\n", f"Decision {T}lane-x.",
                 "PASS 1 token(s)")):
            with self.subTest(name):  # a name, not the values: a value prints a whole token a report might quote
                self.repo.run("checkout", "-q", "-B", "lane", base)
                self.repo.write("docs/DECISIONS.md", "| 1 | old |\n" + rows)
                self.repo.write("tools/t.py", "Y = 0\n" + added)
                head = self.repo.commit("head")
                got = exit_checks.tokens(self.repo.git, base, head, report)
                self.assertTrue(got.startswith(said), got)


SRC = "def double(x):\n    return x + x\n"
HALF = "def double(x):\n    return x\n"
TEST = ("import unittest\n\nfrom m import double\n\n\nclass T(unittest.TestCase):\n    def test_double(self):\n"
        "        self.assertEqual(double(2), 4)\n")
CASES = ("import unittest\n\nfrom m import double\n\n\nclass T(unittest.TestCase):\n    def test_double(self):\n"
         "        for x, y in [(2, 4)]:\n            with self.subTest(x=x):\n                self.assertEqual(double(x), y)\n")
NEW = ("import unittest\n\nfrom n import ONE\n\n\nclass N(unittest.TestCase):\n    def test_one(self):\n"
       "        self.assertEqual(ONE, 1)\n")
SCOPE = '{"ready_tests": [["tests"]]}\n'


class RedGreen(Base):
    def case(self, base_files, head_files, scope=SCOPE, tree=True):
        self.repo = Repo(self.dir / f"r{len(list(self.dir.iterdir()))}")  # a new repository per case
        self.repo.write("tools/ci/ci.json", scope)
        for rel, text in base_files.items():
            self.repo.write(rel, text)
        base = self.repo.commit("base")
        for rel, text in head_files.items():
            self.repo.write(rel, text)
        head = self.repo.commit("head")
        got, runs = exit_checks.red_green(self.repo.git, base, head, self.repo.path if tree else None)
        self.assertEqual(list((self.repo.path / ".bt").glob("exit-base-*")), [], "the base copy is removed")
        return got, runs

    def test_runs_the_new_tests_on_the_base_then_the_head(self):
        sub = '{"ready_tests": [["--in", "api", "tests"]]}\n'
        for name, base_files, head_files, scope, said in (
                ("red-green", {"src/m.py": HALF}, {"src/m.py": SRC, "tests/test_m.py": TEST}, SCOPE,
                 "PASS 1 test(s) red on the base, green on the head"),
                ("import-error", {"src/m.py": HALF}, {"src/m.py": SRC, "tests/test_m.py": TEST, "src/n.py": "ONE = 1\n",
                                                      "tests/test_n.py": NEW}, SCOPE, "PASS 2 test(s)"),
                ("green-base", {"src/m.py": SRC}, {"tests/test_m.py": TEST}, SCOPE,
                 "WARN not red then green: tests/test_m.py::T.test_double green on the base"),
                ("red-head", {"src/m.py": SRC}, {"src/m.py": HALF, "tests/test_m.py": TEST}, SCOPE,
                 "WARN not red then green: tests/test_m.py::T.test_double not green on the head (red: FAILED"),
                ("a-case", {"src/m.py": "def double(x):\n    return 4 if x == 2 else x\n", "tests/test_m.py": CASES},
                 {"src/m.py": SRC, "tests/test_m.py": CASES.replace("(2, 4)]", "(2, 4), (3, 6)]")}, SCOPE,
                 "PASS 1 test(s)"),
                ("in-folder", {"api/src/m.py": HALF}, {"api/src/m.py": SRC, "api/tests/test_m.py": TEST}, sub,
                 "PASS 1 test(s) red on the base, green on the head"),
                ("no-test", {"src/m.py": HALF, "tests/test_m.py": TEST}, {"src/m.py": SRC}, SCOPE,
                 "PASS no test added or changed under ready_tests"),
                ("out-of-scope", {"src/m.py": SRC}, {"other/test_m.py": TEST}, SCOPE,
                 "PASS no test added or changed under ready_tests"),
                ("no-scope", {"src/m.py": HALF}, {"src/m.py": SRC, "tests/test_m.py": TEST}, "{}\n",
                 "TODO no `ready_tests`")):
            with self.subTest(name):
                got, runs = self.case(base_files, head_files, scope)
                self.assertTrue(got.startswith(said), got)
                self.assertEqual("Ran " in runs, "test(s)" in said or "on the " in said, runs[-300:])

    def test_no_worktree_is_a_todo(self):
        got, _ = self.case({"src/m.py": HALF}, {"src/m.py": SRC, "tests/test_m.py": TEST}, tree=False)
        self.assertTrue(got.startswith("TODO no worktree at the head"), got)

    def test_a_cases_id_and_outcome_as_each_runner_says_it(self):
        test = TEST + "\n\ndef test_free():\n    assert True\n"
        self.assertEqual(exit_runs.touched(test, {8, 12}, pytest=False), ["T.test_double"])
        self.assertEqual(exit_runs.touched(test, {8, 12}, pytest=True), ["T::test_double", "test_free"])
        done = subprocess.CompletedProcess([], 0)
        for code, text, pytest, said in (
                (0, "Ran 1 test in 0.0s\n\nOK\n", False, "green"),
                (1, "Ran 1 test in 0.0s\n\nFAILED (failures=1)\n", False, "red: FAILED (failures=1)"),
                (5, "Ran 0 tests in 0.0s\n\nNO TESTS RAN\n", False, "not run"),
                (0, "Ran 0 tests in 0.0s\n\nOK\n", False, "not run"),
                (0, ".\n1 passed in 0.01s\n", True, "green"),
                (1, "F\n1 failed in 0.01s\n", True, "red: 1 failed"),
                (2, "1 error in 0.1s\n", True, "red: 1 error"),
                (4, "ERROR: not found: x.py::T::t\nno tests ran in 0.01s\n", True, "not run"),
                (0, "", True, "red: exit 0")):
            with self.subTest(text=text):
                done.returncode = code
                self.assertEqual(exit_runs.outcome(done, text, pytest), said)
        self.assertEqual(exit_runs.outcome(None, "", False), "red: timed out")


class Run(Base):
    def test_every_check_gives_its_row_in_order_with_its_fix(self):
        self.repo.write("tools/ci/ci.json", SCOPE)
        self.repo.write("docs/DECISIONS.md", "| 1 | old |\n")
        base = self.repo.commit("base")
        self.repo.write("tools/a.py", HITS)
        head = self.repo.commit("head")
        main = self.dir / "main"
        (main / ".work" / "lane").mkdir(parents=True)
        (main / ".work" / "lane" / "brief.md").write_text(SWEPT, encoding="utf-8")
        rows = exit_checks.run(self.repo.git, "lane", head, base, self.repo.path, main,
                               "## Siblings\n- `a.py` skipped: no path in either line\n")
        self.assertEqual([(c, v.split()[0]) for c, v, _ in rows],
                         [("siblings", "PASS"), ("removed-checks", "PASS"), ("tokens", "PASS"), ("cited", "PASS"),
                          ("results", "PASS"), ("red-green", "PASS")])
        self.assertTrue(all(fix for _, _, fix in rows))
        rows = exit_checks.run(self.repo.git, "lane", head, base, self.repo.path, main, "no siblings")
        self.assertEqual(rows[0][1][:4], "FAIL")


if __name__ == "__main__":
    unittest.main()
