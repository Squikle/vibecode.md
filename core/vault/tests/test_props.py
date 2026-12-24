"""What a batch's note knows from git and the docs: its cause, the areas and files its merge touched, its report."""
import unittest

from vault.props import area_map, areas_of, cause_refs, linker, report_head

ARCH = ("# Architecture\n\n## Layout\n\n| Path | What lives there |\n|---|---|\n| `src/ui/` | the screens |\n"
        "| `tools/` | the scripts |\n| `src/ui/board.ts` | the board |\n")
API = "# Api\n\n| Part | Where | Runs |\n|---|---|---|\n| Routes | `api/routes.py` | it |\n"


class Unit(unittest.TestCase):
    def test_a_cause_names_its_refs_in_order_and_unknown_stays_unknown(self):
        self.assertEqual(cause_refs('`alpha`, `docs/QUESTIONS.md#4`, Owner 2026-11-21: "make it so"; `alpha`'),
                         ["`alpha`", "`docs/QUESTIONS.md#4`", "Owner 2026-11-21"])
        self.assertEqual(cause_refs("Sam, 2026-11-24 19:4x: .. a word"), ["Sam 2026-11-24"])   # any name, a clock
        self.assertEqual(cause_refs("unknown (searched: commits, `docs/QUESTIONS.md`)"), ["unknown"])
        self.assertEqual(cause_refs(None), [])

    def test_a_changed_file_is_in_the_area_whose_code_map_row_matches_it_longest(self):
        amap = area_map({"docs/ARCHITECTURE.md": ARCH, "docs/architecture/api.md": API,
                         "docs/HANDOVER.md": "| Path | x |\n|---|---|\n| `nope/` | no |\n"})
        files = ["src/ui/board.ts", "src/ui/menu.ts", "tools/a.py", "api/routes.py", "README.md"]
        self.assertEqual(areas_of(files, amap), ["[[docs/architecture/api]]", "src/ui/", "src/ui/board.ts", "tools/"])
        both = area_map({"docs/ARCHITECTURE.md": ARCH + "| `api/routes.py` | the routes |\n", "docs/architecture/api.md": API})
        self.assertEqual(areas_of(["api/routes.py"], both), ["[[docs/architecture/api]]"])     # its own map before the big one

    def test_a_cause_links_the_note_that_holds_it(self):
        link = linker({"alpha"}, {"docs/PLAN.md"})
        for ref, want in (("`alpha`", "[[batches/alpha]]"), ("`docs/specs/done/alpha.md`", "[[batches/alpha]]"),
                          ("`docs/PLAN.md#4`", "[[docs/PLAN]]"),
                          ("`docs/specs/none.md`", "`docs/specs/none.md`"), ("Sam 2026-11-24", "Sam 2026-11-24")):
            self.assertEqual(link(ref), want)

    def test_a_report_is_found_by_the_id_that_starts_its_heading(self):
        built = "# Reports\n\n## alphabet soup\n\n## alpha the first\n\nx\n\n## `beta`: done\n"
        texts = {"docs/reports/built.md": built, "docs/reports/archive/old.md": "# Old\n\n## gamma\n"}
        self.assertEqual([report_head(b, texts) for b in ("alpha", "beta", "gamma")],
                         [("docs/reports/built.md", "alpha the first"), ("docs/reports/built.md", "`beta`: done"), None])
