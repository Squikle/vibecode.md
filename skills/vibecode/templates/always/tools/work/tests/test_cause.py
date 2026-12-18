"""tools/work/cause.py: a merge's cause (`refs_of`, `cause_in`), the batch's `.work/<id>/` reading (`reports`,
`report_cause`, `row_none`, `handover_rows`) and the ship's default `--try` (`report_try`, `try_in`).
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cause  # noqa: E402


def put(root: Path, rel: str, text: str, at: float | None = None) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    if at is not None:
        os.utime(p, (at, at))
    return p


class Refs(unittest.TestCase):
    CASES = [  # (a --from text, its refs)
        ("`docs/specs/done/x.md`", ["`docs/specs/done/x.md`"]),
        ("`docs/DECISIONS.md#274` and `docs/QUESTIONS.md`", ["`docs/DECISIONS.md#274`", "`docs/QUESTIONS.md`"]),
        ("`fix-it`", ["`fix-it`"]),
        ('Owner 2026-11-24: "do it"', ['Owner 2026-11-24: "do it"']),
        ('Ann, 2026-11-24 19:4x: “yes”', ['Ann, 2026-11-24 19:4x: “yes”']),
        ("`web/e2e/editor.spec.ts:12`", ["`web/e2e/editor.spec.ts:12`"]),
        ("`src/x.test.ts`", ["`src/x.test.ts`"]),
        ("`tests/test_api.py::test_one[a]`", ["`tests/test_api.py::test_one[a]`"]),
        ("`editor.spec.ts`", []),  # a test file with no test named
        ("`tests/test_api.py`", []),
        ("`src/x.ts`", []),
        ("it was needed", []),
        ("Owner said so", []),
        ("", []),
    ]

    def test_each_kind_of_ref_and_each_non_ref(self):
        for text, want in self.CASES:
            with self.subTest(text=text):
                self.assertEqual(cause.refs_of(text), want)

    def test_has_cause_finds_a_from_line_with_a_ref(self):
        for line, want in [("- **From:** `parent-batch`", True), ("From: nothing", False),
                           ('From: Owner 2026-11-24: "yes"', True), ("From: Owner, 2026-11-24 19:40: “yes”", True)]:
            with self.subTest(line=line):
                self.assertEqual(bool(cause.HAS_CAUSE.search(line)), want)


class Work(unittest.TestCase):
    def test_reports_are_last_written_first_then_the_highest_n(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            put(root, ".work/a/report.md", "", 100)
            put(root, ".work/a/report-2.md", "", 200)
            put(root, ".work/a/report-3.md", "", 100)
            put(root, ".work/a/review.md", "", 300)
            self.assertEqual([p.name for p in cause.reports("a", root)], ["report-2.md", "report-3.md", "report.md"])
            self.assertEqual(cause.reports("none", root), [])

    CAUSES = [  # (files under .work/a/, the default cause)
        ({"report.md": "From: `docs/specs/a.md`\n"}, "`docs/specs/a.md`"),
        ({"report.md": "From: `endpoint` only\n"}, "`a` (From: `endpoint` only)"),  # a stray word is no cause
        ({"report.md": "From: `b`\n"}, "`b`"),  # a batch with a .work/ folder
        ({"report.md": "no line\n", "brief.md": "From: `docs/x.md`\n"}, "`docs/x.md`"),
        ({"brief.md": "a coordinator batch\n"}, "`a` (brief .work/a/brief.md)"),
        ({"report.md": "no line\n"}, ""),
        ({}, ""),
    ]

    def test_the_default_cause_is_the_spec_then_the_reports_then_the_brief(self):
        for files, want in self.CAUSES:
            with self.subTest(files=files), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / ".work" / "b").mkdir(parents=True)
                for name, text in files.items():
                    put(root, f".work/a/{name}", text)
                self.assertEqual(cause.cause_in("a", root, root), want)
                put(root, "docs/specs/done/a.md", "# a\n")
                self.assertTrue(cause.cause_in("a", root, root).startswith("`docs/specs/done/a.md`"))

    def test_a_row_with_no_spec_is_its_own_cause(self):  # existing-2-c 5: NO CAUSE on a BACKLOG row with no spec
        for rel, row, want in (("docs/BACKLOG.md", "| 3 | `a` | fix the total | ready |\n", "`a` (its BACKLOG row)"),
                               ("docs/HANDOVER.md", "| `a` | fixed the total |\n", "`a` (its HANDOVER row)"),
                               ("docs/BACKLOG.md", "| 3 | `ab` | other |\n", ""), ("docs/BACKLOG.md", "x `a` y\n", "")):
            with self.subTest(rel=rel, row=row), tempfile.TemporaryDirectory() as tmp:
                put(Path(tmp), rel, "# t\n\n" + row)
                self.assertEqual(cause.cause_in("a", Path(tmp), Path(tmp)), want)

    def test_row_none_reads_the_newest_report_or_the_brief(self):
        for files, want in [({"report.md": "# a\nRow: none\n"}, True), ({"brief.md": "**Row:** `none`\n"}, True),
                            ({"report.md": "# a\n\n\n\n\n\nRow: none\n"}, False), ({}, False)]:
            with self.subTest(files=files), tempfile.TemporaryDirectory() as tmp:
                for name, text in files.items():
                    put(Path(tmp), f".work/a/{name}", text)
                self.assertEqual(cause.row_none("a", Path(tmp)), want)

    ROWS = [  # (a report, the HANDOVER rows of `op` it gives)
        ("| `op` | it built x |\n", ["| `op` | it built x |"]),
        ("| op | bare |\n", ["| op | bare |"]),
        ("```\n| `op` | fenced |\n```\n", []),
        ("HANDOVER row: `| `op` | wrapped |`\n", ["| `op` | wrapped |"]),
        ("- **HANDOVER line:** | `op` | labelled |\n", ["| `op` | labelled |"]),
        ("other: | `op` | prose |\n", []),
        ("| `op-b` | a longer id |\n", []),
        ("## HANDOVER row\n\n38 `op` merged: it built x.\n", ["| `op` | it built x |"]),
        ("## Notes\n\nop: it built x\n", []),
    ]

    def test_handover_rows_of_each_form(self):
        for rep, want in self.ROWS:
            with self.subTest(rep=rep):
                self.assertEqual(cause.handover_rows(rep, "op")[0], want)

    def test_spec_at_asks_the_revs_tree(self):
        class Done:
            def __init__(self, rc):
                self.returncode = rc
        for have, want in [({"main:docs/specs/done/a.md"}, True), ({"main:docs/specs/a.md"}, True), (set(), False)]:
            with self.subTest(have=have):
                self.assertEqual(cause.spec_at("a", "main", lambda *a, check: Done(0 if a[2] in have else 1)), want)


class Try(unittest.TestCase):
    def test_report_try_forms(self):
        for report, want in [
            ("## x\n**Try it:** open /board, drag a card\n", "open /board, drag a card"),
            ("## x\n**Try it**\n\n- open /board\n- drag\n", "open /board; drag"),
            ("## Try it\n\n1. open /board\n\n2. drag\n   it moves\n", "1. open /board 2. drag it moves"),
            ("## Try it\n```\nnpm run dev\n```\n", "`npm run dev`"),
            ("- **Try:** the new filter\n", "the new filter"),
            ("## Try on the board\nclick Save\n", "click Save"),
            ("### Try\nTry: click Save\n", "click Save"),
            ("Try: click Save\n", "click Save"),
            ("## x\n**What changed** a\n**Trying** b\n", ""),
            ("**Try it**\n", ""),
            ("", ""),
        ]:
            with self.subTest(report=report[:30]):
                self.assertEqual(cause.report_try(report), want)

    def test_try_in_takes_the_first_report_with_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            put(root, ".work/a/report.md", "## a\nno try here\n")
            put(root, ".work/b/report.md", "**Try it:** click b\n", 100)
            self.assertEqual(cause.try_in("a, b", root, root), "click b")
            put(root, ".work/b/report-2.md", "**Try it:** click b again\n", 200)  # the newest report wins
            self.assertEqual(cause.try_in("b", root, root), "click b again")
            self.assertEqual(cause.try_in("a", root, root), "")
            self.assertEqual(cause.try_in("none", root, root), "")

    def test_try_in_takes_the_spec_before_the_report(self):
        """The one default Try of `gate.py ship` and merge-log.py: the spec's in the tree, else the report's in main."""
        for name, spec, want in (("an open spec", ("docs/specs/b.md", "**Try:** the spec's"), "the spec's"),
                                 ("a built spec", ("docs/specs/done/b.md", "**Try:** the done one"), "the done one"),
                                 ("a spec's dash", ("docs/specs/b.md", "**Try:** -"), "the report's"),
                                 ("a spec with no Try", ("docs/specs/b.md", "# b"), "the report's"),
                                 ("no spec", None, "the report's")):
            with self.subTest(name), tempfile.TemporaryDirectory() as tree, tempfile.TemporaryDirectory() as main:
                put(Path(main), ".work/b/report.md", "**Try it:** the report's\n")
                if spec:
                    put(Path(tree), spec[0], f"# b\n\n{spec[1]}\n")
                self.assertEqual(cause.try_in("b", Path(tree), Path(main)), want)

    def test_with_the_vault_and_kmap_left_out_the_report_try_holds_and_one_line_names_the_fix(self):
        """`deploy.py --no-vault` once left out the spec reader too: cause.py (so merge-log.py and integrate.py) runs
        without `tools/vault/` and `tools/kmap/`, takes the report's Try and says once how to get the spec's back."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            put(root, "tools/work/cause.py", (Path(cause.__file__)).read_text(encoding="utf-8"))
            put(root, ".work/b/report.md", "**Try it:** the report's\n")
            put(root, "docs/specs/b.md", "# b\n\n**Try:** the spec's\n")
            code = ("import sys; sys.path.insert(0, 'tools/work'); import cause; from pathlib import Path; "
                    "print(cause.try_in('b', Path('.'), Path('.'))); print(cause.try_in('b', Path('.'), Path('.')))")
            r = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", code], cwd=root, capture_output=True,
                               text=True, encoding="utf-8", timeout=60)
            self.assertEqual((r.returncode, r.stdout), (0, "the report's\nthe report's\n"), r.stderr)
            self.assertEqual(len(r.stderr.splitlines()), 1, r.stderr)
            self.assertIn("tools/vault/vault_parse.py", r.stderr)
            self.assertIn("deploy.py", r.stderr)


class TryRefusal(unittest.TestCase):
    CASES = [  # (a report, the start of integrate.py's refusal; "" passes)
        ("**Try it:** run `python3 tools/x.py`\n", "RELATIVE TRY: `python3 tools/x.py`"),
        ("**Try it:** run `npm run dev` then `node web/x.js`\n", "RELATIVE TRY: `node web/x.js`"),
        ("**Try it:** run `python3 tools/x.py` from /home/me/p. Then open it.\n", ""),
        ("## Try it\n\n1. cd ~/p\n2. `python3 tools/x.py`\n", ""),
        ("**Try it:** run `python3 tools/x.py`. It runs from /home/me/p.\n", "RELATIVE TRY"),  # a later sentence
        ("**Try it:** run `python3 /home/me/p/x.py --out a/b`\n", "RELATIVE TRY"),
        ("**Try it:** run `python3 -I /home/me/p/x.py`\n", ""),
        ("**Try it:** open https://example.com/a/b\n", ""),
        ("**Try it:** click Save\n", ""),
        ("no try\n", ""),
    ]

    def test_a_relative_try_and_what_passes(self):
        for report, want in self.CASES:
            with self.subTest(report=report[:50]):
                got = cause.try_refusal(report)
                self.assertTrue(got.startswith(want) and bool(got) == bool(want), got)


PARAM = '''import pytest

@pytest.mark.parametrize("a, b", [
    (1, "x, (y]"),  # a comma, a bracket in a string
    pytest.param(2, "z", id="two"),
    (3, "w"),
])
def test_p(a, b): pass
'''
SUB = '''CASES = [  # (name, want)
    ("one", 1),
    ("two", 2),
]

class T(unittest.TestCase):
    def test_s(self):
        for name, want in CASES:
            with self.subTest(name):
                pass
        for x, y in [(1, 2), (3, 4)]:
            with self.subTest(x):
                pass
        for f in ["a", "b"]:
            print(f)
'''
EACH = '''const ROWS = [[0, 1], [2, 3]]
it.each(ROWS)("rows %i", (a, b) => {})
it.each([[1, 2], [3, 4], [5, 6]])("adds %i", (a, b) => {})
test.each`
  a    | b
  ${1} | ${2}
  ${3} | ${4}
`("doubles $a", ({ a, b }) => {})
'''
NAMED = '''ROWS = [
    (1, "x"),
    (2, "y"),
]

@pytest.mark.parametrize("a, b", ROWS)
def test_n(a, b): pass
'''
CLS = '''class T(unittest.TestCase):
    CASES = [
        ("one", 1),
        ("two", 2),
    ]

    def test_c(self):
        for name, want in self.CASES:
            with self.subTest(name):
                pass
'''


class TableCases(unittest.TestCase):
    """A case dropped from a table is a test gone (kit trial 2026-12-17: a dropped `subTest` row merged)."""
    CASES = [  # (file, before, after, report, what TEST GONE names, or "" for none)
        ("tests/test_p.py", PARAM, PARAM.replace('    (3, "w"),\n', ""), "", "1 table case(s) of tests/test_p.py"),
        ("tests/test_p.py", PARAM, PARAM.replace('(3, "w")', '(3, "v")'), "", ""),  # an edited row stays one
        ("tests/test_p.py", PARAM, PARAM.replace('(3, "w"),', '(3, "w"), (4, "u"),'), "", ""),
        ("tests/test_s.py", SUB, SUB.replace('    ("two", 2),\n', ""), "", "1 table case(s) of tests/test_s.py"),
        ("tests/test_s.py", SUB, SUB.replace("(3, 4)", ""), "", "1 table case(s) of tests/test_s.py"),
        ("tests/test_s.py", SUB, SUB.replace('["a", "b"]', '["a"]'), "", ""),  # a loop with no subTest is no table
        ("tests/test_s.py", SUB, SUB.replace('    ("two", 2),\n', ""), "## Removed tests\n\n- `test_s.py`: the "
         "owner's word\n", ""),
        ("web/e.test.js", EACH, EACH.replace(", [5, 6]", ""), "", "1 table case(s) of web/e.test.js"),
        ("web/e.test.js", EACH, EACH.replace(", [2, 3]", ""), "", "1 table case(s) of web/e.test.js"),
        ("web/e.test.js", EACH, EACH.replace("  ${3} | ${4}\n", ""), "", "1 table case(s) of web/e.test.js"),
        # fixes-5 review: a parametrize NAME (a surviving mutant), a class-attribute table, a longer name in the part
        ("tests/test_n.py", NAMED, NAMED.replace('    (2, "y"),\n', ""), "", "1 table case(s) of tests/test_n.py"),
        ("tests/test_c.py", CLS, CLS.replace('        ("two", 2),\n', ""), "", "1 table case(s) of tests/test_c.py"),
        ("tests/test_s.py", SUB, SUB.replace('    ("two", 2),\n', ""), "## Removed tests\n\n- `test_s.py.bak`: "
         "old\n", "1 table case(s) of tests/test_s.py"),
    ]

    def test_a_case_dropped_from_a_table_is_gone(self):
        for path, before, after, report, want in self.CASES:
            with self.subTest(path=path, want=want, after=after[-60:]):
                got = cause.tests_gone({path: before}, {path: after}, report)
                self.assertEqual(got.startswith("TEST GONE: ") and want in got, bool(want), got)

    def test_a_case_moved_to_another_file_is_no_loss(self):
        moved = '@pytest.mark.parametrize("a, b", [(3, "w")])\ndef test_q(a, b): pass\n'
        for before in ({"tests/test_q.py": ""}, {}):  # a file the base lacks: the branch adds it (a surviving mutant)
            with self.subTest(before=before):
                self.assertEqual(cause.tests_gone({"tests/test_p.py": PARAM, **before},
                                                  {"tests/test_p.py": PARAM.replace('    (3, "w"),\n', ""),
                                                   "tests/test_q.py": moved}, ""), "")


class Placeholder(unittest.TestCase):
    CASES = [  # (a report, `placeholder`'s answer; "" is finished)
        ("## Suites\n- 4 passed\n\nREADY FOR REVIEW a head=2222222\n", ""),
        ("Input placeholder updated.\n\nREADY FOR REVIEW a head=2222222\n", ""),  # a word, no token
        ("## Suites\n- `SUITES_PENDING`\n", "SUITES_PENDING"),
        ("Gate: GATE_PENDING\n", "GATE_PENDING"),
        ("## Suites\nSuites: PLACEHOLDER\n", "PLACEHOLDER"),
        ("## Suites\n\nREADY FOR REVIEW a head=2222222\n", "empty ## Suites"),
        ("## Suites\n\n## Notes\nDone.\n", "empty ## Suites"),
        ("## Suites\n<!-- 4 passed -->\n", "empty ## Suites"),  # a comment is no body
        ("GATE PENDING a head=2222222\n", ""),  # a verdict, no token
        ("## Suites\nTBD\n\n## Notes\nDone.\n", "no test count in ## Suites"),
        ("## Suites\nRan 12 tests in 0.04s\n\nOK\n", ""),
        ("## Suites\n- 4 passed\n\n## Notes\nFlags `SUITES_PENDING` in Suites.\n", ""),  # outside the body
        ("## Suites\n- 4 passed\n\n## Notes\n- **Gate:** GATE_PENDING\n", "GATE_PENDING"),
        ("## Suites\n- 4 passed\n\nGATE_LINE_PLACEHOLDER\n", "GATE_LINE_PLACEHOLDER"),
        ("## Suites\n- 4 passed\n\n## Notes\nGateway: PLACEHOLDER\n", ""),  # no Gate line
    ]

    def test_an_unfinished_report_and_what_passes(self):
        for report, want in self.CASES:
            with self.subTest(report=report[:50]):
                self.assertEqual(cause.placeholder(report), want)


if __name__ == "__main__":
    unittest.main()
