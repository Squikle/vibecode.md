"""`tools/work/lk_ci.py` and `lk_test.py`: `lk reds`, `lk status` and `lk test` on logs, gate files and repositories made
in the test; `lk_args`' test paths."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from test_lk import A_TS, Base, commit, git, lk, run

import lk_args
import lk_test

# The list reporter's failures, a retry, the summary's lists and counts.
LOG = """Running 8 tests using 2 workers
  ✘  1 [parallel] › e2e/codeLook.spec.ts:19:1 › the header shows its owner (3.1s)

  1) [parallel] › e2e/codeLook.spec.ts:19:1 › the header shows its owner ─────

    Error: expect(locator).toHaveCount(expected) failed

      at /home/x/wt/web/e2e/codeLook.spec.ts:21:5

  2) [parallel] › e2e/keys.spec.ts:53:1 › Find Action lists back ───

    TimeoutError: locator.click: Timeout 5000ms exceeded.
      at /home/x/wt/web/e2e/keys.spec.ts:60:3

  3) [serial] › e2e/hop.spec.ts:39:1 › a hop is short @serial ───

    Error: first try failed

    Retry #1 ─────

    Error: second try failed

  2 failed
    [parallel] › e2e/codeLook.spec.ts:19:1 › the header shows its owner ──
    [parallel] › e2e/keys.spec.ts:53:1 › Find Action lists back ──
  1 flaky
    [serial] › e2e/hop.spec.ts:39:1 › a hop is short @serial ──
  5 passed (1.2m)
"""
KNOWN = {"reds": [
    {"test": "codeLook.spec.ts:19", "machines": ["box"], "kind": "red"},
    {"test": "hop.spec.ts", "title": "a hop is short", "machines": ["box"], "renderer": "software", "kind": "flake"},
    {"test": "app.Store::test_save", "part": "unit", "kind": "flake"}]}
JUNIT = """<testsuite><testcase classname="app.Store" name="test_save"><failure message="boom"/></testcase>
<testcase classname="app.Store" name="test_load"><error>Traceback
KeyError: x</error></testcase><testcase classname="app.Store" name="test_ok"/>
<testcase classname="app.Store" name="test_off"><skipped/></testcase></testsuite>"""


class Reds(Base):
    def setUp(self):
        super().setUp()
        self.known = self.dir / "known.json"
        self.known.write_text(json.dumps(KNOWN), encoding="utf-8")

    def reds(self, *argv):
        return run("reds", *argv, "--known", self.known, "--machine", "box")

    def test_one_row_per_red_with_known_or_new_its_error_and_its_retries(self):
        log = self.dir / "e2e.log"
        log.write_text(LOG, encoding="utf-8")
        code, out, _ = self.reds(log, "--renderer", "software")
        self.assertEqual((code, out[0]), (0, f"{log}: 5 passed, 2 failed, 1 flaky (e2e, box, software)"))
        self.assertEqual(out[1].split()[:2], ["codeLook.spec.ts:19", "known"])
        self.assertIn("the header shows its owner | Error: expect(locator).toHaveCount(expected) failed | no retry",
                      out[1])
        self.assertEqual(out[2].split()[:2], ["keys.spec.ts:53", "NEW"])
        self.assertIn("| TimeoutError: locator.click: Timeout 5000ms exceeded. |", out[2])
        self.assertTrue(out[3].startswith("  hop.spec.ts:39  known flake  a hop is short @serial | Error: first try"))
        self.assertTrue(out[3].endswith("| retries 1, flaky"))
        self.assertEqual(len(out), 4)

    def test_an_entry_of_another_machine_or_renderer_is_not_known(self):
        log = self.dir / "e2e.log"
        log.write_text(LOG, encoding="utf-8")
        self.assertEqual([row.split()[1] for row in self.reds(log)[1][1:]], ["known", "NEW", "NEW"])  # renderer any
        other = run("reds", log, "--known", self.known, "--machine", "other", "--renderer", "software")[1]
        self.assertEqual([row.split()[1] for row in other[1:]], ["NEW", "NEW", "NEW"])

    def test_reads_a_log_whose_utf8_came_through_as_cp437(self):
        good, bad = self.dir / "good.log", self.dir / "bad.log"
        good.write_text(LOG, encoding="utf-8")
        bad.write_text(LOG.encode("utf-8").decode("cp437"), encoding="utf-8")  # `›` as `ΓÇ║`
        self.assertEqual(self.reds(bad)[1][1:], self.reds(good)[1][1:])
        self.assertEqual(len(self.reds(bad)[1]), 4)

    def test_a_progress_line_after_a_failure_is_not_its_stack(self):
        text = ("  1) [parallel] › e2e/compare.spec.ts:231:1 › the head panel ──\n\n"
                "    Test timeout of 60000ms exceeded.\n"
                "[5/9] [parallel] › e2e/compare.spec.ts:240:1 › the next test\n")
        _, tests = lk.lk_ci.playwright(text)
        self.assertEqual([(t["id"], t["at"], t["error"]) for t in tests],
                         [("compare.spec.ts:231", "", "Test timeout of 60000ms exceeded.")])

    def test_a_junit_report_is_judged_by_its_id_and_its_part(self):
        report = self.dir / "unit-1.xml"
        report.write_text(JUNIT, encoding="utf-8")
        code, out, _ = self.reds(report)
        self.assertEqual(out[0], f"{report}: 1 passed, 2 failed, 0 flaky, 1 skipped (unit, box, any)")
        self.assertEqual(out[1], "  app.Store::test_save  known flake  test_save | boom | no retry")
        self.assertEqual(out[2], "  app.Store::test_load  NEW  test_load | Traceback | no retry")
        self.assertEqual(self.reds(report, "--part", "lint")[1][1].split()[1], "NEW")  # the entry is unit's
        report.write_text("<testsuite>", encoding="utf-8")
        self.assertEqual(self.reds(report)[0], 2)

    def test_caps_its_rows_and_says_how_many_it_left_out(self):
        log = self.dir / "e2e.log"
        log.write_text("".join(f"  {k}) [parallel] › e2e/many.spec.ts:{k}:1 › red {k} ──\n\n    Error: e{k}\n\n"
                               for k in range(1, 46)) + "  45 failed\n", encoding="utf-8")
        code, out, _ = self.reds(log)
        self.assertEqual((code, len(out), out[-1]), (0, lk.CAP, "+7 more lines (--all)"))
        every = self.reds(log, "--all")[1]
        self.assertEqual(len(every), 46)
        self.assertTrue(every[-1].startswith("  many.spec.ts:45  NEW  red 45"))

    def test_a_missing_log_or_a_bad_known_file_exits_2(self):
        (self.dir / "e2e.log").write_text("", encoding="utf-8")
        code, out, err = self.reds(self.dir / "e2e.lgo")
        self.assertEqual((code, out), (2, []))
        self.assertIn("e2e.log", err)
        self.known.write_text("{", encoding="utf-8")
        self.assertIn("bad known-reds file", self.reds(self.dir / "e2e.log")[2])


class Status(Base):
    def test_says_it_all_in_15_lines(self):
        head = self.branch("feat", {"web/a.ts": A_TS.replace("line 2\n", "line two\n")})
        commit(self.repo, {"web/c.ts": "c\n"})
        s8, ci = head[:8], self.repo / ".work" / "ci"
        (ci / f"{s8}.only").mkdir(parents=True)
        part = {"name": "unit", "machine": "box", "where": "host", "passed": 4943, "failed": 0, "skipped": 0}
        (ci / f"{s8}.only.json").write_text(json.dumps({"sha": head, "verdict": "GREEN", "seconds": 838,
                                                        "parts": [part], "skipped": []}), encoding="utf-8")
        (ci / f"{s8}.only" / "gate.pid").write_text(f"pid {os.getpid()}\nsession s\n", encoding="utf-8")
        (ci / "cpu").mkdir()
        (ci / "cpu" / "slot2").write_text(f"gate-{s8} 2026-12-09T10:00\npid {os.getpid()}\n", encoding="utf-8")
        (ci / "cpu" / "slot1").write_text(f"gate-deadbeef 2026-12-09T10:00\npid {os.getpid()}\n", encoding="utf-8")
        (self.repo / ".work" / "browser.lock").write_text(f"gate-{s8} 2026-12-09T10:00\n", encoding="utf-8")
        (self.repo / ".work" / "docker.lock").write_text("lane-x 2026-12-09T10:01\n", encoding="utf-8")
        code, out, _ = run("status", "feat", "--repo", self.repo)
        main = git(self.repo, "rev-parse", "main")
        self.assertEqual(code, 0)
        self.assertEqual(out[:3], [f"HEAD {s8} feat: ahead 1, behind 1 of main {main[:8]}", "MERGE clean with main",
                                   "PLAN n/a (no tools/ci/gate.py)"])
        self.assertTrue(out[3].startswith(f"GATE {s8} GREEN 13m58s | unit 4943/0 | shipped: no ({s8}.only.json, "))
        self.assertEqual(out[4], f"RUN gate running ({s8}.only, pid {os.getpid()}); holds cpu slot2")
        self.assertEqual(out[5:], [f"LOCK browser held by gate-{s8} 2026-12-09T10:00 (this sha)",
                                   "LOCK docker held by lane-x 2026-12-09T10:01"])

    def test_a_conflict_names_its_files_and_one_in_docs_alone_says_so(self):
        for name, files, kind in (("code", {"web/a.ts": "mine\n"}, "conflict"), ("text", {"docs/x.md": "mine\n"},
                                                                                     "docs-only conflict")):
            with self.subTest(name):
                sha = self.branch(name, files)
                commit(self.repo, {rel: f"main {name}\n" for rel in files})
                out = run("status", sha, "--repo", self.repo)[1]
                self.assertEqual(out[1], f"MERGE {kind} with main: {next(iter(files))}")
                self.assertEqual(out[2:], ["PLAN n/a (no tools/ci/gate.py)", f"GATE {sha[:8]} none in "
                                           f"{self.repo.resolve() / '.work' / 'ci'}", "LOCK none held"])

    def test_takes_a_worktree_folder_and_reads_the_plan_of_its_gate(self):
        plan = "import sys\nprint('checking')\nprint('PLAN unit e2e for', sys.argv[2])\n"
        commit(self.repo, {"tools/ci/gate.py": plan})
        tree = self.dir / "lane-folder"
        git(self.repo, "worktree", "add", "-q", "-b", "lane", str(tree))
        out = run("status", "lane-folder", "--repo", self.repo)[1]
        sha = git(self.repo, "rev-parse", "lane")
        self.assertEqual(out[0], f"HEAD {sha[:8]} lane: ahead 0, behind 0 of main {sha[:8]}")
        self.assertEqual(out[2], f"PLAN unit e2e for {sha}")

    def test_an_unknown_target_exits_2_with_the_close_branches(self):
        self.branch("feature-x", {"web/z.ts": "z\n"})
        code, out, err = run("status", "feature-y", "--repo", self.repo)
        self.assertEqual((code, out), (2, []))
        self.assertIn("unknown id, branch or sha: feature-y; close: feature-x", err)


PYTEST = """import pathlib, sys
pathlib.Path("argv.txt").write_text(" ".join(sys.argv[1:]), encoding="utf-8")
red = any("test_b" in arg for arg in sys.argv)
print("FAILED tests/test_b.py::test_red - assert 1 == 2" if red else ".")
print("1 failed, 1 passed in 0.12s" if red else "1 passed in 0.05s")
sys.exit(1 if red else 0)
"""
GREEN = "import unittest\n\n\nclass A(unittest.TestCase):\n    def test_green(self):\n        pass\n"
RED = ("import unittest\n\n\nclass B(unittest.TestCase):\n    def test_red(self):\n        self.assertEqual(1, 2)\n\n"
       "    def test_fine(self):\n        pass\n")


class Test(Base):
    def setUp(self):
        super().setUp()
        commit(self.repo, {"api/tests/test_a.py": GREEN, "api/tests/test_b.py": RED, "api/src/.keep": ""})

    def run_test(self, *argv):
        return run("test", *argv, "--repo", self.repo, "--in", "api")

    def test_runs_unittest_per_path_and_gives_each_red_with_its_reason(self):
        code, out, _ = self.run_test("api/tests/test_a.py", "test_b.py")
        self.assertEqual(code, 1)
        self.assertEqual(out[:3], ["ran: tests/test_a.py tests/test_b.py", "unittest tests/test_a.py 1 tests: OK",
                                   "unittest tests/test_b.py 2 tests: FAILED (failures=1)"])
        self.assertTrue(out[3].startswith("  FAIL test_b.B.test_red - AssertionError: 1 != 2"), out)
        bt = self.repo / ".bt"
        self.assertEqual([p.name for p in bt.iterdir()], [f"{os.getpid()}-2"])  # the green run's folder is gone
        # only `TMPDIR` is the run's: a Git bash a test starts keeps the user's `TEMP` for `/tmp` (kit-merge-tmp)
        with mock.patch.dict(os.environ, {"TEMP": "u-temp", "TMP": "u-tmp", "TMPDIR": "u-tmpdir"}):
            env = lk_test.run_env(self.repo, bt / "r")
        self.assertEqual((env["TEMP"], env["TMP"], env["TMPDIR"]), ("u-temp", "u-tmp", str(bt / "r")))

    def test_a_case_runs_alone_and_why_shows_its_frame(self):
        code, out, _ = self.run_test("tests/test_b.py:test_red", "--why")
        self.assertEqual(out[:2], ["ran: tests/test_b.py::test_red", "unittest tests/test_b.py::test_red 1 tests: "
                                   "FAILED (failures=1)"])
        self.assertTrue(out[3].strip().startswith('File "') and "test_b.py" in out[3], out)
        self.assertEqual(out[-1].strip(), "AssertionError: 1 != 2")

    def test_pytest_gets_every_arg_and_a_temp_folder_of_its_own(self):
        fake = self.dir / "fake" / "pytest"
        fake.mkdir(parents=True)
        (fake / "__main__.py").write_text(PYTEST, encoding="utf-8")
        with mock.patch.dict(os.environ, {"PYTHONPATH": str(fake.parent)}):
            code, out, _ = self.run_test("--pytest", "test_b.py", "-k", "test_a.py")
        self.assertEqual(code, 1)
        self.assertEqual(out[:3], ["ran: tests/test_b.py", "pytest tests/test_b.py -k test_a.py 1 failed, 1 passed",
                                   "  FAILED tests/test_b.py::test_red - assert 1 == 2"])
        argv = (self.repo / "api" / "argv.txt").read_text(encoding="utf-8")
        self.assertIn(f"--basetemp {self.repo.resolve() / '.bt' / f'{os.getpid()}-1'}", argv)

    def test_pytest_missing_exits_2_with_the_fix(self):
        gone = self.dir / "gone" / "pytest"
        gone.mkdir(parents=True)
        (gone / "__init__.py").write_text("raise ImportError('no pytest here')\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"PYTHONPATH": str(gone.parent)}):
            code, out, err = self.run_test("--pytest", "test_b.py")
        self.assertEqual((code, out), (2, []))
        self.assertIn("-m pip install pytest`, or name one that has it: --python <exe>; or drop --pytest", err)

    def test_a_path_that_is_nowhere_exits_2_with_the_nearest(self):
        code, out, err = self.run_test("tests/test_c.py")
        self.assertEqual((code, out), (2, []))
        self.assertIn("no such test path: tests/test_c.py; nearest: tests/test_", err)


def reads(text):
    """A green unittest file whose source holds `text`, as a test that reads a file by its path holds it."""
    return f"import unittest\n\nPATH = {text!r}\n\n\nclass A(unittest.TestCase):\n    def test_green(self):\n        pass\n"


class Named(Base):
    """A touched file that is no test runs the tests that name it (kit stack 1218d: a lane reworded a template, and
    `test_first_message.py`, which reads it by path and imports nothing, stayed unrun until the full suites)."""
    AGENT = "skills/k/templates/team/dot-opencode/agents/coordinator.md"

    def setUp(self):
        super().setUp()
        commit(self.repo, {self.AGENT: "act on it\n", "skills/k/templates/solo/dot-opencode/agents/coordinator.md": "",
                           ".opencode/agents/coordinator.md": "", ".opencode/commands/coordinator.md": "",
                           "docs/coordinator.md": "", "docs/README.md": "", "README.md": "", "tools/README.md": "",
                           "web/README.md": "", "skills/k/README.md": "", "docs/only.md": "",
                           "skills/k/scripts/tests/test_first.py":
                               reads('SKILL / f"templates/{name}/dot-opencode/agents/coordinator.md"'),
                           "tests/test_names.py": reads('ROOT / "coordinator.md", ROOT / "README.md"'),
                           "tests/test_docs.py": reads('ROOT / "docs/README.md"'),
                           "tests/test_sub.py": reads('ROOT / "subagents/coordinator.md"'),  # no agents/coordinator.md
                           "tools/run_test.py": "", "tools/tests/test_run.py":
                               "import unittest\n\nif False:\n    import run_test\n\n\nclass A(unittest.TestCase):\n"
                               "    def test_green(self):\n        pass\n"})

    def test_a_tool_named_like_a_test_runs_the_test_that_imports_it(self):
        code, out, _ = run("test", "tools/run_test.py", "--repo", self.repo)
        self.assertEqual((code, out), (0, [
            "ran: tools/tests/test_run.py",  # `*_test.py` outside a tests folder is a tool, as lk_test.py
            "added tools/tests/test_run.py: it imports run_test (touched tools/run_test.py)",
            "unittest tools/tests/test_run.py 1 tests: OK"]))

    def test_a_template_text_change_runs_the_test_that_reads_that_template(self):
        code, out, _ = run("test", self.AGENT, "--repo", self.repo)
        first = "skills/k/scripts/tests/test_first.py"
        self.assertEqual((code, out), (0, [
            f"ran: {first}",
            f"added {first}: it names agents/coordinator.md (touched {self.AGENT})",
            f"unittest {first} 1 tests: OK"]))

    def test_a_name_too_common_matches_on_its_path_and_a_file_no_test_names_runs_nothing(self):
        code, out, _ = run("test", "docs/README.md", "--repo", self.repo)
        self.assertEqual((code, out), (0, [
            "ran: tests/test_docs.py",  # `tests/test_names.py` names README.md, held by 5 files: not this one's test
            "added tests/test_docs.py: it names docs/README.md (touched docs/README.md)",
            "unittest tests/test_docs.py 1 tests: OK"]))
        (self.repo / "tests/test_names.py").unlink()  # deleted, still tracked: read as empty, no traceback
        code, out, _ = run("test", "docs/only.md", "--repo", self.repo)
        self.assertEqual((code, out), (0, ["ran: (no test names a touched file)",
                                           "touched docs/only.md: no test names only.md"]))


class Args(unittest.TestCase):
    def test_paths_from_the_tree_the_folder_or_bare_map_to_the_folder(self):
        with mock.patch.object(Path, "exists", lambda p: p.as_posix().endswith(("run/tests/x.py", "run/tests"))):
            tracked = ["tests/x.py", "tests/y_test.py"]
            for arg, want in (("api/tests/x.py", "tests/x.py"), ("./tests/x.py", "tests/x.py"),
                              ("x.py", "tests/x.py"), ("x.py:case", "tests/x.py::case"),
                              ("tests/x.py::A::b", "tests/x.py::A::b"), ("tests", "tests"), ("z.py", "z.py")):
                with self.subTest(arg):
                    self.assertEqual(lk_args.test_path(arg, Path("/run"), "api", tracked), want)

    def test_an_option_value_is_not_a_path(self):
        args = ["x.py", "-k", "test_a.py", "--tb=short", "-x", "y.py"]
        self.assertEqual(lk_args.path_at(args), [0, 5])
        self.assertEqual(lk_args.ran(args), "ran: x.py y.py")
        self.assertEqual(lk_args.ran(["-x"]), "ran: (no path: the runner's own discovery)")

    def test_split_takes_lk_tests_own_options_out(self):
        self.assertEqual(lk_args.test_split(["--in", "api", "x.py", "--why", "-k", "a", "--python", "py", "--pytest"]),
                         ({"repo": None, "inside": "api", "python": "py"}, {"--why", "--pytest"}, ["x.py", "-k", "a"]))


if __name__ == "__main__":
    unittest.main()
