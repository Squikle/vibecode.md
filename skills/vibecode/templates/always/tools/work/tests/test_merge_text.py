"""`tools/work/merge_text.py`: the text a merge rewrites or keeps. Pure, one table per function; `union_rows` runs
`git merge-file`. `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import merge_text as mt  # noqa: E402

T = "DNEW-"
DEC = "| # | Decision |\n|---|---|\n| 1 | one |\n"
BACKLOG = ("| # | Batch | What |\n|---|---|---|\n| 1 | `a` x | p |\n| 2 | `b` y | q |\n| 3 | `c` z | r |\n")
HEAD = ["| # | Batch | What |", "|---|---|---|"]
HANDOVER = ("# Handover\n\n## 1. Built so far\n\n| Batch | What it gave |\n|---|---|\n| `a` | one |\n| `b` | two |\n"
            "| `c` | three |\n\n## 2. Open batches\n")


class Tokens(unittest.TestCase):
    CASES = [  # (DECISIONS text, {token: number})
        (DEC, {}),
        (DEC + f"| {T}lane | first |\n", {f"{T}lane": 2}),
        (DEC + f"| {T}lane | first |\n| {T}lane-2 | second |\n| 4 | main's |\n", {f"{T}lane": 5, f"{T}lane-2": 6}),
        (f"| {T}x | only |\n", {f"{T}x": 1}),
    ]

    def test_each_token_takes_the_next_number_in_the_files_order(self):
        for dec, want in self.CASES:
            with self.subTest(dec=dec):
                self.assertEqual(mt.token_numbers(dec), want)

    def test_numbered_replaces_whole_tokens_only(self):
        nums = {f"{T}lane": 2, f"{T}lane-2": 3}
        for s, want in [(f"per {T}lane.", "per 2."), (f"{T}lane-2 and {T}lane", "3 and 2"),
                        (f"{T}lane-3 stays", f"{T}lane-3 stays"), ("no token", "no token")]:
            with self.subTest(s=s):
                self.assertEqual(mt.numbered(s, nums), want)

    def test_unrowed_names_the_first_token_with_no_row(self):
        dec = DEC + f"| {T}lane | first |\n"
        for texts, want in [({"docs/a.md": f"per {T}lane"}, None),
                            ({"docs/a.md": "plain", "docs/b.md": f"per {T}other"}, (f"{T}other", "docs/b.md")),
                            ({}, None)]:
            with self.subTest(texts=texts):
                self.assertEqual(mt.unrowed(dec, texts), want)

    def test_hand_numbered_names_the_rows_a_branch_numbered_itself(self):
        for head, want in [(DEC + f"| {T}lane | x |\n", []), (DEC + "| 2 | x |\n", ["2"]),
                           (DEC + "| 1 | clash |\n", ["1"])]:
            with self.subTest(head=head):
                self.assertEqual(mt.hand_numbered(DEC, head), want)

    def test_number_folder_rewrites_each_md_and_keeps_its_line_ends(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "sub").mkdir()
            (Path(d) / "sub" / "a.md").write_bytes(f"per {T}lane\r\n".encode())
            (Path(d) / "b.txt").write_bytes(f"per {T}lane\n".encode())
            mt.number_folder(d, {f"{T}lane": 7})
            self.assertEqual((Path(d) / "sub" / "a.md").read_bytes(), b"per 7\r\n")
            self.assertEqual((Path(d) / "b.txt").read_bytes(), f"per {T}lane\n".encode())


class UnionRows(unittest.TestCase):
    CASES = [  # (main's change, the branch's change, the union or None)
        ("| 2 | main's |\n", "| 2 | lane's |\n| 3 | its second |\n",
         "| 1 | one |\n| 2 | main's |\n| 2 | lane's |\n| 3 | its second |\n\nend\n"),
        ("| 1 | one, main's |\n", "| 1 | one, the lane's |\n", None),  # one row changed on both sides
        ("| 2 | main's |\n", "a line, no row\n", None),
        ("| 2 | main's |\n", None, None),  # the branch left it: git merges it clean, nothing to settle
    ]

    def test_a_conflict_of_added_rows_keeps_both_mains_first(self):
        """`dec_union` of (main, base, branch) commits in a scratch repo: git's own three-way merge, then `union_rows`."""
        base = "| 1 | one |\n\nend\n"
        for ours, theirs, want in self.CASES:
            with self.subTest(theirs=theirs), tempfile.TemporaryDirectory() as d:
                git = lambda *a: subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@example.com",
                                                 *a], capture_output=True, text=True, check=True).stdout.strip()
                git("init", "-q")
                revs = []
                for add in (ours, None, theirs):
                    text = base if add is None else (base.replace("| 1 | one |\n", add) if add.startswith("| 1 ")
                                                     else base.replace("\n\nend", "\n" + add.rstrip("\n") + "\n\nend"))
                    Path(d, "docs").mkdir(exist_ok=True)
                    Path(d, mt.DEC).write_bytes(text.encode())
                    git("add", "-A")
                    git("commit", "-q", "--allow-empty", "-m", "x")
                    revs.append(git("rev-parse", "HEAD"))
                self.assertEqual(mt.dec_union(Path(d), *revs), want)

    def test_text_with_no_conflict_is_none(self):
        self.assertIsNone(mt.union_rows("| 1 | one |\n"))


class Backlog(unittest.TestCase):
    def test_renumber_drops_and_counts_each_table_again(self):
        for drop, want in [(set(), ["1 `a`", "2 `b`", "3 `c`"]), ({"b"}, ["1 `a`", "2 `c`"]),
                           ({"a", "c"}, ["1 `b`"])]:
            with self.subTest(drop=drop):
                rows = [l for l in mt.renumber(BACKLOG, drop).split("\n") if l[2:3].isdigit()]
                self.assertEqual([l[2:].split(" |")[0] + " " + l.split("| ")[2].split(" ")[0] for l in rows], want)

    def test_backlog_after_puts_the_branchs_new_rows_back_after_a_conflict(self):
        theirs = BACKLOG + "| 4 | `new` w | s |\n"
        got = mt.backlog_after(BACKLOG, {"a"}, theirs, BACKLOG)
        self.assertIn("| 3 | `new` w | s |", got)
        self.assertNotIn("`a`", got)
        self.assertEqual(mt.backlog_after(BACKLOG, {"a"}), mt.renumber(BACKLOG, {"a"}))

    def test_archived_adds_each_row_once_under_its_day(self):
        rows = ["| 1 | `a` x | p |"]
        top = mt.archived("# Archive\n", rows, "2026-12-09", HEAD)
        self.assertEqual(top, "# Archive\n\n## 2026-12-09\n\n" + "\n".join(HEAD + rows) + "\n")
        self.assertEqual(mt.archived(top, rows, "2026-12-09", HEAD), top)  # a resumed merge
        more = mt.archived(top, ["| 2 | `b` y | q |"], "2026-12-09", HEAD)
        self.assertIn("| 1 | `a` x | p |\n| 2 | `b` y | q |\n", more)

    def test_still_built_names_the_row_or_inbox_line(self):
        spec = "docs/specs/lane.md"
        with tempfile.TemporaryDirectory() as inbox:
            self.assertIsNone(mt.still_built(spec, [("1", "x", "| 1 | `x` | `docs/specs/x.md` |")], inbox))
            self.assertEqual(mt.still_built(spec, [("2", "lane-b", f"| 2 | `lane-b` | `{spec}` |")], inbox),
                             "BACKLOG #2 `lane-b`")
            Path(inbox, "product.md").write_text(f"# Inbox\n\n- part b of `{spec}`\n", encoding="utf-8")
            self.assertEqual(mt.still_built(spec, [], inbox), ".work/inbox/product.md:3")


class Report(unittest.TestCase):
    CASES = [  # (report, its part)
        ("# lane: what\n\nbody\n\n## Tests\n\nran\n", "## lane: what\n\nbody\n\n### Tests\n\nran"),
        ("## What was built\n\nbody\n", "## op\n\n### What was built\n\nbody"),
        ("plain body\n", "## op\n\nplain body"),
        ("## op\n\n```\n## not a heading\n```\n", "## op\n\n```\n## not a heading\n```"),
    ]

    def test_a_report_is_one_part_under_its_title(self):
        for rep, want in self.CASES:
            with self.subTest(rep=rep):
                self.assertEqual(mt.report_part(rep, "lane" if rep.startswith("# lane") else "op"), want)

    def test_take_row_prefers_a_labelled_row_and_backticks_its_id(self):
        for rows, lines, want in [(["| lane | x |"], ["| lane | x |"], ["| `lane` | x |"]),
                                  (["| lane | bare |", "| `lane` | labelled |"],
                                   ["| lane | bare |", "Row: | `lane` | labelled |"], ["| `lane` | labelled |"]),
                                  ([], [], [])]:
            with self.subTest(rows=rows):
                self.assertEqual(mt.take_row("lane", rows, lines), want)


class Handover(unittest.TestCase):
    def test_with_built_adds_a_row_once_at_section_1s_end(self):
        got = mt.with_built(HANDOVER, ["| `d` | four |"])
        self.assertIn("| `c` | three |\n| `d` | four |\n\n## 2.", got)
        self.assertEqual(mt.with_built(got, ["| `d` | four |"]), got)
        self.assertEqual(mt.with_built("no section\n", ["| `d` | four |"]), "no section\n")

    CASES = [  # (bytes over the limit, rows kept, rows moved)
        (0, [], []), (1, [], ["a"]), (len("| `a` | one |\n"), [], ["a"]), (len("| `a` | one |\n") + 1, [], ["a", "b"]),
        (len("| `a` | one |\n") + 1, ["a"], ["b", "c"]), (len(HANDOVER), [], ["a", "b", "c"]),
    ]

    def test_shelved_moves_the_oldest_rows_until_the_text_fits(self):
        row = {"a": "| `a` | one |", "b": "| `b` | two |", "c": "| `c` | three |"}
        for over, keep, moved in self.CASES:
            with self.subTest(over=over, keep=keep):
                text, got = mt.shelved(HANDOVER, [row[k] for k in keep], len(HANDOVER.encode()) - over)
                self.assertEqual(got, [row[k] for k in moved])
                self.assertTrue(all(row[k] not in text for k in moved) and "## 2. Open batches" in text)


class NoTokenInTools(unittest.TestCase):
    def test_no_merge_tool_or_test_holds_a_literal_token(self):
        """A kit upgrade or fix that changes one of these files merges with `NO DECISION ROW` for a token it holds
        (integrate.py reads every changed file): a test builds its tokens from `T`."""
        tools = Path(__file__).resolve().parents[2]
        found = [f"{p.relative_to(tools).as_posix()}:{n}" for d in ("work", "ci") for p in sorted((tools / d).rglob("*.py"))
                 for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if mt.DNEW.search(line)]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
