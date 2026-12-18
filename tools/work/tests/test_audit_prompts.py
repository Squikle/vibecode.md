"""audit_prompts.py: coord-audit's checks of the messages (spawn prompts, a brief's closing line, the owner asked by
number). `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audit_prompts as ap  # noqa: E402

LONG = "word " * 400


class Messages(unittest.TestCase):
    def test_prompt_checks(self):
        for text, over, how in [("Go build row 1. Follow the brief.", 0, False), (LONG, 1.0, False),
                                ("Fix `src/a.ts:12` now.", 0, False),  # a file:line is an input path
                                ("```\nnpm test\n```", 0, True)]:
            with self.subTest(text=text[:20]):
                a, b = ap.check_prompts([{"id": "s", "tag": "L1", "text": text}])
                self.assertEqual((a["value"], a["trip"], b["trip"]), (over, False, how))  # a length is counted, never
                self.assertNotIn("cap", a["guard"])  # tripped: the owner's word on depth beats a kit cap

    def test_brief_line(self):
        for agent, text, trip, value in [
            ("builder", 'Build row 1. Reply: last line `Brief: ok` or `Brief: limited by "<line>"`.', False, "0/1"),
            ("builder", "Build row 1. Reply: READY FOR REVIEW.", True, "1/1"),
            ("reviewer", "Review 316.", True, "1/1"),
            ("helper", "Which files use crumbScale?", False, "0/0"),  # every spawn but a `helper`'s
        ]:
            with self.subTest(agent=agent, text=text[:20]):
                f = ap.check_briefs([{"id": "s", "tag": "L1", "agent": agent, "text": text}])
                self.assertEqual((f["trip"], f["value"]), (trip, value))
                self.assertTrue(not trip or f"{agent} L1" in f["evidence"])

    def test_the_owner_asked_by_number(self):
        for text, trip in [
            ("Row 317 is done; next is 318.", True),
            ("Which way for finding 3?", True),
            ("Item 2 or item 4?", True),
            ("Rules 4 and 5 are in.", True),
            ('row 317: "Save all" greys out after a save.', False),  # quoted words of the screen
            ("row 317: “Save all” greys out.", False),
            ("row 317 `audit-two` is done.", True),  # an id in backticks is no screen words
            ("The save button greys out.", False),
            ("3 rows merged.", False),
            # bare ids and slugs
            ("133 ui-states needs a phone.", True),
            ("306 needs you to pick.", True),
            ("Wait until 321's shell probes land.", True),
            ("Merging 288, 313 and the lane next.", True),
            ("Next: `lane-row-plain`.", True),
            # counts, times, shas, paths, numbers in backticks and a pin's tag are no ids
            ("191 files: 169 scripts (447 lines), 842 tests in 200 ms; **169** (115 of them Python).", False),
            ("26 of the 312 past reports; on 226 real answers; the other 171 are product work; only 321 check it.",
             False),
            ("Merged `934fc4615` at 22:55; `gate.py:737-745`, ci_fold.py:143, docs/specs/317.md and [pin-133] wait.",
             False),
            ("~560–590 lines, ~3,800 minutes, 4,098 tests, 204 runs, docs 107/0, `ses_dc` as `top#high`.", False),
            ("The 400-line cap; 128 GB at 144 Hz, 900 px wide, 120 s; `aria-pressed` and `data-kind` set.", False),
        ]:
            with self.subTest(text=text[:30]):
                f = ap.check_owner([{"id": "s", "text": text}])
                self.assertEqual((f["trip"], f["value"]), (trip, int(trip)))
                self.assertTrue(not trip or text[:20] in f["evidence"])


if __name__ == "__main__":
    unittest.main()
