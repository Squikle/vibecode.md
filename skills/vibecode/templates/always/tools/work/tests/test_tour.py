"""tour.py on a scratch tree with an injected clock: the next step, a mark, a skip, the expiry, the note gone.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
NOTE = """tour: done=0 starts=0 first=-
# a note

## 1
when: now
Say one.
{role:a} {role:b}

## 2
when: later
Say two.
{role:c}
"""
ROLES = {"roles": {"a": {"mode": "on", "agent": {"description": "Does A by docs/workflow/a.md"}, "when": "x"},
                   "b": {"mode": "off", "when": "never named"},
                   "c": {"mode": "on", "when": "c's moment, " + "long " * 40}}}


class Tour(unittest.TestCase):
    def setUp(self):
        self.tree = Path(tempfile.mkdtemp())
        (self.tree / "tools/work").mkdir(parents=True)
        (self.tree / ".work").mkdir()
        shutil.copyfile(WORK / "tour.py", self.tree / "tools/work/tour.py")
        (self.tree / "tools/work/roles.json").write_text(json.dumps(ROLES), encoding="utf-8")
        self.note = self.tree / ".work/first-run.md"
        self.note.write_text(NOTE, encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tree, ignore_errors=True)

    def tour(self, *args, now="2026-12-02T10:00"):
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(self.tree / "tools/work/tour.py"), *args,
                               "--now", now], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_a_start_shows_the_step_due_with_its_on_roles_only(self):
        out = self.tour()
        self.assertIn("Say one.", out)
        self.assertIn("- a: Does A\n", out)  # the brief's path is dropped
        self.assertNotIn("- b:", out)  # off: never named
        self.assertNotIn("{role:", out)
        self.assertLessEqual(len(out.rstrip("\n").encode()), 700)
        self.assertTrue(self.note.read_text(encoding="utf-8").startswith("tour: done=0 starts=1 first=2026-12-02T10:00\n"))

    def test_done_marks_and_shows_the_next_then_the_last_deletes(self):
        self.tour()
        out = self.tour("done")
        self.assertIn("Say two.", out)
        self.assertLessEqual(len(next(l for l in out.splitlines() if l.startswith("- c:")).encode()), 100)  # a role line is cut at 100 B
        self.assertIn("done=1", self.note.read_text(encoding="utf-8"))
        self.assertIn("Say two.", self.tour())  # a new or compacted session goes on at the marked step
        self.assertIn("is over (all steps said)", self.tour("done"))
        self.assertFalse(self.note.exists())

    def test_skip_deletes_and_nothing_is_left_to_print(self):
        self.assertIn("is over (skipped)", self.tour("skip"))
        self.assertFalse(self.note.exists())
        for verb in ((), ("done",), ("skip",)):
            with self.subTest(verb=verb):
                self.assertEqual(self.tour(*verb), "")

    def test_it_expires_after_ten_starts_or_fourteen_days(self):
        day1 = "2026-12-02T10:00"
        for case, starts, now, first, kept in (
                ("tenth start shows", 9, day1, day1, day1), ("eleventh expires", 10, day1, day1, None),
                ("day 13 shows", 0, "2026-12-15T09:59", day1, day1), ("day 14 expires", 0, "2026-12-16T10:00", day1, None),
                # 3.10's fromisoformat refused the Z: a first= it could not read would restart the clock
                # tour.py writes first= with no zone, so a Z --now meets a plain first= (round 2 lost this case)
                ("a Z now with a plain first= shows", 0, "2026-12-03T10:00Z", day1, day1),
                ("a Z first= shows", 0, "2026-12-03T10:00Z", day1 + "Z", day1 + "Z"),
                # the 14 days count from this start; a first= left as is would read as age 0 on every start
                ("a garbage first= restarts the clock", 0, "2026-12-20T10:00", "soon", "2026-12-20T10:00")):
            with self.subTest(case=case):
                self.note.write_text(NOTE.replace("starts=0 first=-", f"starts={starts} first={first}"),
                                     encoding="utf-8")
                out = self.tour(now=now)
                self.assertEqual("expired" in out, case.endswith("expires"), out)
                self.assertEqual(self.note.exists(), kept is not None)
                if kept:
                    self.assertIn(f" first={kept}", self.note.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
