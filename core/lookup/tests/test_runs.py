"""`kit test` on small repositories made in the test, and `kit test --log` on logs and reports."""
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project import Base, commit, folder, git, run  # noqa: E402

from lookup import picks, reds, runs, texts, why  # noqa: E402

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
    {"test": "e2e/codeLook.spec.ts::the header shows its owner", "machines": ["box"], "kind": "red"},
    {"test": "hop.spec.ts", "title": "a hop is short", "machines": ["box"], "renderer": "software", "kind": "flake"},
    {"test": "app.Store::test_save", "part": "unit", "kind": "flake"}]}
JUNIT = """<testsuite><testcase classname="app.Store" name="test_save"><failure message="boom"/></testcase>
<testcase classname="app.Store" name="test_load"><error>Traceback
KeyError: x</error></testcase><testcase classname="app.Store" name="test_ok"/>
<testcase classname="app.Store" name="test_off"><skipped/></testcase></testsuite>"""

HEAD = "_" * 30
BLOCK = [HEAD + " test_one " + HEAD, "    def test_one():", ">       assert x == 2", "E       assert 1 == 2",
         "tests/test_a.py:6: AssertionError"]
SECOND = [HEAD + " test_two[a b] " + HEAD, ">       assert v == 'c'", "E       assert 'a b' == 'c'",
          "tests/test_a.py:11: AssertionError"]
SUMMARY = ["=" * 20 + " short test summary info " + "=" * 20, "FAILED tests/test_a.py::test_one - assert 1 == 2",
           "FAILED tests/test_a.py::test_two[a b] - assert 'a b' == 'c'", "2 failed in 0.06s"]
TWO = ["FF", "=" * 30 + " FAILURES " + "=" * 30] + BLOCK + SECOND + SUMMARY

PYTEST = """import os, pathlib, sys
if "--collect-only" in sys.argv:
    print("SKIPPED [1] test_later.py:2: why\\n" * ("test_later" in sys.argv[-1]))
    sys.argv[-1] = sys.argv[-1].replace("test_later", "test_empty")
    sys.exit(5 if "test_empty" in sys.argv[-1] else 0)
pathlib.Path("argv.txt").write_text(" ".join(sys.argv[1:]), encoding="utf-8")
red, none = (any(name in arg for arg in sys.argv) for name in ("test_b", "test_none"))
print("FAILED tests/test_b.py::test_red - assert 1 == 2" if red else ".")
said = "1 failed, 1 passed" if red else "3 deselected" if none else "1 passed, 1 exploded" if "odd" in sys.argv else "1 passed"
print(said + " in 0.12s", flush=True)
if "quit" in sys.argv:
    os._exit(0)
if "stop" in sys.argv:
    print("!!!!!! KeyboardInterrupt !!!!!!\\n1 passed in 0.12s") or sys.exit(2)
if "limit" in sys.argv:
    print("coverage is under its limit") or sys.exit(1)
sys.exit(1 if red else 5 if none else 0)
"""
GREEN = "import unittest\n\n\nclass A(unittest.TestCase):\n    def test_green(self):\n        pass\n"
RED = ("import unittest\n\n\nclass B(unittest.TestCase):\n    def test_red(self):\n        self.assertEqual(1, 2)\n\n"
       "    def test_fine(self):\n        pass\n")
# A red test, then the whole process gone with exit 0 and no summary; the second one printed that of a green run before.
QUIT = ("import os, sys, unittest\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n        self.fail('red')\n\n"
        "    def test_b(self):\n        sys.stderr.write(INNER)\n        sys.stderr.flush()\n        os._exit(0)\n\n\nINNER = ''\n")
QUIT_LATE = QUIT.replace("INNER = ''", "INNER = '\\nRan 1 test in 0.001s\\n\\nOK\\n'")


def case(body, before="", head="import unittest\n"):
    """A test file with one test of these lines."""
    return f"{head}\n\nclass A(unittest.TestCase):\n{before}    def test_a(self):\n" + "".join(f"        {x}\n" for x in body)


class Reds(Base):
    def setUp(self):
        super().setUp()
        self.known, self.log = self.dir / "known.json", self.dir / "e2e.log"
        self.known.write_text(json.dumps(KNOWN), encoding="utf-8")
        self.log.write_text(LOG, encoding="utf-8")

    def reds(self, *argv):
        return run("test", "--log", *argv, "--known", self.known, "--machine", "box")

    def test_one_row_per_red_with_known_or_new_its_error_and_its_retries(self):
        code, out, _ = self.reds(self.log, "--renderer", "software")
        self.assertEqual((code, out[0]), (1, f"{self.log}: 5 passed, 2 failed, 1 flaky (e2e, box, software)"))
        self.assertEqual(out[1].split()[:2], ["e2e/codeLook.spec.ts:19", "known"])
        self.assertIn("the header shows its owner | Error: expect(locator).toHaveCount(expected) failed | no retry", out[1])
        self.assertEqual(out[2].split()[:2], ["e2e/keys.spec.ts:53", "NEW"])
        self.assertIn("| TimeoutError: locator.click: Timeout 5000ms exceeded. |", out[2])
        self.assertTrue(out[3].startswith("  e2e/hop.spec.ts:39  known flake  a hop is short @serial | Error: first try"), out[3])
        self.assertTrue(out[3].endswith("| retries 1, flaky"))
        self.assertEqual(len(out), 4)

    def test_an_entry_of_another_machine_renderer_or_line_is_not_known(self):
        self.known.write_text(json.dumps({"reds": [{**KNOWN["reds"][0], "test": "codeLook.spec.ts::the header shows its owner",
                                                    "at": "codeLook.spec.ts:21"}, *KNOWN["reds"][1:]]}), encoding="utf-8")
        self.assertEqual([row.split()[1] for row in self.reds(self.log)[1][1:]], ["known", "NEW", "NEW"])  # renderer any
        other = run("test", "--log", self.log, "--known", self.known, "--machine", "other", "--renderer", "software")[1]
        self.assertEqual([row.split()[1] for row in other[1:]], ["NEW", "NEW", "NEW"])
        self.log.write_text(LOG.replace("codeLook.spec.ts:21:5", "codeLook.spec.ts:22:5"), encoding="utf-8")
        self.assertEqual(self.reds(self.log)[1][1].split()[1], "NEW")  # it fails at another line than the listed red

    def test_the_known_list_and_the_machines_name_are_the_projects_own(self):
        """As the gate takes them: the list of the main checkout, never the lane's own; the name in `machine.json`."""
        commit(self.repo, {".kit/known-reds.json": json.dumps(KNOWN), ".gitignore": ".work/\n"})
        lane = self.dir / "lane"
        git(self.repo, "worktree", "add", "-q", "-b", "job", str(lane))
        (lane / ".kit/known-reds.json").write_text('{"reds": []}', encoding="utf-8")
        for at, name in ((".git/vibecode", "box"), (".work/ci", "old")):  # the second: where it lay before, which nobody reads
            (self.repo / at).mkdir(parents=True)
            (self.repo / at / "machine.json").write_text(json.dumps({"name": name}), encoding="utf-8")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(lane)
        with mock.patch.object(reds.gate()[0], "checkout", lambda: lane):  # it goes by where the kit lies, and this one lies outside
            out = run("test", "--log", self.log)[1]
        self.assertEqual((out[0].split(" (")[1], [row.split()[1] for row in out[1:]]), ("e2e, box, any)", ["known", "NEW", "NEW"]))

    def test_reads_a_log_whose_utf8_came_through_as_cp437(self):
        bad = self.dir / "e2e-bad.log"
        bad.write_text(LOG.encode("utf-8").decode("cp437"), encoding="utf-8")
        self.assertEqual(self.reds(bad)[1][1:], self.reds(self.log)[1][1:])
        self.assertEqual(len(self.reds(bad)[1]), 4)

    def test_a_log_without_project_names_or_with_a_space_in_one_is_read_too(self):
        for name in ("", "[Mobile Chrome] › "):
            with self.subTest(name):
                self.log.write_text(re.sub(r"\[\w+\] › e2e/", f"{name}tests/", LOG), encoding="utf-8")
                self.assertEqual([row.split()[0] for row in self.reds(self.log)[1][1:]],
                                 ["tests/codeLook.spec.ts:19", "tests/keys.spec.ts:53", "tests/hop.spec.ts:39"])
                self.assertTrue(self.reds(self.log)[1][3].endswith("retries 1, flaky"))

    def test_a_progress_line_after_a_failure_is_not_its_stack(self):
        text = ("  1) [parallel] › e2e/compare.spec.ts:231:1 › the head panel ──\n\n"
                "    Test timeout of 60000ms exceeded.\n"
                "[5/9] [parallel] › e2e/compare.spec.ts:240:1 › the next test\n")
        _, tests, _ = reds.playwright(text.splitlines())
        self.assertEqual([(t["id"], t["at"], t["error"]) for t in tests],
                         [("e2e/compare.spec.ts:231", "", "Test timeout of 60000ms exceeded.")])

    def test_a_junit_report_is_judged_by_its_id_and_its_part(self):
        report = self.dir / "unit-1.xml"
        report.write_text(JUNIT, encoding="utf-8")
        code, out, _ = self.reds(report)
        self.assertEqual((code, out[0]), (1, f"{report}: 1 passed, 2 failed, 0 flaky, 1 skipped (unit, box, any)"))
        self.assertEqual(out[1], "  app.Store::test_save  known flake  test_save | boom | no retry")
        self.assertEqual(out[2], "  app.Store::test_load  NEW  test_load | Traceback | no retry")
        self.assertEqual(self.reds(report, "--part", "lint")[1][1].split()[1], "NEW")  # the entry is unit's
        report.write_text(JUNIT.replace("test_load", "test_save"), encoding="utf-8")  # one test, two browsers
        self.assertEqual([row.rsplit(" | ", 1)[1] for row in self.reds(report)[1][1:]], ["no retry, failed 2 times"])
        report.write_text("<testsuite>", encoding="utf-8")
        self.assertEqual(self.reds(report)[0], 2)

    def test_caps_its_rows_and_says_how_many_it_left_out(self):
        self.log.write_text("".join(f"  {k}) [parallel] › e2e/many.spec.ts:{k}:1 › red {k} ──\n\n    Error: e{k}\n\n"
                                    for k in range(1, 46)) + "  45 failed\n", encoding="utf-8")
        code, out, _ = self.reds(self.log)
        self.assertEqual((code, len(out), out[-1]), (1, texts.CAP, "+7 more lines (--all)"))
        every = self.reds(self.log, "--all")[1]
        self.assertEqual(len(every), 46)
        self.assertTrue(every[-1].startswith("  e2e/many.spec.ts:45  NEW  red 45"))

    def test_its_exit_code_is_that_of_the_run(self):
        green, flaky = "  5 passed (1.2m)\n", LOG[LOG.index("  3)"):LOG.index("  2 failed")] + LOG[LOG.index("  1 flaky"):]
        for name, text, code in (("a.log", green, 0), ("b.log", flaky, 0), ("c.log", LOG, 1), ("d.log", "", 1),
                                 ("e.log", "  3 skipped\n", 1), ("f.xml", "<testsuite/>", 1), ("g.log", "npm ERR! gone\n", 1),
                                 ("h.xml", '<testsuite><testcase name="a"/></testsuite>', 0)):
            with self.subTest(name):
                (self.dir / name).write_text(text, encoding="utf-8")
                got, out, _ = self.reds(self.dir / name)
                self.assertEqual((got, bool(out)), (code, True))
                self.assertEqual(out[-1].startswith("RED: no test ran"), name in ("e.log", "f.xml"), out)
                self.assertEqual(out[-1].startswith("RED: cannot tell, look at "), name in ("d.log", "g.log"), out)

    def test_a_log_is_green_only_when_all_in_it_is(self):
        """Each row but the last ones once ended 0. The words shown say why it is red."""
        unit, bad = "..\nRan 5 tests in 0.001s\n\n", "\nFAILED t.py::x - assert 0\n1 failed, 1 passed in 0.10s\n"
        began = "=== test session starts ===\n"
        node = "✔ a (0.5ms)\nℹ tests 2\nℹ suites 0\nℹ pass 1\nℹ fail 0\nℹ cancelled 0\nℹ skipped 1\nℹ todo 0\nℹ duration_ms 9.1\n"
        for name, text, code, said in (
                ("no rows", "2 failed, 3 passed in 0.06s\n", 1, "2 failed, 3 passed"),
                ("stopped", "!!!! KeyboardInterrupt !!!!\n3 passed in 0.52s\n", 1, "RED: @: KeyboardInterrupt"),
                ("a new word", "3 passed, 2 exploded in 0.52s\n", 1, "RED: @: not known as a pass: 2 exploded"),
                ("a new word alone", "== 2 exploded in 0.52s ==\n", 1, "RED: @: not known as a pass: 2 exploded"),
                ("unexpected", unit + "FAILED (unexpected successes=1)\n", 1, "5 tests: FAILED (unexpected successes=1)"),
                ("a new unittest word", unit + "OK (lost=2)\n", 1, "RED: @: not known as a pass: 2 lost"),
                ("no verdict", unit, 1, "RED: @: not known as a pass: no verdict"),
                ("unittest, then pytest", unit + "OK\n" + bad, 1, "1 failed, 1 passed"),
                ("pytest, then unittest", bad + unit + "OK\n", 1, "1 failed, 1 passed"),
                ("unittest red, then playwright", unit + "FAILED (failures=1)\n\n  2 passed (1.2m)\n", 1, "5 tests: FAILED"),
                ("the second broke off", began + "3 passed in 0.52s\n" + began + "..F\n", 1, "RED: @: a run that began has no end of its own: === test session starts"),
                ("the second broke off, short", "3 passed in 0.52s\n....\n", 1, "RED: @: a run that began has no end of its own: ...."),
                ("the first broke off", "..F\n...\n3 passed in 0.52s\n", 1, "RED: @: more tests ran than the summary after them counts"),
                ("it broke off, then as many are skipped", "..\n..\n2 passed, 2 skipped in 0.52s\n", 1, "RED: @: more tests ran than the summary after them counts"),
                ("an s too many", "s\n..\n2 passed in 0.52s\n", 1, "RED: @: more tests ran than the summary after them counts"),
                ("files skipped whole", "..\n2 passed, 2 skipped in 0.52s\n", 0, reds.LIMIT),
                ("node broke off, then as many are skipped", "✔ a (0.5ms)\n" + node, 1, "RED: @: more tests ran than the summary after them counts"),
                ("node, one skipped", node, 0, reds.LIMIT),
                ("TAP, one skipped", "TAP version 13\nok 1 - a\nok 2 - b # SKIP\n" + node.split("\n", 1)[1].replace("ℹ", "#"), 0,
                 reds.LIMIT),
                ("one of two ran nothing", "3 passed in 0.52s\nno tests ran in 0.01s\n", 1, "RED: no test ran in"),
                ("vitest beside it", "3 passed in 0.52s\n      Tests  1 failed | 3 passed (4)\n", 1, "Tests 1 failed | 3 passed (4)"),
                ("another tool beside it", "3 passed in 0.52s\nTests:       1 failed, 3 total\n", 1, "RED: cannot tell, look at @: Tests:"),
                ("another tool alone", "all is well\n", 1, "RED: cannot tell, look at @: no test result in it"),
                ("all skipped", "ss\nRan 2 tests in 0.1s\n\nOK (skipped=2)\n", 1, "RED: no test ran in"),
                ("interrupted", "  1 interrupted\n    e2e/b.spec.ts:3:1 › b\n  2 did not run\n  5 passed (1.2m)\n", 1, "1 interrupted, 2 did not run"),
                ("outside", "  5 passed (1.2m)\n  1 error was not a part of any test, see above for details\n", 1, "1 errors outside a test"),
                ("a new playwright word", "  3 exploded\n  5 passed (1.2m)\n", 1, "RED: @: not known as a pass: 3 exploded"),
                ("playwright cut off", "Running 8 tests using 2 workers\n\n  5 passed (1.2m)\n", 1, "RED: @: 3 of 8 tests are in no summary"),
                ("only begun", "Running 8 tests using 2 workers\n", 1, "RED: @: 8 of 8 tests are in no summary"),
                ("two green", unit + "OK (skipped=2, expected failures=1)\n\n=== 3 passed, 1 xfailed, 2 warnings in 75.20s (0:01:15) ===\n", 0, "3 passed"),
                ("some skipped", "s.\nRan 1 test in 0.1s\n\nOK (skipped=1)\n", 0, "1 tests: OK (skipped=1)"),
                ("words of a program", "12 files copied in 0.3s\n3 passed in 0.52s\n", 0, "3 passed")):
            with self.subTest(name):
                self.log.write_text(text, encoding="utf-8")
                got, out, _ = self.reds(self.log)
                self.assertEqual(got, code, out)
                self.assertIn(said.replace("@", str(self.log)), "\n".join(out))

    def test_each_run_in_a_log_needs_its_own_good_end(self):
        """Every kind that is read: whole it is green, cut off or red it is red, alone and beside a green run on either side."""
        short, framed = "...\n3 passed in 0.52s\n", "=== test session starts ===\na.py ...\n=== 3 passed in 0.52s ===\n"
        verbose = "test_a (t.A.test_a) ... ok\ntest_b (t.A.test_b) ... skipped 'w'\n"
        node = "✔ one (0.5ms)\n{}ℹ tests 2\nℹ suites 0\nℹ pass {}\nℹ fail {}\nℹ cancelled 0\nℹ skipped 0\nℹ todo 0\nℹ duration_ms 90.9\n"
        vitest = " RUN  v5.1.0 /p\n\n{} Test Files  {} (1)\n      Tests  {} (3)\n{}   Start at  05:16:35\n   Duration  511ms\n"
        play = "Running 2 tests using 1 worker\n\n  ✓  1 a.spec.js:2:1 › one (2ms)\n"
        vi_red = vitest.format(" FAIL  a.test.js > bad\n", "1 failed", "1 failed | 2 passed", "")
        green = {
            "pytest -q": short, "pytest": framed, "unittest": "..\nRan 2 tests in 0.1s\n\nOK\n",
            "unittest -v": verbose + "\nRan 2 tests in 0.1s\n\nOK (skipped=1)\n",
            "node": node.format("✔ two (0.5ms)\n", 2, 0), 
            "node's TAP": "TAP version 13\nok 1 - one\nok 2 - two\n" + node.format("", 2, 0).replace("ℹ", "#").split("\n", 1)[1],
            "vitest": vitest.format("", "1 passed", "2 passed | 1 skipped", ""), "playwright": play + "\n  2 passed (1.2m)\n"}
        red = {
            "pytest -q, cut": ".\n", "pytest, cut": framed[:40], "pytest -v": "t/a.py::test_a FAILED   [ 50%]\n",
            "pytest, broken inside": "..\nINTERNALERROR> Traceback (most recent call last):\nINTERNALERROR> RuntimeError: boom\n\n2 passed in 0.04s\n",
            "unittest, cut": ".s\n", "unittest -v, cut": verbose + "test_c (t.A.test_c) ... ",
            "unittest -v, cut at a red": verbose + "test_c (t.A.test_c) ... FAIL\ntest_d (t.A.test_d) ... ",
            "node, cut": "✔ one (0.5ms)\n", "node, red": node.format("✖ two (0.5ms)\n", 1, 1), "node, cut in its counts": node.format("", 2, 0)[:44],
            "node, stopped": node.format("", 1, 0).replace("cancelled 0", "cancelled 1"), "node, one lost": node.format("", 1, 0),
            "node's TAP, cut": "TAP version 13\nok 1 - one\n", "node's dots": "..\n",
            "vitest, cut": " RUN  v5.1.0 /p\n\n ✓ a.test.js (2 tests) 5ms\n", "vitest, red": vi_red,
            "vitest, an error outside": vitest.format("", "1 passed", "3 passed", "     Errors  1 error\n"),
            "vitest, one lost": vitest.format("", "1 passed", "2 passed", ""), "vitest, cut in its counts": vitest.format("", "1 passed", "3 passed", "")[:62],
            "vitest, a new word": vitest.format("", "1 passed", "2 passed | 1 exploded", ""),
            "playwright, nothing to run": "Error: No tests found.\nMake sure that ...\n", "a crash": ".Fatal Python error: Aborted\n",
            "playwright, cut": play, "playwright, red": play + "\n  1 failed\n  1 passed (1.2m)\n"}
        for name, text in (*green.items(), *red.items()):
            for how, whole in (("alone", text), *((f"{side} {kind}", one) for kind, by in green.items() for side, one in (
                    ("before", f"{text}\n{by}"), ("after", f"{by}\n{text}")))):
                with self.subTest(f"{name}, {how}"):
                    self.log.write_text(whole, encoding="utf-8")
                    got, out, _ = self.reds(self.log)
                    self.assertEqual(got, int(name in red), out)
        self.log.write_text(short + red["node, red"].encode("utf-8").decode("cp437"), encoding="utf-8")  # as an old console pipes it
        self.assertEqual(self.reds(self.log)[1], [f"{self.log}: 3 passed", f"{self.log}: 2 tests: 1 pass, 1 fail", "  ✖ two (0.5ms)"])
        self.log.write_text(short + vi_red, encoding="utf-8")
        self.assertEqual(self.reds(self.log)[1], [f"{self.log}: 3 passed", f"{self.log}: Tests 1 failed | 2 passed (3)",
                                                  "  FAIL a.test.js > bad"])

    def test_a_junit_report_says_more_than_its_tests(self):
        green = '<testcase name="a"/>'
        for name, text, code, said in (
                ("outside a test", f"<testsuite>{green}<error message='no server'/></testsuite>", 1, "<error> no server"),
                ("a count no test has", f"<testsuite failures='2'>{green}</testsuite>", 1, "a suite counts 2 failed"),
                ("a new word", "<testsuite><testcase name='a'><exploded/></testcase></testsuite>", 1, "<exploded>"),
                ("a retry", "<testsuite><testcase name='a'><flakyFailure/><system-out/></testcase></testsuite>", 0, "1 passed")):
            with self.subTest(name):
                report = self.dir / "unit.xml"
                report.write_text(text, encoding="utf-8")
                got, out, _ = self.reds(report)
                self.assertEqual(got, code, out)
                self.assertIn(said, "\n".join(out))

    def test_why_names_the_line_of_the_first_and_a_log_in_utf_16_is_read(self):
        self.assertIn("    the first one's line: codeLook.spec.ts:21", self.reds(self.log, "--why")[1])
        self.log.write_text("2 failed, 3 passed in 0.06s\n", encoding="utf-16")
        self.assertEqual(self.reds(self.log)[1], [f"{self.log}: 2 failed, 3 passed"])

    def test_a_missing_log_or_a_bad_known_file_exits_2(self):
        code, out, err = self.reds(self.dir / "e2e.lgo")
        self.assertEqual((code, out), (2, []))
        self.assertIn("e2e.log", err)
        for text, said in (("{", "is not valid JSON"), ("[]", "no list `reds`"), ('{"reds": 1}', "no list `reds`")):
            with self.subTest(text):
                self.known.write_text(text, encoding="utf-8")
                code, _, err = self.reds(self.log)
                self.assertEqual(code, 2)
                self.assertIn(said, err)
        self.known.unlink()
        self.assertEqual(self.reds(self.log)[0], 2)
        self.assertIn("unrecognized arguments: --nope", self.reds(self.log, "--nope")[2])


class Why(Base):
    """A pytest run's reds, a row each; `--why`: the first one's E and file:line lines."""

    def rows(self, lines, every=False, first=False):
        return why.pytest_rows(lines, every, first)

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
                self.assertEqual(why.reds(["..", line, "1 failed in 0.01s"]), [red])

    def test_a_reason_is_cut_and_more_than_15_reds_are_counted(self):
        rows = self.rows([f"FAILED t.py::test_{n} - " + "x" * 300 for n in range(17)])
        self.assertEqual(rows[0], "  FAILED t.py::test_0 - " + texts.clip("x" * 300, texts.ERROR_CHARS))
        self.assertEqual((len(rows), rows[-1]), (why.IDS_SHOWN + 1, "  +2 more (--all)"))

    def test_why_gives_the_first_reds_lines_then_counts_the_others(self):
        self.assertEqual(self.rows(TWO, first=True), [
            "  FAILED tests/test_a.py::test_one - assert 1 == 2", "    E       assert 1 == 2",
            "    tests/test_a.py:6: AssertionError", "  +1 more reds"])
        self.assertEqual(self.rows(TWO, every=True, first=True)[3:],
                         ["  FAILED tests/test_a.py::test_two[a b] - assert 'a b' == 'c'"])

    def test_why_cuts_the_block_and_each_line(self):
        many = TWO[:3] + [f"E       line {n} " + "y" * 300 for n in range(40)] + TWO[3:]
        kind, block = why.block(many)
        self.assertEqual((kind, len(block)), ("FAILED", why.WHY_LINES))
        rows = self.rows(many, first=True)
        self.assertEqual((len(rows), rows[1]), (why.WHY_LINES + 2, "    " + texts.clip(block[0])))

    def test_why_takes_the_section_that_stands_first_and_its_red(self):
        errors = ["=" * 30 + " ERRORS " + "=" * 30, HEAD + " ERROR at setup of test_three " + HEAD,
                  ">       raise RuntimeError('setup broke')", "E       RuntimeError: setup broke",
                  "tests/test_a.py:16: RuntimeError"]
        lines = TWO[:1] + errors + TWO[1:-1] + ["ERROR tests/test_a.py::test_three - RuntimeError: setup broke", "2 failed"]
        self.assertEqual(self.rows(lines, first=True), [
            "  ERROR tests/test_a.py::test_three - RuntimeError: setup broke", "    E       RuntimeError: setup broke",
            "    tests/test_a.py:16: RuntimeError", "  +2 more reds"])

    def test_the_reason_is_the_error_of_the_test_itself(self):
        trace, quoted = "Traceback (most recent call last):", ['  File "q.py", line 9, in old', "KeyError: 'quoted'"]
        real = [trace, '  File "t.py", line 6, in test_a']
        for name, lines, want in (
                ("quoted", [*real, "AssertionError: 1 != 2 : it", "said:", trace, *quoted], "AssertionError: 1 != 2 : it"),
                ("chained", [trace, *quoted, "During handling of the above exception, another exception occurred:", *real,
                             "ValueError: last"], "ValueError: last"),
                ("not imported", ["ImportError: Failed to import test module: t", *real, "ModuleNotFoundError: No module"],
                 "ModuleNotFoundError: No module"),
                ("group", ["  + Exception Group Traceback (most recent call last):", '  |   File "t.py", line 6, in test_a',
                           "  |     raise g", "  | ExceptionGroup: many (1 sub-exception)", "  +-+------- 1 -------",
                           "    | ValueError: a"], "ExceptionGroup: many (1 sub-exception)")):
            with self.subTest(name):
                self.assertEqual(why.unit_reds(["ERROR: test_a (t.T.test_a)", *lines, "Ran 1 test in 0.1s"])[0][2], want)
        self.assertEqual(why.unit_rows(["UNEXPECTED SUCCESS: test_a (t.T.test_a)"], False, False),
                         [f"  UNEXPECTED SUCCESS t.T.test_a - {why.UNEXPECTED}"])

    def test_no_red_adds_nothing_and_a_saved_run_is_read(self):
        self.assertEqual(self.rows(["..", "3 passed in 0.01s"], first=True), [])
        self.assertEqual(why.block(["3 passed in 0.01s"]), ("", []))
        self.assertEqual(why.reds(["ERROR    app:test_a.py:4 db down - retry"]), [])  # a red's captured log
        log = self.dir / "run.log"
        unit = ["FAIL: test_a (t.T.test_a)", "-" * 70, "Traceback (most recent call last):", '  File "t.py", line 6, in test_a',
                "AssertionError: 1 != 2", "-" * 70, "Ran 1 test in 0.001s", "FAILED (failures=1)"]
        for lines, args, code, out in (
                (TWO, [], 1, [f"{log}: 2 failed", "  FAILED tests/test_a.py::test_one - assert 1 == 2",
                              "  FAILED tests/test_a.py::test_two[a b] - assert 'a b' == 'c'"]),
                (TWO, ["--why"], 1, [f"{log}: 2 failed", *self.rows(TWO, first=True)]),
                (["3 passed in 0.01s"], [], 0, [f"{log}: 3 passed", reds.LIMIT]),
                (unit, [], 1, [f"{log}: 1 tests: FAILED (failures=1)", "  FAIL t.T.test_a - AssertionError: 1 != 2"]),
                (unit[:5], [], 1, [f"{log}: no summary line, so the run may have broken off",
                                   "  FAIL t.T.test_a - AssertionError: 1 != 2"])):
            with self.subTest(out[0]):
                log.write_text("\n".join(lines) + "\n", encoding="utf-8")
                self.assertEqual(run("test", "--log", log, *args), (code, out, ""))


def pytest_runs():
    """`samples/pytest_subtests.txt`'s runs by case: real pytest 9 output with subtests."""
    text = (Path(__file__).parent / "samples" / "pytest_subtests.txt").read_text(encoding="utf-8")
    found = re.findall(r"^#### (\w+) exit (\d)\n(.*?)(?=^#### |\Z)", text, re.M | re.S)
    return {case: subprocess.CompletedProcess([], int(code), body, "") for case, code, body in found}


class Subtests(unittest.TestCase):
    """A pytest run with subtests ends `..., 3 subtests passed in 0.01s`, which `<n> <word>` missed, so the run was an
    ERROR row with no red named; a failed unittest subTest is only a `SUBFAILED(i=1) <id>` line."""

    def test_a_run_with_subtests_gives_its_counts_and_each_red_by_its_id(self):
        got, a = pytest_runs(), "  SUBFAILED(i=1) test_sub.py::Failed::test_one_subtest_fails - AssertionError: 1 != 0"
        for name, ran, rows in (
                ("passed", 2, ["pytest t 2 passed, 3 deselected, 3 subtests passed"]),
                ("failed", 2, ["pytest t 1 failed, 1 passed, 4 deselected, 1 subtests passed", a]),
                ("mixed", 7, ["pytest t 4 failed, 3 passed, 5 subtests passed", a,
                              "  FAILED test_sub.py::test_plain_red - assert 1 == 2",
                              "  SUBFAILED[half] (i=1) test_sub.py::test_fixture_subtests - assert 1 == 0",
                              "  FAILED test_sub.py::test_fixture_subtests - contains 1 failed subtest"])):
            with self.subTest(name):
                self.assertEqual(runs.run_rows("pytest t", got[name], {"--pytest"}, 0),
                                 (rows, ran, None if name == "passed" else runs.RED))
        self.assertEqual(runs.run_rows("pytest t", got["mixed"], {"--pytest", "--why"}, 0)[0][1:], [
            a, "    E               AssertionError: 1 != 0", "    test_sub.py:15: AssertionError", "  +3 more reds"])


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
        self.assertEqual([p.name for p in bt.iterdir() if p.is_dir()], [f"{os.getpid()}-2"])  # the green run's is gone
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")  # the red run's hides itself
        # only `TMPDIR` is the run's: a Git bash a test starts keeps the user's `TEMP` for `/tmp`
        with mock.patch.dict(os.environ, {"TEMP": "u-temp", "TMP": "u-tmp", "TMPDIR": "u-tmpdir"}):
            env = runs.run_env(self.repo / "api", bt / "r")
        self.assertEqual((env["TEMP"], env["TMP"], env["TMPDIR"]), ("u-temp", "u-tmp", str(bt / "r")))
        self.assertEqual(env["PYTHONPATH"].split(os.pathsep)[0], str(self.repo / "api" / "src"))
        code, out, _ = self.run_test("test_b.py", "test_a.py")
        self.assertEqual((code, out[-1]), (1, "unittest tests/test_a.py 1 tests: OK"))  # a green one after it forgets no red

    def test_a_run_that_did_not_end_is_red_whatever_it_said(self):
        commit(self.repo, {"api/tests/test_skipped.py": QUIT, "api/tests/test_late.py": QUIT_LATE})
        for name in ("tests/test_skipped.py", "tests/test_late.py"):  # the name `skipped` once made it green
            with self.subTest(name):
                code, out, _ = self.run_test("tests/test_a.py", name)
                self.assertEqual((code, len(out)), (1, 3))
                self.assertTrue(out[2].startswith(f"unittest {name} ERROR (exit 0, it broke off): "), out)
        self.assertFalse([p for p in (self.repo / ".bt").iterdir() if p.suffix == ".end"])

    def test_an_end_that_does_not_fit_the_summary_is_red_with_its_words(self):
        ok = "Ran 2 tests in 0.1s\n\nOK\n"
        for code, err, whole, state, said in (
                (0, ok, 0, None, "x 2 tests: OK"), (3, ok, 0, runs.RED, "x ERROR (exit 3, after `2 tests: OK`): OK"),
                (1, ok, 0, runs.RED, "  exit 1, though its summary names no red: OK"),
                (0, "", 0, runs.RED, "x ERROR (exit 0, it gave no summary): no output"),
                (0, ok, None, runs.RED, "x ERROR (exit 0, it broke off): OK"),
                (0, "Ran 2 tests in 0.1s\n\nOK (lost=1)\n", 0, runs.RED, "  not known as a pass: 1 lost"),
                (0, "Ran 0 tests in 0.1s\n\nOK\n" + ok, 0, None, "x 2 tests: OK"),  # the first is a run that a test started
                (0, "Ran 0 tests in 0.1s\n\nOK\n", 0, runs.EMPTY, "x 0 tests: NO TESTS RAN")):
            with self.subTest(said):
                rows, _, got = runs.run_rows("x", subprocess.CompletedProcess([], code, "", err), set(), whole)
                self.assertEqual((rows[-1], got), (said, state))

    def test_a_path_whose_tests_are_all_skipped_is_no_red_beside_a_green_one(self):
        whole, top = case(["self.skipTest('no')"]), "import unittest\nraise unittest.SkipTest('no')\n"
        for name, text in (("in the test", whole), ("at the top of the file", top)):
            with self.subTest(name):
                commit(self.repo, {"api/tests/test_s.py": text}, name)
                self.assertEqual(self.run_test("tests/test_s.py")[0], 1)  # alone no test ran at all
                self.assertEqual(self.run_test("tests/test_a.py", "tests/test_s.py")[0], 0)

    def test_a_skipped_part_is_no_skipped_test(self):
        part = case(["for i in range(3):", "    with self.subTest(i=i):", "        if i:", "            self.skipTest('no')"])
        one = part.replace("if i:", "if i == 2:")
        other = ("\n\nclass B(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n        raise unittest.SkipTest('no')"
                 "\n\n    def test_b(self):\n        pass\n")
        for name, text, code in (("two parts", part, 0), ("one part", one, 0), ("a class beside it", case(["pass"]) + other, 0),
                                 ("whole", case(["self.skipTest('no')"]), 1),
                                 ("whole, and a class", case(["self.skipTest('no')"]) + other, 1)):
            with self.subTest(name):
                commit(self.repo, {"api/tests/test_s.py": text}, name)
                got, out, _ = self.run_test("tests/test_s.py")
                self.assertEqual(got, code, out)
                self.assertEqual(out[-1] == "RED: no test ran, each one was skipped", bool(code), out)

    def test_a_folders_tests_that_unittest_passes_over_are_named(self):
        commit(self.repo, {"api/tests/deep/test_c.py": GREEN, "api/tests/pack/__init__.py": "", "api/tests/pack/test_d.py": GREEN})
        (self.repo / "api/tests/test_b.py").unlink()
        code, out, _ = self.run_test("tests")
        self.assertEqual((code, out[1]), (0, "unittest tests 2 tests: OK"))
        self.assertTrue(out[2].startswith("  not run: deep/test_c.py (unittest enters only"), out)

    def test_a_relative_python_starts(self):
        with folder(self.repo.parent):  # the run starts deeper, so there the same path leads elsewhere
            try:
                rel = os.path.relpath(sys.executable)
            except ValueError:
                self.skipTest("the Python is on another drive")
            self.assertEqual(self.run_test("--python", rel, "tests/test_a.py")[0], 0)

    def test_a_case_runs_alone_and_why_shows_its_frame(self):
        code, out, _ = self.run_test("tests/test_b.py:test_red", "--why")
        self.assertEqual(out[:2], ["ran: tests/test_b.py::test_red", "unittest tests/test_b.py::test_red 1 tests: "
                                   "FAILED (failures=1)"])
        self.assertTrue(out[3].strip().startswith('File "') and "test_b.py" in out[3], out)
        self.assertEqual(out[-1].strip(), "AssertionError: 1 != 2")
        self.assertEqual(self.run_test("tests/test_b.py::B::test_fine")[:2],
                         (0, ["ran: tests/test_b.py::B::test_fine", "unittest tests/test_b.py::B::test_fine 1 tests: OK"]))

    def test_it_ends_red_when_no_test_ran(self):
        off = GREEN.replace("    def", "    @unittest.skip('off')\n    def")
        commit(self.repo, {"api/tests/test_off.py": off, "api/tests/test_empty.py": "", "none/x.txt": ""})
        empty = "unittest tests/test_empty.py 0 tests: NO TESTS RAN"
        for argv, said, last in (
                (["tests/test_empty.py"], empty, "RED: no test ran in unittest tests/test_empty.py"),
                (["tests/test_a.py", "tests/test_empty.py"], empty, "RED: no test ran in unittest tests/test_empty.py"),
                (["tests/test_a.py::nope"], "unittest tests/test_a.py::nope 0 tests: NO TESTS RAN",
                 "RED: no test ran in unittest tests/test_a.py::nope"),
                (["tests/test_off.py"], "unittest tests/test_off.py 1 tests: OK (skipped=1)", "RED: no test ran, each one was skipped")):
            with self.subTest(argv=argv):
                code, out, _ = self.run_test(*argv)
                self.assertEqual((code, out[-1]), (1, last))
                self.assertIn(said, out)
        self.assertEqual(self.run_test("tests/test_a.py", "tests/test_off.py")[0], 0)  # one ran, the other says so itself
        code, out, _ = run("test", "--repo", self.repo, "--in", "none")
        self.assertEqual((code, out[0]), (1, "ran: (no path: the runner's own discovery)"))

    def test_pytest_gets_every_arg_and_a_temp_folder_of_its_own(self):
        fake = self.dir / "fake" / "pytest"
        fake.mkdir(parents=True)
        (fake / "__main__.py").write_text(PYTEST, encoding="utf-8")
        with mock.patch.dict(os.environ, {"PYTHONPATH": str(fake.parent)}):
            code, out, _ = self.run_test("--pytest", "test_b.py", "-k", "test_a.py")
            argv = (self.repo / "api" / "argv.txt").read_text(encoding="utf-8")
            none = self.run_test("--pytest", "test_a.py", "-k", "test_none")
        self.assertEqual(code, 1)
        self.assertEqual(out[:3], ["ran: tests/test_b.py", "pytest tests/test_b.py -k test_a.py 1 failed, 1 passed",
                                   "  FAILED tests/test_b.py::test_red - assert 1 == 2"])
        self.assertIn(f"--basetemp {self.repo / '.bt' / f'{os.getpid()}-1'}", argv)
        self.assertEqual((none[0], none[1][-1]), (1, "RED: no test ran in pytest tests/test_a.py -k test_none"))
        commit(self.repo, {"api/tests/test_empty.py": "", "api/tests/test_later.py": ""})
        with mock.patch.dict(os.environ, {"PYTHONPATH": str(fake.parent)}):
            for argv, code, last in (
                    (["test_a.py", "test_empty.py"], 1, "RED: no test ran in tests/test_empty.py"),
                    (["-s", "test_a.py", "test_empty.py"], 1, "RED: no test ran in tests/test_empty.py"),  # to unittest it has a value
                    (["test_a.py", "test_later.py"], 0, "pytest tests/test_a.py tests/test_later.py 1 passed"),  # skipped whole
                    (["test_a.py", "-k", "quit"], 1, "pytest tests/test_a.py -k quit ERROR (exit 0, it broke off): 1 passed in 0.12s"),
                    (["test_a.py", "-k", "odd"], 1, "  not known as a pass: 1 exploded"),
                    (["test_a.py", "-k", "stop"], 1, "  exit 2, though its summary names no red: KeyboardInterrupt"),
                    (["test_a.py", "-k", "limit"], 1, "  exit 1, though its summary names no red: coverage is under its limit"),
                    (["test_a.py"], 0, "pytest tests/test_a.py 1 passed")):
                with self.subTest(argv=argv):
                    got, out, _ = self.run_test("--pytest", *argv)
                    self.assertEqual((got, out[-1]), (code, last))

    def test_pytest_missing_exits_2_with_the_fix(self):
        gone = self.dir / "gone" / "pytest"
        gone.mkdir(parents=True)
        (gone / "__init__.py").write_text("raise ImportError('no pytest here')\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"PYTHONPATH": str(gone.parent)}):
            code, out, err = self.run_test("--pytest", "test_b.py")
        self.assertEqual((code, out), (2, []))
        self.assertRegex(err, r"fix: name one that has it: --python <exe>; or drop --pytest .*ask the owner first: `.*-m pip install pytest`")

    def test_bad_input_exits_2(self):
        for argv, said in ((["tests/test_c.py"], "no such test path: tests/test_c.py; nearest: tests/test_"),
                           (["--python", "nope"], "no python: nope"), (["--in"], "--in needs a value")):
            with self.subTest(argv=argv):
                code, out, err = run("test", "--repo", self.repo, "--in", "api", *argv)
                self.assertEqual((code, out), (2, []))
                self.assertIn(said, err)


def reads(text):
    """A green unittest file whose source holds `text`, as a test that reads a file by its path holds it."""
    return f"import unittest\n\nPATH = {text!r}\n\n\nclass A(unittest.TestCase):\n    def test_green(self):\n        pass\n"


class Named(Base):
    """A changed file that is no test runs the tests that name it: a job reworded a text, and the test that reads it by
    path and imports nothing stayed unrun until all tests ran."""
    TEXT = "skills/k/templates/team/dot-opencode/agents/coordinator.md"

    def setUp(self):
        super().setUp()
        commit(self.repo, {self.TEXT: "act on it\n", "skills/k/templates/solo/dot-opencode/agents/coordinator.md": "",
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
        self.assertEqual(run("test", "tools/run_test.py", "--repo", self.repo), (0, [
            "ran: tools/tests/test_run.py",  # `*_test.py` outside a tests folder is a tool
            "added tools/tests/test_run.py: it imports run_test (touched tools/run_test.py)",
            "unittest tools/tests/test_run.py 1 tests: OK"], ""))

    def test_a_text_change_runs_the_test_that_reads_that_text(self):
        first = "skills/k/scripts/tests/test_first.py"
        self.assertEqual(run("test", self.TEXT, "--repo", self.repo), (0, [
            f"ran: {first}", f"added {first}: it names agents/coordinator.md (touched {self.TEXT})",
            f"unittest {first} 1 tests: OK"], ""))

    def test_a_name_too_common_matches_on_its_path_and_a_file_no_test_names_is_red(self):
        self.assertEqual(run("test", "docs/README.md", "--repo", self.repo), (0, [
            "ran: tests/test_docs.py",  # `tests/test_names.py` names README.md, held by 5 files: not this one's test
            "added tests/test_docs.py: it names docs/README.md (touched docs/README.md)",
            "unittest tests/test_docs.py 1 tests: OK"], ""))
        (self.repo / "tests/test_names.py").unlink()  # deleted, still tracked: read as empty, no traceback
        code, out, _ = run("test", "docs/only.md", "--repo", self.repo)
        self.assertEqual((code, out[:2]), (1, ["ran: (no test names a touched file)", "touched docs/only.md: no test names only.md"]))
        self.assertTrue(out[2].startswith("RED: no test ran."))
        code, out, _ = run("test", "docs/only.md", "tests/test_docs.py", "--repo", self.repo)
        self.assertEqual((code, out[-1]), (1, "RED: no test names docs/only.md, so nothing was run for it"))
        (self.repo / "tests/test_new.py").write_text(reads("docs/only.md"), encoding="utf-8")  # just written, no commit yet
        self.assertEqual(run("test", "docs/only.md", "--repo", self.repo)[:1], (0,))


class Args(unittest.TestCase):
    def test_paths_from_the_tree_the_folder_or_bare_map_to_the_folder(self):
        with mock.patch.object(Path, "exists", lambda p: p.as_posix().endswith(("run/tests/x.py", "run/tests"))):
            tests = ["tests/x.py", "tests/y_test.py"]
            for arg, want in (("api/tests/x.py", "tests/x.py"), ("./tests/x.py", "tests/x.py"),
                              ("x.py", "tests/x.py"), ("x.py:case", "tests/x.py::case"),
                              ("tests/x.py::A::b", "tests/x.py::A::b"), ("tests", "tests"), ("z.py", "z.py")):
                with self.subTest(arg):
                    self.assertEqual(picks.test_path(arg, Path("/run"), "api", tests), want)

    def test_an_option_value_is_not_a_path(self):
        args = ["x.py", "-k", "test_a.py", "--tb=short", "-x", "y.py"]
        self.assertEqual(picks.path_at(args), [0, 5])
        self.assertEqual(picks.ran(args), "ran: x.py y.py")
        self.assertEqual(picks.ran(["-x"]), "ran: (no path: the runner's own discovery)")
        self.assertEqual(picks.choosing(["x.py", "-k", "a", "--junitxml", "r.xml", "-kb", "--ignore=c", "-x", "-n", "4"]),
                         ["-k", "a", "-kb", "--ignore=c"])  # a report it writes is left alone

    def test_split_takes_the_commands_own_options_out(self):
        self.assertEqual(picks.split(["--in", "api", "x.py", "--why", "-k", "a", "--python=py", "--pytest"]),
                         ({"repo": None, "inside": "api", "python": "py"}, {"--why", "--pytest"}, ["x.py", "-k", "a"]))


class Paths(Base):
    """In a project whose own folder has a space and a dash, a file with a space or a dash in its path is one real path.
    Without `-z` git quotes a name that is not plain ASCII, so it was no file of the project."""
    NAME = "a project — x"

    def test_a_spaced_or_dashed_path_comes_back_whole(self):
        names = ["docs/How it works/a note.md", "docs/a — b.md", "tests/test_a b.py", "tests/test_a — b.py"]
        commit(self.repo, {name: "one\n" for name in names})
        self.assertLessEqual({*names, "docs", "docs/How it works"}, set(texts.searched(self.repo)))
        for name in names[2:]:
            with self.subTest(name):  # a bare name finds the one test file that ends in it; unittest cannot import
                code, out, _ = run("test", Path(name).name, "--repo", self.repo)  # a module of such a name, so none ran
                self.assertEqual((code, out[0]), (1, f"ran: {name}"))
        for name in names[:2]:
            with self.subTest(name):
                self.assertEqual(run("who", "one", "--in", name, "--flat", "--repo", self.repo)[1], [f"{name}:1: one"])
                self.assertEqual(run("grep", "one", name, "--repo", self.repo)[1], [f"{name}:1:one"])


if __name__ == "__main__":
    unittest.main()
