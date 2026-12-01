import importlib.util
import sys
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("find", Path(__file__).resolve().parents[1] / "find.py")
find = importlib.util.module_from_spec(SPEC)
sys.modules["find"] = find
SPEC.loader.exec_module(find)


class Order(unittest.TestCase):
    def test_the_working_docs_rank_before_the_rest_and_done_specs_last(self):
        ranked = ["docs/workflow/x.md", "docs/specs/done/a.md", "docs/HANDOVER.md", "docs/MERGES.md",
                  "docs/DECISIONS.md", "docs/specs/a.md", "docs/notes.md", "docs/reports/r.md"]
        self.assertEqual(sorted(ranked, key=find.group),
                         ["docs/specs/a.md", "docs/DECISIONS.md", "docs/MERGES.md", "docs/HANDOVER.md", "docs/notes.md",
                          "docs/workflow/x.md", "docs/specs/done/a.md", "docs/reports/r.md"])


if __name__ == "__main__":
    unittest.main()
