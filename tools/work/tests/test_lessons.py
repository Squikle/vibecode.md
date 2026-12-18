"""`tools/work/lessons.py`: each lesson's id and acts from its three homes, the ones an act reads (`for`), the ids a
prompt's `Lessons:` line names, `add` under the next id, `decline`, and `check`'s untagged and unfiled lines. The gate
rule's cases live in test_role_gate.py. `python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_lessons.py`."""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import lessons  # noqa: E402

REGISTER = """# Lessons

The intro.

## L1. [spawn:designer] Visual work runs on the mid model.
- Guard: owner-word (`roles.py word designer model=p/mid kind=visual`)
- From: the owner, 2026-12-03: "visuals on the mid model"

## L2. [merge pace] A ship gate gets two tries.

## L4. An untagged one.

## Declined
- an old candidate nobody wanted (declined: a one-off)
"""
MISTAKES = """# The coordinator's known mistakes

## Known mistakes
- An untagged first line.
- [spawn] Before a spawn: worth it, the right model.
- [spawn:reviewer answer] Review prompts: a head.
- [lauch] A typo in a tag.
- [a link](x) is no tag.
"""
NOW = """# Coordinator, now

## Rules
- keep going on the parity map (the owner, 12-03)
- [spawn:designer] no designer spawn without a mock-up.

## State
- [spawn] another section's bullet is no rule
"""
LOG = """2026-12-03 10:00 SPAWN ui-fix executor ses_1
2026-12-03 10:01 LESSON visuals go on the mid model, always
2026-12-03 10:02 LESSON Visual work runs on the mid model.
"""


class Lessons(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.work = self.root / ".work"
        for rel, text in (("docs/LESSONS.md", REGISTER), ("docs/workflow/coordinator-mistakes.md", MISTAKES),
                          (".work/coordinator-now.md", NOW), (".work/coordinator-log.md", LOG)):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text, encoding="utf-8")

    def ids(self, act, role=None):
        return [i for i, _t in lessons.of_act(self.root, act, role, self.work)]

    def test_each_act_reads_its_lessons_from_the_three_homes(self):
        for act, role, want in (("spawn", "designer", ["L1", "coordinator#2", "now#2"]),
                                ("spawn", "reviewer", ["coordinator#2", "coordinator#3"]),
                                ("spawn", None, ["L1", "coordinator#2", "coordinator#3", "now#2"]),
                                ("merge", "integrator", ["L2"]), ("pace", None, ["L2"]),
                                ("answer", None, ["coordinator#3"]), ("plan", None, [])):
            with self.subTest(act=act, role=role):
                self.assertEqual(self.ids(act, role), want)
        got = dict(lessons.of_act(self.root, "spawn", "designer", self.work))
        self.assertEqual(got["L1"], "Visual work runs on the mid model. Guard: owner-word (`roles.py word designer "
                                    "model=p/mid kind=visual`)")  # the rule and its guard, never its source
        text = lessons.for_text(self.root, "spawn", "designer", self.work)
        self.assertTrue(text.startswith("lessons for spawn:designer: 3, apply each\n- L1: Visual work"), text)
        self.assertTrue(text.endswith("\nLessons: L1, coordinator#2, now#2"), text)
        self.assertEqual(lessons.for_text(self.root, "plan", None, self.work), "lessons for plan: none\nLessons: none")

    def test_a_prompt_names_the_ids_on_its_lessons_lines(self):
        for prompt, want in (("Lessons: L1, coordinator#2", {"L1", "coordinator#2"}),
                             ("x\n  Lessons: now#2 and L12.\nLessons: L3\n", {"now#2", "L12", "L3"}),
                             ("No line: L1, coordinator#2", set()), ("Lessons: none", set()),
                             ("Lessons: XL1, coordinator#2x, #3", set()), ("", set()), (None, set())):
            with self.subTest(prompt=prompt):
                self.assertEqual(lessons.named(prompt), want)

    def test_add_files_under_the_next_id_before_the_declined(self):
        self.assertEqual(lessons.add(self.root, "  Merges wait for\nthe gate. ", ["merge", "spawn:integrator"],
                                     guard="integrate.py", source="log 2026-12-03 10:01: x", now=0), "L5")
        text = (self.root / "docs/LESSONS.md").read_text(encoding="utf-8")
        block = "## L5. [merge spawn:integrator] Merges wait for the gate.\n- Guard: integrate.py\n- From: log 2026-12-03"
        self.assertIn(block, text)
        self.assertLess(text.index("## L5."), text.index("## Declined"))
        self.assertEqual(self.ids("spawn", "integrator"), ["L5", "coordinator#2"])
        for acts, rule in ((["lauch"], "x"), ([], "x"), (["merge"], " "), (["merge"], "<the rule>")):
            with self.subTest(acts=acts, rule=rule), self.assertRaises(ValueError):
                lessons.add(self.root, rule, acts)
        (self.root / "docs/LESSONS.md").unlink()
        self.assertEqual(lessons.add(self.root, "A first one.", ["answer"]), "L1")
        self.assertTrue((self.root / "docs/LESSONS.md").read_text(encoding="utf-8").startswith(lessons.SEED))

    def test_check_names_the_untagged_and_the_unfiled_until_filed_or_declined(self):
        report = self.work / "b1" / "report.md"
        report.parent.mkdir()
        report.write_text("lesson candidate: check the base before a delta review | guard: a test\n"
                          "lesson candidate: <rule> | guard: <guard>\n"
                          "Lesson candidate: an old candidate nobody wanted\n", encoding="utf-8")
        old = self.work / "b0" / "report.md"
        old.parent.mkdir()
        old.write_text("lesson candidate: a stale one from a month ago\n", encoding="utf-8")
        month = time.time() - (lessons.RECENT_DAYS + 16) * 86400
        os.utime(old, (month, month))
        got = lessons.problems(self.root, self.work)
        self.assertEqual([g.split(": ")[0] for g in got],
                         ["docs/LESSONS.md:11", "docs/workflow/coordinator-mistakes.md:7", ".work/coordinator-log.md:2",
                          ".work/b1/report.md:1"])
        self.assertIn("L4 has (no tag)", got[0])
        self.assertIn("coordinator#4 has lauch: no act of spawn, merge, answer, plan, pace", got[1])
        self.assertIn('lessons.py add "<the rule>" --act <act> --from "log 2026-12-03 10:01: visuals go on', got[2])
        self.assertEqual(lessons.watch(self.root, self.work, time.time()),
                         ["WATCH[lessons-unfiled]: 4 lessons unfiled or untagged: `lessons.py check` names each and "
                          "its add line"])
        lessons.add(self.root, "Visuals go on the mid model, always.", ["spawn:designer"],
                    source="log 2026-12-03 10:01: visuals go on the mid model, always")
        lessons.decline(self.root, "check the base before a delta review | guard: a test", "the brief has it")
        self.assertEqual(len(lessons.problems(self.root, self.work)), 2)

    def test_the_cli_refuses_an_unknown_act_and_check_exits_1(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(lessons, "ROOT", self.root), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            self.assertEqual(lessons.main(["for", "spawn:designer"]), 0)
            self.assertEqual(lessons.main(["for", "deploy"]), 2)
            self.assertEqual(lessons.main(["check"]), 1)
            self.assertEqual(lessons.main(["add", "A rule.", "--act", "nope"]), 2)
            with self.assertRaises(SystemExit):  # argparse: an unknown argument
                lessons.main(["for", "spawn", "--bogus"])
        self.assertIn("Lessons: L1, coordinator#2", out.getvalue())
        self.assertIn("an act is one of spawn, merge, answer, plan, pace", err.getvalue())


if __name__ == "__main__":
    unittest.main()
