"""guard-debt.py: both shapes of the coordinator's lessons, the guard classes with a fake `exists`, the ranking, the
sweep's log line and `--check`, and one run on a scratch repository.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import kit_tree

_spec = importlib.util.spec_from_file_location("guard_debt", kit_tree.WORK / "guard-debt.py")
gd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gd)
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

# The checkpoint's `## Rules`, never the live file: `.work/` is one machine's.
LESSONS = """# Coordinator, now

## Start
- read the handover. guard: none of this counts

## Rules
- Wait for the machine lock before a browser run. guard: to-do, a lane-brief line
- Before naming a worktree, look it up. guard: fixed-by `ci_hold` for gate parts
- Pass the serial flag. guard: `test_serial_arm_counts`
- A compaction re-reads the max id. guard: brief line
  Two restarts killed shells, so a line under a rule joins it.
- Lanes read briefs; repeats rule 1. guard: `gate.py` detaches | guard: owed, status prints queued
- A block state guessed twice. guard: fixed-by no-such-row
- Order words go to the backlog.
- Rule 4 again, measured. guard: candidate: a check in roles.py

## State
- not a rule. guard: `test_serial_arm_counts`
"""
BLOCKS = """## 1. 2026-11-01 a guarded one
- Rule: x.
- Guard: `test_x` enforces it.
## 2. none yet
- Rule: y; same as lesson 1.
## 3. 2026-11-03 owed
- Guard: owed, a check
"""
FAKE = {
    ("fixed-by", "ci_hold"): "tools/ci/ci_hold.py",
    ("fixed-by", "gate-smart-fair"): "merge eaae6985f",
    ("test", "test_serial_arm_counts"): "test_serial_arm_counts",
    ("test", "test_x"): "test_x",
    ("file", "gate.py"): "tools/ci/gate.py",
    ("file", "roles.py"): "tools/work/roles.py",
}
NO_TEST = {k: v for k, v in FAKE.items() if k[0] != "test"}
NO_HOLD = {k: v for k, v in FAKE.items() if k[1] != "ci_hold"}


def fake(table=FAKE):
    return lambda kind, name: table.get((kind, name))


def line_of(text, start):
    return next(i for i, line in enumerate(text.splitlines(), 1) if line.startswith(start))


def rows(text=LESSONS, table=FAKE):
    return gd.classify_all(gd.parse(text), fake(table))


SWEPT = gd.log_line(rows(), "", [], "2026-12-01 09:00") + "\n"


class GuardDebt(unittest.TestCase):
    def test_rules_bullets_are_lessons_numbered_by_place_with_their_lines(self):
        got = gd.parse(LESSONS)
        self.assertEqual([x["n"] for x in got], [str(n) for n in range(1, 9)])   # Start and State are no lessons
        self.assertEqual(got[3]["line"], line_of(LESSONS, "- A compaction"))
        self.assertIn("Two restarts", got[3]["text"])
        self.assertEqual(got[4]["guard"], "`gate.py` detaches | guard: owed, status prints queued")
        self.assertIsNone(got[6]["guard"])

    def test_numbered_blocks_win_and_a_file_of_neither_shape_is_none(self):
        got = gd.parse(BLOCKS + LESSONS)
        self.assertEqual([(x["n"], x["date"], x["guard"]) for x in got[:3]],
                         [("1", "2026-11-01", "`test_x` enforces it."), ("2", "-", None), ("3", "2026-11-03", "owed, a check")])
        self.assertEqual([r["cls"] for r in gd.classify_all(gd.parse(BLOCKS), fake())], ["code", "none", "to-do"])
        self.assertIsNone(gd.parse("# Coordinator, now\n\n## Start\n- read x\n"))
        got = gd.parse("# Lessons\n\n## L4. [merge] the register's\n- Guard: owed, a check\n")  # lessons.py
        self.assertEqual([(x["n"], x["guard"]) for x in got], [("4", "owed, a check")])

    def test_a_guard_is_classed_by_its_text_and_what_exists(self):
        for guard, table, want in [
            (None, FAKE, ("none", [], [])),
            ("none", FAKE, ("none", [], [])),
            ("`test_serial_arm_counts` line", FAKE, ("code", [], [])),
            ("`test_serial_arm_counts`", {}, ("prose", [], [])),
            ("`gate.py` detaches", FAKE, ("code", [], [])),
            ("`docs/workflow/coordinator.md` line", {("file", "docs/workflow/coordinator.md"): "x"}, ("prose", [], [])),
            ("fixed-by lane-kit", {("fixed-by", "lane-kit"): "docs/specs/done/lane-kit.md"},
             ("code", [("lane-kit", "docs/specs/done/lane-kit.md")], [])),             # by a done spec
            ("fixed-by `ci_hold` for gate parts", FAKE, ("code", [("ci_hold", "tools/ci/ci_hold.py")], [])),
            ("fixed-by gate-smart-fair", FAKE, ("code", [], [])),                     # a merge: no file to rename to
            ("fixed-by no-such-row.", FAKE, ("prose", [], ["no-such-row"])),
            ("`gate.py` detaches | guard: to-do: status prints queued", FAKE, ("to-do", [], [])),  # code beside to-do
            ("owed: a base-export check", FAKE, ("to-do", [], [])),
            ("debt for coord-audit", FAKE, ("to-do", [], [])),
            ("candidate: a check in roles.py", FAKE, ("to-do", [], [])),
            ("brief line for builders", FAKE, ("prose", [], [])),
        ]:
            with self.subTest(guard=guard):
                self.assertEqual(gd.classify(guard, fake(table)), want)

    def test_the_report_counts_ranks_and_names_renames_and_misses(self):
        out = gd.report(rows(), "")
        self.assertEqual(out[0], "GUARD-DEBT code=2 prose=2 to-do=3 none=1 debt=6")
        self.assertEqual(out[1], "NEW lessons 1..8: 8, debt=6")
        ranked = gd.rank(rows())
        self.assertEqual([(r["n"], r["repeats"]) for r in ranked],                  # rule 1 and rule 4 named later
                         [("4", 1), ("1", 1), ("8", 0), ("7", 0), ("6", 0), ("5", 0)])
        at = line_of(LESSONS, "- Before naming")
        self.assertIn(f"RENAME lesson 2 line {at}: fixed-by ci_hold -> fixed-by tools/ci/ci_hold.py", out)
        self.assertIn("UNRESOLVED fixed-by no-such-row (lesson 6)", out)

    def test_the_sweep_line_holds_upto_the_counts_the_taken_rows_and_the_debt_set(self):
        line = gd.log_line(rows(), "", ["5:row-a"], "2026-12-01 09:00")
        self.assertEqual(line, "- 2026-12-01 09:00 SWEEP upto=8 code=2 prose=2 to-do=3 none=1 debt=6 old - -> - "
                               "took=5:row-a debt-of=1,4-8")
        self.assertIn(" old 6 -> 6 took=- ", gd.log_line(rows(), line + "\n", [], "2026-12-02 09:00"))
        with self.assertRaisesRegex(ValueError, "lesson 3"):
            gd.log_line(rows(), "", ["3:row-b"], "2026-12-01 09:00")                  # a code lesson is no debt

    def test_check_holds_the_logged_set_and_names_a_lesson_that_rose(self):
        upto = "- 2026-12-01 09:00 SWEEP upto={} code=1 prose=0 to-do=1 none=0 debt=1 old - -> - took=- debt-of=1\n"
        for log, table, code, named in [
            ("", FAKE, 0, None),                                     # no sweep logged yet
            (SWEPT, FAKE, 0, None),                                  # the set's debt equal
            (SWEPT.replace("debt=6", "debt=9"), FAKE, 0, None),      # lower
            (SWEPT, NO_TEST, 1, "3"),                                # higher: named
            (upto.format(2), NO_HOLD, 1, "2"),
            (upto.format(1), NO_HOLD, 0, None),                      # past upto: not held
        ]:
            with self.subTest(log=log[:40], named=named):
                got, lines = gd.check(rows(table=table), log)
                self.assertEqual(got, code, lines)
                self.assertEqual(named is not None, any(x.startswith(f"ROSE {named} ") for x in lines), lines)

    def test_a_rule_added_after_upto_never_turns_check_red_and_shows_as_new(self):
        later = rows(LESSONS.replace("\n\n## State", "\n- A new one. guard: to-do x\n\n## State"))
        self.assertEqual(gd.check(later, SWEPT)[0], 0)
        self.assertEqual(gd.report(later, SWEPT)[1], "NEW lessons 9..9: 1, debt=1")

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = gd.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_a_run_on_a_repository_resolves_tests_and_files_logs_and_checks(self):
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        root = tmp / "proj"
        (root / "tools").mkdir(parents=True)
        (root / "tools" / "probe.py").write_text("def test_real_one():\n    pass\n", encoding="utf-8")
        env = {**os.environ, **GIT_ENV}
        for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "start"]):
            subprocess.run(["git", "-c", "core.autocrlf=false", "-C", str(root), *cmd], check=True, env=env)
        lessons = tmp / "coordinator-now.md"
        lessons.write_text("## Rules\n- a. guard: `test_real_one`\n- b. guard: `test_fake_one`\n"
                           "- c. guard: fixed-by probe\n", encoding="utf-8")
        log = tmp / "log" / "guard-debt.md"
        base = ("--root", str(root), "--lessons", str(lessons), "--log-file", str(log))
        code, out, _ = self.run_main(*base)
        self.assertEqual(code, 0)
        self.assertIn("GUARD-DEBT code=2 prose=1 to-do=0 none=0 debt=1", out)
        self.assertIn("RENAME lesson 3 line 4: fixed-by probe -> fixed-by tools/probe.py", out)
        code, out, _ = self.run_main(*base, "--log")
        self.assertEqual((code, log.read_text(encoding="utf-8").startswith("# Guard debt")), (0, True))
        self.assertIn("SWEEP upto=3 ", out)
        self.assertEqual(self.run_main(*base, "--check")[:2], (0, "CHECK ok: upto=3 debt 1 -> 1\n"))
        lessons.write_text("# no lessons here\n", encoding="utf-8")
        code, _, err = self.run_main(*base)
        self.assertEqual((code, "no `## N.` lesson blocks" in err), (2, True))
        lessons.unlink()
        code, _, err = self.run_main(*base)
        self.assertEqual((code, str(lessons) in err), (2, True))


if __name__ == "__main__":
    unittest.main()
