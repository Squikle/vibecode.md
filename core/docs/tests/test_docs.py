"""kit docs over invented docs: how a link, a table and a limit is judged, what was there before, what a green did not see."""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

import common
from docs import check, cli, page, settings

FENCE = "`" * 3
TARGET = """---
title: x
---
# Start `kit docs` now
## Same
## Same
## Größe & Maß
## Что нового?
## ✅ Done_well
## See [the page](x.md) _soon_
Under a line
------------
<a id="old-name"></a>
""" + FENCE + "\n# not a heading\n" + FENCE + "\n"
FILES = {"docs/a.md": "", "docs/to.md": TARGET, "docs/a b.md": "x\n", "docs/ü.md": "x\n", "src/run.py": "one\ntwo\n", "README.md": "x\n",
         "docs/page.html": "x\n", "docs/b(1).md": "x\n"}
LINKS = [  # the text of docs/a.md; what is named (part of the words), None: nothing; "~": counted as not looked at
    ("[x](to.md)", None), ("[x](gone.md)", "no file docs/gone.md"), ("![x](gone.png 'a title')", "docs/gone.png"),
    ("[x](../src/run.py:2)", None), ("[x](../src/run.py:3)", "has 2 lines"), ("[x](../src/run.py#L2)", None),
    ("[x](../src/run.py#L1-L9)", "has 2 lines"), ("[x](../src/gone.py:2)", "no file src/gone.py"), ("[x](../src)", None), ("[x](/README.md)", None),
    ("[x](a%20b.md)", None), ("[x](<a b.md>)", None), ("[x](a b.md)", "blank"), ("[x](%C3%BC.md)", None), ("[x](ü.md)", None),
    ("[x](b(1).md)", None), ("[x](TO.md)", "docs/to.md"), ("[x](to.md#start-kit-docs-now)", None), ("[x](to.md#same-1)", None),
    ("[x](to.md#same-2)", "no heading #same-2"), ("[x](to.md#größe--maß)", None), ("[x](to.md#gr%C3%B6%C3%9Fe--ma%C3%9F)", None),
    ("[x](to.md#что-нового)", None), ("[x](to.md#-done_well)", None), ("[x](to.md#see-the-page-soon)", None),
    ("[x](to.md#under-a-line)", None), ("[x](to.md#old-name)", None), ("[x](to.md#not-a-heading)", "no heading"), ("[x](to.md#title-x)", "no heading"),
    ("# Here\n[x](#here) [y](#top)", None), ("[x](#gone)", "no heading #gone"),
    ("[x][r]\n\n[r]: gone.md", "docs/gone.md"), ('<img src="gone.png">', "docs/gone.png"), ("[wrapped\ntext](gone.md)", "docs/gone.md"),
    ("- a\n\n    [x](gone.md)", "docs/gone.md"), ("- a\n\n    b\n\n    [x](gone.md)", "docs/gone.md"), ("> [x](gone.md)", "docs/gone.md"), ("[`a`](gone.md)", "docs/gone.md"),
    ("`[x](gone.md)`", None), ("``a ` [x](gone.md)``", None), (f"{FENCE}md\n[x](gone.md)\n{FENCE}", None),
    (f"~~~~\n{FENCE}\n[x](gone.md)\n~~~~", None), (f"- a\n  {FENCE}\n  [x](gone.md)\n  {FENCE}", None), ("a\n\n    [x](gone.md)", None),
    ("<!-- [x](gone.md)\n[y](gone.md) -->", None), (r"\[x\](gone.md)", None), ("a\n\n\t[x](gone.md)", None), ("[x](../lib/a.md)", "~another repository"),
    ("a\n\n<<<<<<< HEAD\nb", "a merge left its marks"), (f"{FENCE}\n<<<<<<< HEAD\n{FENCE}", None), (f"a\n{FENCE}\n[x](gone.md)", "never closed"), ("a <!-- b\n[x](gone.md)", "never closed"),
    ("[x](https://example.com/a)", "~web"), ("[x](mailto:a@example.com)", "~mailto:"), ("[x](c:/notes/a.md)", "~one machine"),
    ("[x](../../other/a.md)", "~out of the project"), ("[x](../.work/b1/report.md)", "~.work/"), ("[x](page.html#part)", "~inside files"),
    ("[[a note]]", "~wiki"), ("[x][nowhere]", "~no such name"), ("see `docs/gone.md`", "~backticks"),
]
TABLES = [  # (the text, the line that is named, part of the words)
    ("| a | b |\n|---|---|\n| 1 | 2 |\n", None, ""), ("| a | b |\n|---|---|\n| 1 |\n", 3, "1 cell, its header 2"),
    ("| a | b |\n|---|---|\n| 1 | 2 | 3 |\n", 3, "3 cells, its header 2"), ("| a | b |\n|---|\n| 1 |\n", 1, "2 cells, the line below it 1"),
    ("| a | b |\n|---|---|\n| 1 | `x|y` |\n", 3, "inside backticks"), ("| a | b |\n|---|---|\n| 1 | `x\\|y` |\n", None, ""),
    ("a | b\n:--|--:\n1 | 2\n", None, ""), ("| a | b |\n|---|---|\n| 1 | 2 |\nText right below\n", 4, "1 cell"),
    ("| a | b |\n|---|---|\n\nText | here\n", None, ""), ("| a | b |\n|---|---|\n# Head\n", None, ""),
    (f"{FENCE}\n| a | b |\n|---|---|\n| 1 |\n{FENCE}\n", None, ""), ("> | a | b |\n> |---|---|\n> | 1 |\n", 3, "1 cell"),
    ("| a |\n|---|\n| 1 |\n\n| 2 |\n| 3 |\n", 5, "the empty line above it"), ("| a |\n|---|\n\n| 2 |", 4, "the empty line above it"),
    ("| a |\n|---|\n\n| b |\n|---|\n| 1 |\n", None, ""), ("| a | b |\n|---|---|\n| 1 | [[x|y]] |\n", 3, "`[[..]]`"),
    ("Title | x\n---\ntext\n", None, ""), ("| a |\n|---|\n| 1 |\n", None, ""),
]
MAPS = [  # (the code map, the list of tools or None, the project's files, what is named: a file or a line of the map, and part of the words)
    ("`src/run.py`, `ui/a.py`", None, "src/run.py src/ui/a.py", []), ("text\n| `new.py` | x |", None, "src/new.py", []),
    ("`src/ui/` holds `a.py`", None, "src/ui/a.py src/b/a.py", [("src/b/a.py", "no line")]), ("", None, "src/a.py", [("src/a.py", "no line")]),
    ("| `a.py` | x |\n| `ui/a.py` | x |", None, "src/a.py src/ui/a.py", []), ("| `a.py` | x |\n| `a.py` | y |", None, "src/a.py src/ui/a.py", []),
    ("| `a.py` | x |", None, "src/a.py src/ui/a.py", [("docs/ARCHITECTURE.md", "`a.py` stands in 1 row, for 2 files: src/a.py, src/ui/a.py")]),
    ("`src/a.py`", "`tools/b.py <id> [--all]`, `python3 tools/c.py`", "src/a.py tools/b.py tools/c.py", []),
    ("`tools/b.py`", "", "tools/b.py", [("tools/b.py", "no line in docs/tools.md")]), ("x", None, "tools/b.py", [("tools/b.py", "no line in docs/ARCHITECTURE.md")]),
    ("| `a.py`, `gone.py` | x |", None, "src/a.py", [("docs/ARCHITECTURE.md", "a row for `gone.py`")]), ("| `src/a.py in.py` | x |", None, "src/a.py", []), ("- **`src/gone.py`**: x", None, "", [("docs/ARCHITECTURE.md", "a row for")]),
    ("| `a.py` | `ui/` reads it |", None, "src/a.py src/ui/a.py", []), ("| `a.py` (was `b.py`), `dist/a.js` | x |\n- `b.py` went into `a.py`", None, "src/a.py", []),
    ("| `src/(b)/c.py`, `b.py` (x) | x |\n- `d.py` - x", None, "", [("docs/ARCHITECTURE.md", "a row for `b.py`"), ("docs/ARCHITECTURE.md", "a row for `d.py`")]),
    ("a test is `tests/x.py` or `x.py`\n| `three.js` | the library |", None, "", []), ("x", None, "src/test_a.py src/tests/b.py src/c.d.ts tools/kit/kit.py .ci/d.py", []),
]
EDGES = [  # (the code map on main, its files in src/, what a lane puts, the new faults, what else it says)
    ("| `src/` | x |", "abc", {"src/d.py": "x\n"}, 0, "a map of folders: 4"), ("`a.py`", "abc", {"src/d.py": "x\n"}, 0, "a map of folders: 3"),
    ("`a.py`, `b.py`", "abc", {"src/d.py": "x\n"}, 1, "1 fault there before"), ("`a.py`", "ab", {"src/d.py": "x\n"}, 1, "1 fault there before"),
    ("`a.py`, `b.py`, `c.py`", "abc", {f"src/{x}.py": "x\n" for x in "defg"}, 4, "0 faults there before"),
    ("`a.py`", "abc", {"docs/ARCHITECTURE.md": "`a.py`, `b.py`"}, 0, "1 fault there before"),
    ("`a.py`, `b.py`, `c.py`", "abc", {"docs/ARCHITECTURE.md": "| `src/` | x |"}, 0, "a map of folders: 3"),
    ("| `src/` | x |", "", {"src/a.py": "x\n"}, 0, "a map of folders: 1"),
]
BODY = "".join(f"line {n} of a doc that says something\n" for n in range(30))
ROWS = "| a | b |\n|---|---|\n" + "".join(f"| `row{n}` {'x' * 90} |\n" for n in range(3)) + "\n"
LANES = [  # (what a lane does, the new faults, what else it says); `None`: the file goes; a pair of names: `git mv`
    ("a right row for a new file whose name an old one has", {"src/ui/run.py": "x\n", "docs/ARCHITECTURE.md": "| `run.py` | x |\n| `ui/run.py` | x |\n| `old.py` | x |\n"}, 0, ""),
    ("rows move to an archive", {"docs/rows.md": BODY, "docs/archive/rows.md": "# Old\n\n" + ROWS + "[x](gone.md)\n"}, 0, "4 faults there before"),
    ("a few words more in an old row", {"docs/rows.md": BODY + ROWS.replace("x |", "x, amended |") + "[x](gone.md)\n"}, 0, "4 faults there before"),
    ("one more of an old fault", {"docs/rows.md": BODY + ROWS + "[x](gone.md) [y](gone.md)\n"}, 1, "NEW  docs/rows.md:37"),
    ("renamed on the disk, and all else in it new", {"docs/rows.md": None, "docs/b.md": BODY.replace("line", "row") + ROWS + "[x](gone.md)\n"}, 0, ""),
    ("a role's doc goes", {"docs/role.md": None}, 1, "NEW  .kit/docs.json:1: names `docs/role.md`"),
    ("a doc moves that others name", {("docs/note.md", "docs/archive/note.md"): 0}, 0, "told  docs/names.md:1: names `docs/note.md`, which is gone here; it is docs/archive/note.md now"),
    ("a path that never was", {"docs/new.md": "`docs/never.md`, `src/never.py`\n"}, 0, ""),
    ("a source goes, its place in the map stays", {"src/old.py": None, "docs/ARCHITECTURE.md": "| `run.py`, `src/old.py` | x |\n"}, 1, "NEW  docs/ARCHITECTURE.md:1: a row for `src/old.py`"),
    ("a source goes with its row, another tells of it", {"src/old.py": None, "docs/ARCHITECTURE.md": "| `run.py` | took over from `src/old.py` |\n"}, 0, "told  docs/ARCHITECTURE.md:1: names `src/old.py`"),
    ("a doc over its limit grows", {"docs/big.md": "x\n" * 1100}, 0, "over  docs/big.md:1: 2.1 KB, its limit is 1 KB"),
    ("a doc over its limit shrinks", {"docs/big.md": "x\n" * 900}, 0, "over  docs/big.md:1"),
    ("CR and LF at the ends of lines", {"docs/fits.md": "x\r\n" * 510}, 0, "nearly full: docs/fits.md 100%"),
]


def git(at, *args):
    return subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args], cwd=at,
                          check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


class World(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.addCleanup(common._on_main.cache_clear)
        self.top = Path(temp.name).resolve() / "pro ject"
        self.top.mkdir()
        os.chdir(self.top)
        git(self.top, "init", "-q", "-b", "main")
        self.put(".gitignore", ".work/\n")

    def put(self, name, text):
        path = self.top / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))

    def commit(self, **files):
        for name, text in files.items():
            self.put(name, text)
        git(self.top, "add", "-A")
        git(self.top, "commit", "-q", "-m", "x")

    def docs(self, *argv, code=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            got = cli.main(["docs", *argv])
        self.assertEqual(got, code, out.getvalue())
        return out.getvalue()


class Links(World):
    def test_where_a_link_leads(self):
        self.commit(**FILES)
        tree = check.Tree(self.top)
        tree.names["lib"] = ("160000", "")
        for text, want in LINKS:
            with self.subTest(text=text):
                tree.texts["docs/a.md"], tree.pages, tree.unseen = (text + "\n").encode(), {}, Counter()
                got = check.links(tree, "docs/a.md")
                said = " | ".join(fault.why for fault in got)
                self.assertEqual(len(got), int(bool(want) and want[0] != "~"), said)
                self.assertIn((want or "").lstrip("~") if got else "", said)
                if want and want[0] == "~":
                    self.assertIn(want[1:], " | ".join(tree.unseen))
                elif not want:
                    self.assertEqual(dict(tree.unseen), {})

    def test_the_rows_of_a_table(self):
        for text, line, why in TABLES:
            with self.subTest(text=text):
                got = page.Page(text).faults
                self.assertEqual([fault.line for fault in got], [line] if line else [])
                self.assertIn(why, "".join(fault.why for fault in got))

    def test_a_file_and_its_row(self):
        self.commit(**{"a.md": "a\n", ".gitignore": "dist/\n"})
        tree = check.Tree(self.top)
        for code, tools, files, want in MAPS:
            with self.subTest(code=code, tools=tools):
                tree.texts = {"docs/ARCHITECTURE.md": code.encode(), **({} if tools is None else {"docs/tools.md": tools.encode()})}
                tree.names = dict.fromkeys([*tree.texts, *files.split()], ("100644", ""))
                got = check.unmapped(tree, check.RULES)
                self.assertEqual([name for name, _ in got], [name for name, _ in want])
                for (_, fault), (_, why) in zip(got, want):
                    self.assertIn(why, fault.why)


class Check(World):
    def test_only_what_the_lane_did_is_new(self):
        rules = {"limits": {"docs/*.md": 30, "docs/big.md": 1, "docs/fits.md": 1, "docs/role.md": 1}, "band": 10}
        self.commit(**{".kit/docs.json": json.dumps(rules), "docs/ARCHITECTURE.md": "| `run.py` | x |\n| `old.py` | x |\n", "src/run.py": "x\n", "src/old.py": "x\n",
                       "docs/rows.md": BODY + ROWS + "[x](gone.md)\n", "docs/role.md": "x\n", "docs/note.md": BODY, "docs/names.md": "`docs/note.md`\n",
                       "docs/big.md": "x\n" * 1000, "docs/fits.md": "x\n", "docs/over.md": "x\n" * 15500, "tools/kit/README.md": "[x](gone.md)\n"})
        self.assertIn("4 faults there before", self.docs("check"))  # that `big.md` is over its limit is none
        git(self.top, "switch", "-q", "-c", "lane")
        for what, files, new, line in LANES:
            for staged in ((), ("--staged",)):
                with self.subTest(what=what, staged=staged):
                    for name, text in files.items():
                        if isinstance(name, tuple):
                            (self.top / name[1]).parent.mkdir(exist_ok=True)
                            git(self.top, "mv", *name)
                        else:
                            self.put(name, text) if text is not None else (self.top / name).unlink()
                    if staged:
                        git(self.top, "add", "-A")
                    said = self.docs("check", *staged, code=int(bool(new)))
                    self.assertEqual(said.count("NEW  "), new, said)
                    self.assertIn(line, said)
                    self.assertNotIn("docs/over.md", said)  # over its limit, and not by this lane: a number is enough
                    self.assertIn("full or nearly", said)
                git(self.top, "add", "-A")
                git(self.top, "reset", "-q", "--hard")
        self.assertIn("over  docs/over.md:1: 30.3 KB", self.docs("check", "--all"))

    def test_a_map_of_folders_and_one_of_files(self):
        for code, files, lane, new, line in EDGES:
            with self.subTest(code=code, files=files, lane=lane):
                git(self.top, "switch", "-q", "-C", "main")
                git(self.top, "rm", "-rfq", "--ignore-unmatch", "src")
                self.commit(**{"docs/ARCHITECTURE.md": code, **{f"src/{x}.py": "x\n" for x in files}})
                self.docs("check")  # on main nothing is new
                git(self.top, "switch", "-q", "-C", "lane")
                for name, text in lane.items():
                    self.put(name, text)
                for step in (lambda: None, self.commit):
                    step()
                    said = self.docs("check", code=int(bool(new)))
                    self.assertEqual(said.count("NEW  "), new, said)
                    self.assertIn(line, said)

    def test_what_a_merge_brings_is_not_the_lanes(self):
        self.commit(**{"docs/a.md": "a\n", "docs/ARCHITECTURE.md": "| `src/` | x |\n", **{f"src/{x}.py": "x\n" for x in "abc"}})
        self.assertIn("nothing here is newer than main", self.docs("check"))
        git(self.top, "switch", "-q", "-c", "lane")
        self.commit(**{"docs/mine.md": "a\n"})
        git(self.top, "switch", "-q", "main")
        self.commit(**{"docs/b.md": "[x](gone.md)\n", "docs/ARCHITECTURE.md": "`a.py`, `b.py`\n"})  # a map of files from now on
        git(self.top, "switch", "-q", "lane")
        git(self.top, "merge", "-q", "--no-commit", "--no-ff", "main")
        for staged in ((), ("--staged",)):
            self.assertIn("DOCS ok, 2 faults there before", self.docs("check", *staged))
        self.put("docs/mine.md", "[x](never.md)\n")
        self.assertIn("NEW  docs/mine.md:1: ", self.docs("check", code=1))

    def test_old_stops_nothing_and_new_does_wherever_it_comes_from(self):
        self.commit(**{"docs/old.md": "[x](gone.md)\n| a | b |\n|---|---|\n| 1 |\n", "docs/ok.md": "[x](to.md#one)\n", "docs/to.md": "# One\n",
                       "docs/moved.md": "text to be known by\n" * 9 + "[x](never.md)\n"})
        self.assertIn("nothing here is newer than main", self.docs("check"))
        git(self.top, "switch", "-q", "-c", "lane")
        self.put("docs/old.md", "# New first line\n" + (self.top / "docs/old.md").read_text())
        (self.top / "docs/deep").mkdir()
        git(self.top, "mv", "docs/moved.md", "docs/deep/moved.md")
        said = self.docs("check")
        for line in ("was there  docs/old.md:2: ", "was there  docs/old.md:5: ", "was there  docs/deep/moved.md:10: ", "DOCS ok, 3 faults there before"):
            self.assertIn(line, said)
        self.put("docs/old.md", "[x](gone.md) [y](gone.md)\n")  # the same words once more
        self.put("docs/to.md", "# Two\n")  # the link in ok.md was right until now
        said = self.docs("check", code=1)
        self.assertIn("NEW  docs/ok.md:1: ", said)
        self.assertIn("NEW  docs/old.md:1: ", said)
        self.assertIn("DOCS red, 2 new faults", said)
        self.assertNotIn("ok.md", self.docs("check", "docs/old.md", code=1))
        self.assertIn("1 of 4 docs", self.docs("check", "docs/to.md"))

    def test_staged_is_what_the_commit_will_hold(self):
        self.commit(**{"docs/a.md": "a\n"})
        self.put("docs/a.md", "[x](gone.md)\n")
        self.assertIn("DOCS ok", self.docs("check", "--staged"))
        git(self.top, "add", "-A")
        self.put("docs/a.md", "mended on the disk only\n")
        self.assertIn("NEW  docs/a.md:1: ", self.docs("check", "--staged", code=1))
        self.assertIn("DOCS ok", self.docs("check"))
        self.commit(**{"docs/open.md": BODY + FENCE + "\n"})
        git(self.top, "mv", "docs/open.md", "docs/moved.md")
        (self.top / "docs/moved.md").unlink()  # the index alone knows of it
        self.assertIn("was there  docs/moved.md:31: ", self.docs("check", "--staged"))

    def test_what_was_not_seen_is_named(self):
        self.commit(**{"docs/a.md": "a\n", "docs/b.txt": "b\n"})
        self.put("docs/bad.md", b"\xff\xfe[\x00")
        said = self.docs("check", code=1)
        self.assertIn("NEW  docs/bad.md:1: not read", said)
        self.assertIn("`.txt` files: 1", said)
        self.assertIn(".kit/docs.json", said)
        git(self.top, "add", "-A"), git(self.top, "commit", "-q", "-m", "x")
        self.assertIn("was there  docs/bad.md:1: not read", self.docs("check"))
        for argv, why in ((["check", "docs/none.md"], "no doc"), (["check", "--staged", "docs/a.md"], "whole"), (["look"], "check, sizes or settings")):
            with self.subTest(argv=argv), self.assertRaises(common.Refused) as no:
                self.docs(*argv)
            self.assertIn(why, str(no.exception))

    def test_the_limits_of_docs_json(self):
        start = "**Start reads** (at most 1 KB): `docs/role.md`, `docs/to.md#2`\n"
        rules = {"limits": {"docs/*.md": 1, "docs/big.md": 3}, "band": 10, "start_reads": {"docs/role.md": 1}, "searched": ["docs/log.md"],
                 "lines": {"docs/*.md": 900}, "skip": ["docs/old/*"]}
        good = {"docs/role.md": start, "docs/to.md": "## 1. A\n" + "y\n" * 170 + "## 2. B\n" + FENCE + "\n## no part\n" + FENCE + "\n" + "x\n" * 90 + "## 20. C\n" + "y\n" * 170, "docs/big.md": "x\n" * 1500, "docs/log.md": "x\n",
                "docs/old/a.md": "[x](gone.md)\n", ".kit/docs.json": json.dumps(rules)}
        self.commit(**good)
        said = self.docs("check")
        self.assertIn("docs left out by `skip`: 1", said)
        long = {"docs/role.md": start.replace("most 1", "most 60").replace("docs/to.md#2", "long.md"), "long.md": "x\n" * 26000}
        cases = [  # (what is put, the line it gives, does it stop)
            ({"docs/a.md": "x\n" * 540}, "over  docs/a.md:1: 1.1 KB, its limit is 1 KB", 0), ({"docs/a.md": "x\n" * 570}, "over  docs/a.md:1: 1.1 KB", 0),
            ({"docs/a.md": "z" * 991 + "\n"}, "over  docs/a.md:1: a line of 991 bytes", 0), ({"docs/a.md": "z" * 990 + "\n"}, "over  docs/a.md:1: a line of 990 bytes", 0),
            ({"docs/a.md": "x\n" * 480}, "nearly full: docs/a.md 94%", 0),
            ({"docs/role.md": "x\n"}, "NEW  docs/role.md:1: no `**Start reads**", 1), ({"docs/b.md": start}, "NEW  docs/b.md:1: names start reads, and .kit/docs.json has no", 1),
            ({"docs/role.md": start.replace("most 1", "most 2")}, "docs/role.md:1: allows itself 2 KB", 1),
            ({"docs/to.md": "## 2. B\n" + "y\n" * 490}, "over  docs/role.md:1: its start reads have 1.0 KB", 0),
            ({"docs/role.md": start.replace("#2", "#7")}, "docs/role.md:1: starts with `docs/to.md#7`, and there is no such part", 1),
            ({"docs/role.md": start.replace("to.md#2", "log.md")}, "docs/role.md:1: starts with `docs/log.md`, which is to be searched", 1),
            ({"docs/role.md": start.replace("`docs/role.md`, ", "")}, "docs/role.md:1: its start reads do not name itself", 1),
            ({**long, ".kit/docs.json": json.dumps({**rules, "start_reads": {"docs/role.md": 60}})}, "over  docs/role.md:1: starts with `long.md`, which has 50.8 KB", 0),
            ({**long, ".kit/docs.json": json.dumps({**rules, "start_reads": {"docs/role.md": 60}, "limits": {"long.md": 55}})}, "DOCS ok", 0),
            ({".kit/docs.json": json.dumps({**rules, "limits": {"docs/none.md": 1}})}, ".kit/docs.json:1: names `docs/none.md`, and there is no such file", 0),
            ({".kit/docs.json": json.dumps({**rules, "limits": {"none/*.md": 1}})}, "limits for no doc: none/*.md", 0)]
        for files, line, code in cases:
            with self.subTest(line=line):
                for name, text in files.items():
                    self.put(name, text)
                self.assertIn(line, self.docs("check", code=code))
                for name in files:
                    self.put(name, good[name]) if name in good else (self.top / name).unlink()
        sizes = self.docs("sizes")
        self.assertIn("docs/big.md", sizes.splitlines()[0])
        self.assertIn("2.9 of 3 KB", sizes.splitlines()[0])
        self.assertRegex(sizes, r"docs/role\.md: its start reads +0\.3 of 1 KB")
        for bad in ('{"limit": {}}', '{"limits": {"a.md": "1"}}', "[1]", "{"):
            self.put(".kit/docs.json", bad)
            with self.subTest(bad=bad), self.assertRaises(common.Refused) as no:
                self.docs("check")
            self.assertIn("docs.json", str(no.exception))

    def test_the_answer_says_where_there_is_no_map(self):
        self.commit(**{"docs/a.md": "a\n", "src/a.py": "x\n", "tools/b.py": "x\n"})
        self.assertIn("source files without a row, for there is no docs/ARCHITECTURE.md: 2", self.docs("check"))
        self.put("docs/ARCHITECTURE.md", "`a.py`\n")  # the first map: what it lacks is not this lane's
        self.assertIn("DOCS ok, 1 fault there before", self.docs("check"))
        (self.top / "docs/ARCHITECTURE.md").unlink()
        self.commit(**{"docs/tools.md": "`tools/b.py`\n", ".kit/docs.json": '{"no_line": ["src/*"]}'})
        self.assertIn("files left out by `no_line`: 1", self.docs("check"))
        self.assertIn("the code map: files were named", self.docs("check", "docs/a.md"))
        self.commit(**{".kit/kit.json": '{"docs_folder": ".work/docs/"}'})
        self.put(".work/docs/BACKLOG.md", "[x](gone.md)\n")
        self.assertIn("docs in .work/docs/, which git does not hold: 1", self.docs("check"))


class Settings(World):
    def test_each_setting_has_its_words(self):
        self.assertEqual(settings.gaps(), [])
        with mock.patch.dict(common.DEFAULTS, {"new_one": 1}):
            self.assertEqual(settings.gaps(), ["`new_one` has no line"])
        with mock.patch.object(settings, "words", return_value={**settings.words(), "old_one": "x", "ship": " "}):
            self.assertEqual(settings.gaps(), ["`old_one` is no setting", "`ship` has no line"])

    def test_what_holds_here(self):
        self.commit(**{"a.md": "a\n", ".kit/kit.json": json.dumps({
            "builders": 7, "ship": "nonsense", "shipp": "auto", "api_key": "abc-1", "gate": "run --password=hunter22",
            "roles": {"builder": {"effort": "low"}, "mine": {"deny": ["read"], "Token": "abc-2"}}, "models": {"m": {"id": "a/b", "price": {"secret_in": "abc-3"}}}}),
            ".kit/ci.json": '{"parts": [], "deploy_token": "abc-4"}', ".kit/odd.json": "{", ".kit/his.json": "{}"})
        self.put(".work/kit/owner.json", '{"set": {"builders": {"value": 2, "words": "abc-5"}, "send": {"value": "yes"}, "my_password": {"value": "abc-6"}}}')
        said = self.docs("settings")
        for line in ("`builders`: 7 here, 4 without it; the owner's word stands above it: 2", '`ship`: "hand", for "nonsense" cannot be', '`vault`: not set, so ".work/vault"',
                     '`shipp`: "auto" here; no part of the kit knows it', "`api_key`: is set, not shown", '`roles.<role>.effort`: builder "low"',
                     "`kit owner set send`: \"yes\"", "`kit owner set top_model`: not set", "`.kit/ci.json`: is there, with parts, deploy_token",
                     "`.kit/docs.json`: not there", "`.kit/odd.json`: not read", "`.kit/his.json`: is there, empty; no part of the kit knows it"):
            self.assertIn(line, said)
        self.assertNotRegex(said, r"abc-\d|hunter22")
        self.assertRegex(self.docs("settings", "builders"), r"\A`builders`.*\n  .*\n`kit owner set builders`.*\n  .*\n\Z")
        with self.assertRaises(common.Refused):
            self.docs("settings", "zebra")

    def test_of_a_plug_ins_web_address_only_the_host_is_shown(self):
        """A part of it may be a key, and no pattern knows a plain word for one."""
        for value in (["his-plugin", "https://cdn.example/blue-otter/p.js"], "https://cdn.example/blue-otter/p.js", [{"package": "https://cdn.example/blue-otter/p.js"}]):
            with self.subTest(value):
                self.commit(**{"a.md": "a\n", ".kit/kit.json": json.dumps({"let_in": value})})
                said = self.docs("settings", "let_in")
                self.assertIn("a web address at cdn.example", said)
                self.assertEqual(("blue-otter" in said, "his-plugin" in said), (False, "his-plugin" in value))


if __name__ == "__main__":
    unittest.main()