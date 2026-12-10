"""lane-start.py: a lane starts only after the pass that groomed its row is planned.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import importlib.util
import io
import shutil
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("lane_start", WORK / "lane-start.py")
ls = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ls)

BOTH = "# pass\n**ROWS:** 16 `main-guard`, 17 `audit-two`\n\n**PLANNED:** 17 `audit-two` (light)\n"
ROWS = "# pass\n**ROWS:** 16 `main-guard`, 17 `audit-two`\n\nNot `PLANNED` yet.\n"
NONE = "# pass\n**ROWS:** 16 `main-guard`\n\n**PLANNED:** 16 `main-guard`\n"
# names the id in prose and in a table only: no listing; a row number alone is none either
PROSE = ("# pass\nThe pilot `audit-two` and 12's verdict.\n\n| 17 | `audit-two` | light |\n"
         "**ROWS:** 90 `other`\n**PLANNED:** 17 .\n")
CASES = [(*c, "audit-two") for c in [
    ({"2026-12-01-a": BOTH}, 0, "START"),
    ({"2026-12-01-a": ROWS}, 1, "WAIT: pass 2026-12-01-a has no PLANNED"),
    ({"2026-12-01-a": NONE}, 0, "START: no pass lists audit-two"),
    ({}, 0, "START: no pass lists audit-two"),
    # the newest pass names it in prose only: the older pass that lists it answers
    ({"2026-12-01-flow-2": ROWS, "2026-12-01-flow-10": PROSE}, 1, "WAIT: pass 2026-12-01-flow-2 has no PLANNED"),
    ({"2026-12-01-flow-10": PROSE}, 0, "START: no pass lists audit-two"),
    # the newest by name, its end number as a number: -10 is newer than -9
    ({"2026-12-01-flow-9": ROWS, "2026-12-01-flow-10": BOTH}, 0, "START"),
    ({"2026-12-01-flow-9": BOTH, "2026-12-01-flow-10": ROWS}, 1, "WAIT: pass 2026-12-01-flow-10 has no PLANNED"),
    ({"2026-12-01-flow": BOTH, "2026-12-01-flow-2": ROWS}, 1, "WAIT: pass 2026-12-01-flow-2 has no PLANNED"),
]] + [  # a row number typed for the slug: the number before its slug on the line; `7` is not `17`
    ({"2026-12-01-a": ROWS}, 1, "WAIT: pass 2026-12-01-a has no PLANNED", "17"),
    ({"2026-12-01-a": BOTH}, 0, "START", "17"),
    ({"2026-12-01-a": BOTH}, 0, "START: no pass lists 7", "7"),
    ({"2026-12-01-a": PROSE}, 0, "START: no pass lists 17", "17"),
]


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ls.main(argv)
    return code, out.getvalue().strip(), err.getvalue().strip()


class LaneStart(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_lane_start(self):
        for n, (passes, code, out, rid) in enumerate(CASES):
            with self.subTest(n=n, rid=rid, out=out):
                plan = self.tmp / str(n)
                (plan / "no-pass-file").mkdir(parents=True)
                for name, text in passes.items():
                    (plan / name).mkdir()
                    (plan / name / "pass.md").write_text(text, encoding="utf-8")
                got, printed, _ = run([rid, "--plan", str(plan)])
                self.assertEqual(got, code)
                self.assertTrue(printed.startswith(out), printed)
                self.assertTrue(code or out != "START" or "2026-12-01-" in printed)  # a START names its pass

    def test_a_plan_folder_that_is_not_there_refuses_with_the_fix(self):
        code, printed, err = run(["audit-two", "--plan", str(self.tmp / "nowhere")])
        self.assertEqual((code, printed), (2, ""))
        self.assertIn("the main tree's .work/plan", err)


if __name__ == "__main__":
    unittest.main()
