"""tools/work/cause.py `report_try`, `try_in`: the ship's default `--try` is the Try of the batch's report.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cause  # noqa: E402


class Try(unittest.TestCase):
    def test_report_try_forms(self):
        for report, want in [
            ("## x\n**Try it:** open /board, drag a card\n", "open /board, drag a card"),
            ("## x\n**Try it**\n\n- open /board\n- drag\n", "open /board"),
            ("## Try it\n```\nnpm run dev\n```\n", "`npm run dev`"),
            ("- **Try:** the new filter\n", "the new filter"),
            ("## Try on the board\nclick Save\n", "click Save"),
            ("## x\n**What changed** a\n**Trying** b\n", ""),
            ("**Try it**\n", ""),
            ("", ""),
        ]:
            with self.subTest(report=report[:30]):
                self.assertEqual(cause.report_try(report), want)

    def test_try_in_takes_the_first_report_with_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i, text in (("a", "## a\nno try here\n"), ("b", "**Try it:** click b\n")):
                (Path(tmp) / ".work" / i).mkdir(parents=True)
                (Path(tmp) / ".work" / i / "report.md").write_text(text, encoding="utf-8")
            self.assertEqual(cause.try_in("a, b", Path(tmp)), "click b")
            self.assertEqual(cause.try_in("a", Path(tmp)), "")
            self.assertEqual(cause.try_in("none", Path(tmp)), "")


if __name__ == "__main__":
    unittest.main()
