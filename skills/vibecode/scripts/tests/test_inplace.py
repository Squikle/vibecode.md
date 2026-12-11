"""The team tests run in the kit's template tree as in a deployed project: each finds its tools through
`kit_tree.WORK` (always's tools beside team's), never its own folder's parent, which in the kit lacks them.
Run: python3 -X utf8 -m unittest discover -s scripts/tests."""
import re
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parents[2] / "templates" / "team" / "tools" / "work" / "tests"
OWN = re.compile(r"__file__\)\.resolve\(\)\.(parents\[|parent\.parent)")  # tools/work as the test's own folder's parent


class InPlace(unittest.TestCase):
    def test_each_team_test_finds_its_tools_through_kit_tree(self):
        files = sorted(TESTS.glob("test_*.py"))
        self.assertGreater(len(files), 20)
        own = [f.name for f in files if OWN.search(f.read_text(encoding="utf-8"))]
        self.assertEqual(own, [], "use `import kit_tree` and `kit_tree.WORK` for the tools folder")


if __name__ == "__main__":
    unittest.main()
