"""The tables of the docs, by their headers: this kit's shapes and an older project's; and the links that name nothing."""
import unittest

from vault import parse as vp
from vault.text import dangling, ids

KIT_BACKLOG = ("# Backlog\n\n| # | Batch | What | Status | Waits on | Same files as | Spec |\n|---|---|---|---|---|---|---|\n"
               "| 1 | `alpha` The first | builds a thing | ready | `beta` | everything | `docs/specs/alpha.md` |\n"
               "| 2 | `beta` | the second | needs grooming | nothing | - | - |\n")
OLD_BACKLOG = ("# Backlog\n\n| # | Batch | Area | Status | Waits for | Spec |\n|---|---|---|---|---|---|\n"
               "| 1 | `alpha` The first | ui | ready | `beta` | `docs/specs/alpha.md` |\n")
KIT_DECISIONS = ("# Decisions\n\n| # | Decision | Why | Where |\n|---|---|---|---|\n| 1 | Use X | it is fast | `src/x` |\n"
                 "| " + "DNEW" + "-alpha | Use Y | later | `src/y` |\n| NEW | Use W | later | - |\n")  # a lane's two tokens
OLD_DECISIONS = ("# Decisions\n\n## Data\n\n| # | Decision | Binds |\n|---|---|---|\n| 4 | Use X | `alpha` |\n"
                 "| 5 | Use Y |\n")  # an older row with no `Binds` cell: binds nothing
KIT_QUESTIONS = ("# Questions\n\n## Open questions (the choice taken until they answer)\n\n"
                 "| Question | Choice taken | Where to change it | Asked by |\n|---|---|---|---|\n"
                 "| Which port? | 8080 | `src/main.py` | lane alpha |\n\n## Known red and flaky tests, per machine\n\n"
                 "| Test | Machine | State (red / flaky: passes alone 3 of 3) | Since | Owner batch |\n|---|---|---|---|---|\n"
                 "| `test_a` | laptop | flaky | 2026-01-02 | `beta` |\n")
OLD_QUESTIONS = ("# Q\n\n## Known red tests\n\n| Test | What happens | Status |\n|---|---|---|\n| `t` | fails | red |\n\n"
                 "## Follow-ups\n\n- **Tidy it** (review): do it\n\n## Small questions and the choices taken\n\n"
                 "- **Port?** (lane x): 8080\n")


class Ids(unittest.TestCase):
    ROADMAP = ("# Roadmap\n\n## 1. Engine\n\n| Mark | Batch | What | Try |\n|---|---|---|---|\n"
               "| ✅ | `B04-sign-in-form` | a form | sign in |\n| 🧹 | `QA` `alpha` | a check | - |\n")

    def test_roadmap_reads_an_uppercase_id_only_when_a_batch_has_it(self):
        # (the batch ids known from BACKLOG and the specs, the rows read, the misses)
        cases = [({"B04-sign-in-form", "alpha"}, ["alpha", "B04-sign-in-form"], 0),
                 ({"alpha"}, ["alpha"], 1), (set(), ["alpha"], 1)]
        for known, want, misses in cases:
            with self.subTest(known=sorted(known)):
                miss = []
                rows = vp.themes(self.ROADMAP, miss.append, known)
                self.assertEqual((sorted(rows), len(miss)), (sorted(want), misses))

    def test_a_row_of_the_wrong_cell_count_is_a_miss(self):
        # (cells, the row): read as a miss, never a crash, even when its ids are known
        cases = [(1, "| ✅ |"), (2, "| ✅ | `B04-sign-in-form` |"), (5, "| ✅ | `B04-sign-in-form` | a | b | c |")]
        for count, row in cases:
            with self.subTest(cells=count):
                miss = []
                rows = vp.themes(self.ROADMAP.split("| ✅")[0] + row + "\n", miss.append, {"B04-sign-in-form"})
                self.assertEqual((rows, miss), ({}, [f"ROADMAP row: {row}"]))

    def test_a_backticked_word_gate_stays_a_wait(self):
        # (status, the label): `QA` names no batch, so the row waits for it; ids stay lowercase-only
        cases = [("ready after `QA`", "2 Planned, waits"), ("ready after `alpha`", "3 Planned, can start"),
                 ("ready", "3 Planned, can start")]
        for status, want in cases:
            with self.subTest(status):
                got = vp.label("beta", {"status_text": status, "waits_text": ""}, None, set(), set())
                self.assertEqual(got[0], want)
        self.assertEqual(ids("`QA` `B04-sign-in-form` `alpha`"), ["alpha"])


class Backlog(unittest.TestCase):
    def test_both_shapes_read_by_the_header(self):
        miss = []
        kit, old = vp.backlog(KIT_BACKLOG, miss.append), vp.backlog(OLD_BACKLOG, miss.append)
        self.assertEqual(miss, [])
        self.assertEqual({k: kit["alpha"][k] for k in ("order", "title", "area", "what", "status_text", "waits_text")},
                         {"order": 1, "title": "The first", "area": "", "what": "builds a thing", "status_text": "ready",
                          "waits_text": "`beta`"})
        self.assertEqual(list(kit), ["alpha", "beta"])
        self.assertEqual({k: old["alpha"][k] for k in ("area", "what", "waits_text")}, {"area": "ui", "what": "", "waits_text": "`beta`"})

    def test_a_row_off_its_header_is_a_miss(self):
        for text in (KIT_BACKLOG + "| 3 | `gamma` | short |\n", KIT_BACKLOG + "| x | `gamma` | a | b | c | d | e |\n",
                     KIT_BACKLOG + "| 3 | no id | a | b | c | d | e |\n", "| 3 | `gamma` | ui | ready | - | - |\n"):
            miss = []
            got = vp.backlog(text, miss.append)
            self.assertEqual((len(miss), "gamma" in got), (1, False), text[-40:])
            self.assertTrue(miss[0].startswith("BACKLOG row: "), miss)


class Decisions(unittest.TestCase):
    def test_both_shapes_read_by_the_header(self):
        miss = []
        kit, old = vp.decisions(KIT_DECISIONS, miss.append), vp.decisions(OLD_DECISIONS, miss.append)
        self.assertEqual(miss, [])
        self.assertEqual([(d["n"], d["text"], d["binds"], d["more"]) for d in kit],
                         [(1, "Use X", "", [("Why", "it is fast"), ("Where", "`src/x`")])])
        self.assertEqual([(d["n"], d["text"], d["binds"], d["more"], d["area"]) for d in old],
                         [(4, "Use X", "`alpha`", [], "Data"), (5, "Use Y", "", [], "Data")])

    def test_a_row_with_no_number_or_off_its_header_is_a_miss(self):
        for doc, row, want in ((KIT_DECISIONS, "| two | Use Z | - | - |", "DECISIONS row: | two | Use Z | - | - |"),
                               (KIT_DECISIONS, "| NEW | Use Z | - | - | stray |",
                                "docs/DECISIONS.md:8: 5 cells, the header has 4"),
                               (OLD_DECISIONS, "| 6 | Use Z | `alpha` | stray |",
                                "docs/DECISIONS.md:9: 4 cells, the header has 3")):  # more cells: a miss; fewer: none
            miss = []
            vp.decisions(doc + row + "\n", miss.append)
            self.assertEqual(miss, [want])


class Questions(unittest.TestCase):
    def test_the_kits_two_tables(self):
        miss = []
        got = vp.questions(KIT_QUESTIONS, miss.append)
        self.assertEqual(miss, [])
        self.assertEqual([(e["kind"], e["text"], e["by"]) for e in got],
                         [("choice", "Which port? · 8080 · `src/main.py` · lane alpha", "lane alpha"),
                          ("red", "`test_a` · laptop · flaky · 2026-01-02 · `beta`", "")])

    def test_the_older_sections(self):
        miss = []
        got = vp.questions(OLD_QUESTIONS, miss.append)
        self.assertEqual(miss, [])
        self.assertEqual([e["kind"] for e in got], ["red", "follow-up", "choice"])

    def test_a_missing_section_of_the_shape_in_use_is_a_miss(self):
        miss = []
        vp.questions(OLD_QUESTIONS.split("## Follow-ups")[0], miss.append)
        self.assertEqual(miss, ["QUESTIONS: no section 'Follow-ups'", "QUESTIONS: no section 'Small questions and the choices taken'"])
        miss = []
        vp.questions("# Q\n", miss.append)
        self.assertEqual(len(miss), 1)
        self.assertIn("Open questions", miss[0])


class PlainView(unittest.TestCase):
    def test_a_roadmap_without_one_has_no_features_and_no_miss(self):
        miss = []
        self.assertEqual(vp.plain_view("# Roadmap\n\n## 1. Tour\n\n| | Batch | What you get | Try |\n", [], miss.append), [])
        self.assertEqual(miss, [])

    def test_its_heading_without_its_table_is_a_miss(self):
        miss = []
        vp.plain_view("# Roadmap\n\n## The plain view\n\nText.\n", [], miss.append)
        self.assertEqual(miss, ["ROADMAP: no plain view table"])


class Links(unittest.TestCase):
    def test_a_note_a_heading_a_view_and_now_resolve_the_rest_dangle(self):
        out = {"a/One.md": b"# One\n\n## Part two: more\n", "Views.base": b"views:\n  - type: table\n    name: Open\n",
               "b.md": ("[[One]] [[a/One]] [[a/One.md]] [[One#Part two: more]] [[one|shown]] [[Views.base#Open]] "
                        "![[Now]]\n[[Ghost]] [[One#No such part]] [[Views.base#Closed]]\n"
                        "`[[in code]]`\n```\n[[in a fence]]\n```\n").encode("utf-8")}
        self.assertEqual(dangling(out), ["b.md: [[Ghost]]", "b.md: [[One#No such part]]", "b.md: [[Views.base#Closed]]"])
