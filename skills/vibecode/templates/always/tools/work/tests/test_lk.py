"""`tools/work/lk.py`: look, tail and samediff on tiny files and git repositories made in the test."""
import contextlib
import importlib.util
import io
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("lk", Path(__file__).resolve().parents[1] / "lk.py")
lk = importlib.util.module_from_spec(SPEC)
sys.modules["lk"] = lk
SPEC.loader.exec_module(lk)

A_TS = "".join(f"line {k}\n" for k in range(1, 11))
B_PY = '''"""doc"""
LIMIT = 3


def load(path):
    value = path.read()
    return value


class Store:
    def save(self, value):
        x = 1
        return value
'''
MANY = {f"web/m{k:02}.ts": "hit a\nhit b\n" for k in range(35)}  # 70 hits in 35 files
LEFT = " more hits in {} file(s) (--all, or narrow with --in; --count: hits per file)"


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = lk.main([str(a) for a in argv])
    return code, out.getvalue().splitlines(), err.getvalue()


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", "-c",
                           "core.autocrlf=false", *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, files, message="c"):
    for rel, body in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body.encode("utf-8"))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.repo = self.dir / "r"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        commit(self.repo, {"web/a.ts": A_TS, "api/b.py": B_PY, "docs/x.md": "# x\n\none\n"})

    def tearDown(self):
        self.tmp.cleanup()

    def branch(self, name, files):
        git(self.repo, "checkout", "-q", "-b", name)
        sha = commit(self.repo, files)
        git(self.repo, "checkout", "-q", "main")
        return sha


class Tail(Base):
    def test_numbers_the_last_lines_cuts_a_long_one_and_reads_a_bad_byte(self):
        path = self.dir / "x.log"
        lines = [f"line {k}" for k in range(1, 50)] + ["y" * 500]
        path.write_bytes(("\n".join(lines) + "\n").encode("utf-8") + b"\xff bad\n\n")
        code, out, _ = run("tail", path, "-n", "4")
        self.assertEqual(code, 0)
        self.assertEqual(out, [f"{path}: lines 49-52 of 52", "49: line 49", "50: " + "y" * (lk.WIDTH - 1) + "…",
                               "51: � bad", "52: "])

    def test_by_default_shows_the_cap_and_says_where_it_starts(self):
        path = self.dir / "x.log"
        path.write_text("".join(f"l{k}\n" for k in range(1, 61)), encoding="utf-8")
        code, out, _ = run("tail", path)
        self.assertEqual((code, len(out), out[0]), (0, lk.CAP + 1, f"{path}: lines 21-60 of 60"))
        _, every, _ = run("tail", path, "--all")
        self.assertEqual((len(every), every[1]), (61, "1: l1"))

    def test_grep_shows_the_last_matches_and_counts_the_rest(self):
        path = self.dir / "x.log"
        path.write_text("".join(f"line {k}\n" for k in range(1, 30)), encoding="utf-8")
        self.assertEqual(run("tail", path, "-n", "2", "--grep", r"line 1\d"), (0, [
            f"{path}: the last 2 of 10 lines matching /line 1\\d/ (8 earlier: -n 10)", "18: line 18", "19: line 19"], ""))

    def test_an_empty_file_says_so(self):
        path = self.dir / "e.log"
        path.write_bytes(b"")
        self.assertEqual(run("tail", path), (0, [f"{path}: empty"], ""))

    def test_bad_input_exits_2(self):
        (self.dir / "x.log").write_text("a\n", encoding="utf-8")
        for args, said in ((["x.lgo"], "nearest: "), (["x.log", "--grep", "("], "bad --grep")):
            with self.subTest(args=args):
                code, out, err = run("tail", self.dir / args[0], *args[1:])
                self.assertEqual((code, out), (2, []))
                self.assertIn(said, err)

    def test_nearest_puts_a_file_of_the_same_name_first(self):
        found = lk.nearest("web/src/board/client.ts", ["web/src/x.ts", "web/src/api/client.ts", "web/src/board/clients.ts"])
        self.assertEqual(found[0], "web/src/api/client.ts")
        self.assertIn("web/src/board/clients.ts", found)


class Look(Base):
    def test_groups_hits_by_file_under_their_declaration_and_merges_spans(self):
        commit(self.repo, {"web/a.ts": "export function draw(value: number) {\n  return value;\n}\n"})
        code, out, _ = run("look", "value", "--repo", self.repo, "-C", "1")
        self.assertEqual(code, 0)
        at = out.index("== api/b.py (4 hits)")
        self.assertEqual(out[at + 1:at + 13], [
            "  -- def load (:5)", "      5  def load(path):", "      6>     value = path.read()", "      7>     return value",
            "      8  ", "  -- class Store (:10)", "     10  class Store:", "     11>     def save(self, value):",
            "     12          x = 1", "     13>         return value", "== web/a.ts (2 hits)", "  -- function draw (:1)"])

    def test_a_symbol_gives_its_declaration_first(self):
        code, out, _ = run("look", "save", "--repo", self.repo, "-C", "0")
        self.assertEqual(code, 0)
        self.assertEqual(out, ["defined api/b.py:11  (Store) def save(self, value):", "== api/b.py (1 hits)",
                               "  -- Store.save (:11)", "     11> def save(self, value):"])

    def test_in_narrows_and_a_pattern_may_start_with_a_dash(self):
        commit(self.repo, {"web/d.ts": "a\n-> b\n"})
        self.assertEqual(run("look", "-> b", "--repo", self.repo, "--in", "web", "-C", "0"),
                         (0, ["== web/d.ts (1 hits)", "      2> -> b"], ""))
        self.assertEqual(run("look", "line 2", "--repo", self.repo, "--in", "web/a.ts", "-C", "0"),
                         (0, ["== web/a.ts (1 hits)", "      2> line 2"], ""))

    def test_caps_each_mode_and_counts_the_hits_it_left_out(self):
        commit(self.repo, MANY)
        for mode, cap, first, left, every in (
                ([], lk.CAP, [f"      2  web/m{k:02}.ts" for k in range(10)] + ["+25 files"], "+52" + LEFT.format(26), 105),
                (["--flat"], lk.FLAT, ["web/m00.ts:1: hit a", "web/m00.ts:2: hit b"], "+41" + LEFT.format(21), 70),
                (["--count"], lk.FLAT, [f"      2  web/m{k:02}.ts" for k in range(29)],
                 "+12 more hits in 6 file(s) (--all, or narrow with --in)", 35)):
            with self.subTest(mode=mode):
                code, out, _ = run("look", "hit", "--repo", self.repo, *mode)
                self.assertEqual((code, len(out), out[:len(first)], out[-1]), (0, cap, first, left))
                self.assertEqual(len(run("look", "hit", "--repo", self.repo, *mode, "--all")[1]), every)

    def test_cuts_a_long_line_and_a_capped_answer_under_4_kb(self):
        commit(self.repo, {"web/min.js": ("q" * 5000 + "\n") * 60})
        for mode in ([], ["--flat"], ["--count"]):
            with self.subTest(mode=mode):
                code, out, _ = run("look", "q+", "--repo", self.repo, *mode)
                self.assertEqual(code, 0)
                self.assertLessEqual(max(map(len, out)), lk.WIDTH)
                self.assertLess(len("\n".join(out).encode("utf-8")), 4096)
                if mode != ["--count"]:  # one row of 60 hits: nothing to cut
                    self.assertTrue(any(len(line) == lk.WIDTH and line.endswith("…") for line in out))
                    self.assertRegex(out[-1], r"\+\d+" + re.escape(LEFT.format(1)))

    def test_no_hit_exits_1_and_bad_input_2(self):
        self.assertEqual(run("look", "nowhere_at_all", "--repo", self.repo), (1, ["no hits for nowhere_at_all"], ""))
        (self.repo / "run.log").write_text("value\n")  # untracked: `git grep` would say no hits
        for args, said in ((["value", "--in", "api/bb.py"], "nearest: api/b.py"), (["(", "--in", "api"], "git grep"),
                           (["value", "--in", "run.log"], "not tracked: run.log; a log: lk tail")):
            with self.subTest(args=args):
                code, out, err = run("look", *args, "--repo", self.repo)
                self.assertEqual((code, out), (2, []))
                self.assertIn(said, err)

    def test_spans_that_touch_are_one_and_a_gap_keeps_them_two(self):
        self.assertEqual(lk.spans([3, 8], 2, 20), [[1, 10]])
        self.assertEqual(lk.spans([3, 9], 2, 20), [[1, 5], [7, 11]])
        self.assertEqual(lk.spans([19], 2, 20), [[17, 20]])


class SameDiff(Base):
    def merged(self, tested_files, main_files):
        """A branch tested at its first commit, main moved by `main_files`, then main merged into the branch."""
        tested = self.branch("feat", tested_files)
        commit(self.repo, main_files)
        git(self.repo, "checkout", "-q", "feat")
        git(self.repo, "merge", "-q", "--no-edit", "main")
        new = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "main")
        return tested, new

    def test_same_when_main_moved_another_file(self):
        tested, new = self.merged({"web/a.ts": A_TS.replace("line 2\n", "line two\n")}, {"web/c.ts": "c\n"})
        code, out, _ = run("samediff", tested, new, "--repo", self.repo)
        self.assertEqual((code, len(out)), (0, 1))
        self.assertRegex(out[0], r"^SAME \d+ [0-9a-f]{12}$")

    def test_different_when_main_moved_the_same_file(self):
        tested, new = self.merged({"web/a.ts": A_TS.replace("line 2\n", "line two\n")},
                                  {"web/a.ts": A_TS.replace("line 5\n", "line five\n")})  # inside the change's context
        code, out, _ = run("samediff", tested, new, "--repo", self.repo)
        self.assertEqual(code, 1)
        self.assertRegex(out[0], r"^DIFFERENT a=\d+/[0-9a-f]{12} b=\d+/[0-9a-f]{12} first: web/a\.ts$")

    def test_different_after_a_new_change_and_reads_only_its_paths(self):
        tested, _ = self.merged({"web/a.ts": A_TS.replace("line 2\n", "line two\n")}, {"docs/x.md": "# y\n"})
        git(self.repo, "checkout", "-q", "feat")
        newer = commit(self.repo, {"api/b.py": B_PY + "\nEXTRA = 1\n"})
        code, out, _ = run("samediff", tested, newer, "--repo", self.repo)
        self.assertEqual(code, 1)
        self.assertTrue(out[0].endswith("first: api/b.py"), out)
        self.assertEqual(run("samediff", tested, newer, "--repo", self.repo, "--paths", "web")[0], 0)

    def test_a_change_of_the_same_size_differs_by_its_bytes(self):
        tested = self.branch("feat", {"web/a.ts": A_TS.replace("line 2\n", "line X\n")})
        git(self.repo, "checkout", "-q", "feat")
        new = commit(self.repo, {"web/a.ts": A_TS.replace("line 2\n", "line Y\n")})
        git(self.repo, "checkout", "-q", "main")
        code, out, _ = run("samediff", tested, new, "--repo", self.repo)
        a, b = re.fullmatch(r"DIFFERENT a=(\d+)/\w+ b=(\d+)/\w+ first: web/a\.ts", out[0]).groups()
        self.assertEqual((code, a), (1, b))

    def test_an_unknown_sha_exits_2(self):
        code, out, err = run("samediff", "nope", "main", "--repo", self.repo)
        self.assertEqual((code, out), (2, []))
        self.assertIn("unknown", err)


class Grep(Base):
    """`lk grep`: the argv a list, so a quote, a `(` or an option after the pattern breaks nothing."""

    def setUp(self):
        super().setUp()
        commit(self.repo, {"web/g.ts": "one\nsay \"hi\"\na.b(c)\n-> d\n", "api/g.py": "a.b(c)\nx\ny\n"})

    def test_builds_its_argv_options_first_and_each_pattern_after_e(self):
        for argv, want in (
                (["x"], ["-F", "-e", "x", "--"]),
                (["x", "web", "-A", "2"], ["-F", "-A", "2", "-e", "x", "--", "web"]),  # an option after it goes first
                (["-E", "a|b", "web", "api"], ["-E", "-e", "a|b", "--", "web", "api"]),
                (["-e", "a", "-e", "b", "web"], ["-F", "-e", "a", "-e", "b", "--", "web"]),  # with -e every word is a path
                (["--", "-> d", "-i"], ["-F", "-e", "-> d", "--", "-i"]),  # after `--`, words only
                (["-w", "x", "--", "-l"], ["-F", "-w", "-e", "x", "--", "-l"]),
                (["x", "-w", "-l", "-C", "1"], ["-F", "-w", "-l", "-C", "1", "-e", "x", "--"]),
                (["-n", "x", "web"], ["-F", "-e", "x", "--", "web"])):  # `-n` from habit: always on
            with self.subTest(argv=argv):
                args = lk.lk_args.grep_args(argv)
                self.assertEqual(lk.lk_args.grep_argv(args), lk.lk_args.GREP + want)

    def test_finds_what_a_hand_quoted_git_grep_missed(self):
        for argv, want in (
                (["a.b(c)", "web/g.ts", "api/g.py"], ["api/g.py:1:a.b(c)", "web/g.ts:3:a.b(c)"]),  # fixed: no regex
                (["say \"hi\"", "web"], ["web/g.ts:2:say \"hi\""]),  # a quote is just a character
                (["x", "api/g.py", "-A", "1"], ["api/g.py:2:x", "api/g.py-3-y"]),
                (["-E", "^(one|x)$", "web/g.ts", "api/g.py"], ["api/g.py:2:x", "web/g.ts:1:one"]),
                (["-e", "one", "-e", "-> d", "web/g.ts"], ["web/g.ts:1:one", "web/g.ts:4:-> d"])):
            with self.subTest(argv=argv):
                self.assertEqual(run("grep", *argv, "--repo", self.repo), (0, want, ""))

    def test_caps_its_rows_and_cuts_a_long_line(self):
        commit(self.repo, {"web/m.ts": ("hit " + "q" * 300 + "\n") * 50})
        code, out, _ = run("grep", "hit", "--repo", self.repo)
        self.assertEqual((code, len(out), out[-1]), (0, lk.CAP, "+11 more lines (--all)"))
        self.assertEqual(max(map(len, out)), lk.WIDTH)
        self.assertTrue(out[0].endswith("…"))
        self.assertEqual(len(run("grep", "hit", "--repo", self.repo, "--all")[1]), 50)

    def test_no_hit_exits_1_and_bad_input_2(self):
        (self.repo / "run.log").write_text("x\n")
        for argv, code, said in ((["nowhere_at_all"], 1, ""), (["x", "apii"], 2, "no such path"),
                                 (["x", "run.log"], 2, "not tracked: run.log"), ([], 2, "a pattern")):
            with self.subTest(argv=argv):
                got, out, err = run("grep", *argv, "--repo", self.repo)
                self.assertEqual((got, out), (code, ["no hits"] if code == 1 else []))
                self.assertIn(said, err)


HEAD = "_" * 30
BLOCK = [HEAD + " test_one " + HEAD, "    def test_one():", ">       assert x == 2", "E       assert 1 == 2",
         "tests/test_a.py:6: AssertionError"]
SECOND = [HEAD + " test_two[a b] " + HEAD, ">       assert v == 'c'", "E       assert 'a b' == 'c'",
          "tests/test_a.py:11: AssertionError"]
SUMMARY = ["=" * 20 + " short test summary info " + "=" * 20, "FAILED tests/test_a.py::test_one - assert 1 == 2",
           "FAILED tests/test_a.py::test_two[a b] - assert 'a b' == 'c'", "2 failed in 0.06s"]
TWO = ["FF", "=" * 30 + " FAILURES " + "=" * 30] + BLOCK + SECOND + SUMMARY


class Why(unittest.TestCase):
    """`lk why`: a saved pytest run's reds, one row each; `--why`: the first one's E and file:line lines."""

    def rows(self, lines, every=False, why=False):
        return lk.lk_why.red_rows(lines, every, why, lk.clip, lk.ERROR_CHARS)

    def test_a_summary_line_gives_the_whole_id_and_the_reason_after_its_first_dash(self):
        for line, red in (
                ("FAILED tests/test_a.py::test_one - assert 1 == 2", ("FAILED", "tests/test_a.py::test_one", "assert 1 == 2")),
                ("FAILED tests/test_a.py::test_one", ("FAILED", "tests/test_a.py::test_one", "")),
                ("FAILED tests/test_a.py::test_two[a b] - x - y", ("FAILED", "tests/test_a.py::test_two[a b]", "x - y")),
                ("ERROR tests/test_a.py::test_three - RuntimeError: setup broke",
                 ("ERROR", "tests/test_a.py::test_three", "RuntimeError: setup broke")),
                # pytest 9.2.0's own lines for `subTest("a msg [x]")` and `subtests.test(name="a)b")`: `]` or `)` in a label
                ("SUBFAILED[a msg [x]] tests/t.py::U::test_m - AssertionError: 1 != 0",
                 ("SUBFAILED[a msg [x]]", "tests/t.py::U::test_m", "AssertionError: 1 != 0")),
                ("SUBFAILED(name='a)b') tests/t.py::test_p - assert 0",
                 ("SUBFAILED(name='a)b')", "tests/t.py::test_p", "assert 0"))):
            with self.subTest(line=line):
                self.assertEqual(lk.lk_why.reds(["..", line, "1 failed in 0.01s"]), [red])

    def test_a_reason_is_cut_and_more_than_15_reds_are_counted(self):
        rows = self.rows([f"FAILED t.py::test_{n} - " + "x" * 300 for n in range(17)])
        self.assertEqual(rows[0], "  FAILED t.py::test_0 - " + lk.clip("x" * 300, lk.ERROR_CHARS))
        self.assertEqual((len(rows), rows[-1]), (lk.lk_why.IDS_SHOWN + 1, "  +2 more (--all)"))

    def test_why_gives_the_first_reds_lines_then_counts_the_others(self):
        self.assertEqual(self.rows(TWO, why=True), [
            "  FAILED tests/test_a.py::test_one - assert 1 == 2", "    E       assert 1 == 2",
            "    tests/test_a.py:6: AssertionError", "  +1 more reds"])
        self.assertEqual(self.rows(TWO, every=True, why=True)[3:],
                         ["  FAILED tests/test_a.py::test_two[a b] - assert 'a b' == 'c'"])

    def test_why_cuts_the_block_and_each_line(self):
        many = TWO[:3] + [f"E       line {n} " + "y" * 300 for n in range(40)] + TWO[3:]
        kind, block = lk.lk_why.block(many)
        self.assertEqual((kind, len(block)), ("FAILED", lk.lk_why.WHY_LINES))
        rows = self.rows(many, why=True)
        self.assertEqual((len(rows), rows[1]), (lk.lk_why.WHY_LINES + 2, "    " + lk.clip(block[0])))

    def test_why_takes_the_section_that_stands_first_and_its_red(self):
        errors = ["=" * 30 + " ERRORS " + "=" * 30, HEAD + " ERROR at setup of test_three " + HEAD,
                  ">       raise RuntimeError('setup broke')", "E       RuntimeError: setup broke",
                  "tests/test_a.py:16: RuntimeError"]
        lines = TWO[:1] + errors + TWO[1:-1] + ["ERROR tests/test_a.py::test_three - RuntimeError: setup broke", "2 failed"]
        self.assertEqual(self.rows(lines, why=True), [
            "  ERROR tests/test_a.py::test_three - RuntimeError: setup broke", "    E       RuntimeError: setup broke",
            "    tests/test_a.py:16: RuntimeError", "  +2 more reds"])

    def test_no_red_adds_nothing_and_the_command_exits_1(self):
        self.assertEqual(self.rows(["..", "3 passed in 0.01s"], why=True), [])
        self.assertEqual(lk.lk_why.block(["3 passed in 0.01s"]), ("", []))
        self.assertEqual(lk.lk_why.reds(["ERROR    app:test_a.py:4 db down - retry"]), [])  # a red's captured log
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "run.log"
            log.write_text("\n".join(TWO) + "\n", encoding="utf-8")
            self.assertEqual(run("why", log)[:2], (0, ["  FAILED tests/test_a.py::test_one - assert 1 == 2",
                                                         "  FAILED tests/test_a.py::test_two[a b] - assert 'a b' == 'c'"]))
            log.write_text("3 passed\n", encoding="utf-8")
            self.assertEqual(run("why", log)[0], 1)


def pytest_runs() -> dict[str, subprocess.CompletedProcess]:
    """`samples/pytest_subtests.txt`'s runs by case: real pytest 9 output with subtests."""
    text = (Path(__file__).parent / "samples" / "pytest_subtests.txt").read_text(encoding="utf-8")
    runs = re.findall(r"^#### (\w+) exit (\d)\n(.*?)(?=^#### |\Z)", text, re.M | re.S)
    return {case: subprocess.CompletedProcess([], int(code), body.encode("utf-8"), b"") for case, code, body in runs}


class Subtests(unittest.TestCase):
    """lk-subtests-summary: a pytest run with subtests ends `…, 3 subtests passed in 0.01s`, which `<n> <word>` missed,
    so the run was an ERROR row with no red named; a failed unittest subTest is only a `SUBFAILED(i=1) <id>` line."""

    def test_a_run_with_subtests_gives_its_counts_and_each_red_by_its_id(self):
        runs, a = pytest_runs(), "  SUBFAILED(i=1) test_sub.py::Failed::test_one_subtest_fails - AssertionError: 1 != 0"
        for case, rows in (
                ("passed", ["pytest t 2 passed, 3 deselected, 3 subtests passed"]),
                ("failed", ["pytest t 1 failed, 1 passed, 4 deselected, 1 subtests passed", a]),
                ("mixed", ["pytest t 4 failed, 3 passed, 5 subtests passed", a,
                           "  FAILED test_sub.py::test_plain_red - assert 1 == 2",
                           "  SUBFAILED[half] (i=1) test_sub.py::test_fixture_subtests - assert 1 == 0",
                           "  FAILED test_sub.py::test_fixture_subtests - contains 1 failed subtest"])):
            with self.subTest(case=case):
                got = lk.lk_test.run_rows("pytest t", runs[case], {"--pytest"}, lk)
                self.assertEqual(got, rows)
                self.assertTrue(lk.lk_test.SUMMARY_ROW.match(got[0]), got[0])  # logged to runs.log
        self.assertEqual(lk.lk_test.run_rows("pytest t", runs["mixed"], {"--pytest", "--why"}, lk)[1:], [
            a, "    E               AssertionError: 1 != 0", "    test_sub.py:15: AssertionError", "  +3 more reds"])


RED_ONE = ("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n\n"
           "    def test_red(self):\n        self.assertEqual(1, 2)\n")


class RunsLog(Base):
    """`lk test` in a worktree on a branch appends its summary rows to `<main tree>/.work/<branch>/runs.log`; the main
    tree and a detached head log nothing (no batch)."""

    def log(self, branch):
        path = self.repo / ".work" / branch / "runs.log"
        return [line.split(" ", 3)[3] for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []

    def test_a_worktree_on_a_branch_logs_its_summary_rows_and_no_other(self):
        commit(self.repo, {"tests/test_a.py": RED_ONE})
        wt = self.dir / "wt"
        git(self.repo, "worktree", "add", "-q", "-b", "lane-x", str(wt))
        for _ in range(2):
            self.assertEqual(run("test", "tests/test_a.py", "--repo", wt)[0], 1)
        row = "unittest tests/test_a.py 2 tests: FAILED (failures=1)"
        self.assertEqual(self.log("lane-x"), [row, row])
        sha8 = git(wt, "rev-parse", "--short=8", "HEAD")
        stamp = (self.repo / ".work" / "lane-x" / "runs.log").read_text(encoding="utf-8").split(" ", 3)[2]
        self.assertEqual(stamp, sha8)
        for rows, kept in ((["ran: x", "  FAIL test_red (t.T.test_red)", "pytest x 1 failed, 4 passed",
                             "unittest y 0 tests: OK", "unittest z ERROR (exit 3): boom"],
                            ["pytest x 1 failed, 4 passed", "unittest y 0 tests: OK"]),):
            lk.lk_test.logged(wt, rows)
            self.assertEqual(self.log("lane-x")[2:], kept)

    def test_the_main_tree_and_a_detached_head_log_nothing(self):
        commit(self.repo, {"tests/test_a.py": RED_ONE})
        self.assertEqual(run("test", "tests/test_a.py", "--repo", self.repo)[0], 1)
        wt = self.dir / "wt"
        git(self.repo, "worktree", "add", "-q", "--detach", str(wt))
        lk.lk_test.logged(wt, ["unittest x 2 tests: OK"])
        self.assertFalse((self.repo / ".work").exists())


if __name__ == "__main__":
    unittest.main()
