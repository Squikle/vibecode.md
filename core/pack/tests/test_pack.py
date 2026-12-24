"""`kit pack`: one file with what a reviewer needs; weaker tests on top, a limit, and what was left out."""
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from one_job import Project  # noqa: E402
from pack import change, cli, parts, weak  # noqa: E402

A = "import os\n\n\ndef one():\n    return 1\n\n\ndef two():\n    return 2\n"
TEST = ("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(1, 1)\n        self.assertEqual(two(), 2)\n\n"
        "    def test_b(self):\n        self.assertEqual(3, 3)\n")
WEAK = (TEST.replace("    def test_a", "    @unittest.skip('slow')\n    def test_a").replace("        self.assertEqual(two(), 2)\n", "")
        .replace("\n    def test_b(self):\n        self.assertEqual(3, 3)\n", "").replace("(1, 1)", "(1, 9)"))
REPORT = """# job

The long part nobody needs.

## What changed
- two says 22

## Try
- run it

## Removed tests
- tests/test_a.py::T.test_b -> none: three is gone
- T.test_a is skipped: it takes a minute

## Notes
- aside
"""
DOCS = {"docs/specs/job.md": "# job\n\n## What must be true\n1. two says 22\n\n## How\n- skip me\n",
        "docs/BACKLOG.md": "| 1 | `other` |\n| 2 | `job` The pack |\n", "docs/ARCHITECTURE.md": "| area | `src/a.py` | the a tool |\n"}
BEFORE = {"src/a.py": A, "tests/test_a.py": TEST, "tests/test_n.py": "def test_n():\n    assert 1\n", **DOCS}
AFTER = {"src/a.py": A.replace("return 2", "return 22"), "tests/test_a.py": WEAK, "tests/test_n.py": "def test_n():\n    assert 1\n    assert 2\n",
         "tests/test_new.py": "def test_new():\n    assert 3\n", "docs/new.md": "new\n"}


class Pack(Project):
    def pack(self, *more):
        code, said = self.call(cli.main, "pack", "job", *more)
        self.assertEqual(code, 0, said)
        text = (self.work / "job/pack.md").read_text(encoding="utf-8")
        parts_ = {x.split("\n", 1)[0]: x for x in text.split("\n## ")[1:]}
        return said, text, lambda title: next((x for name, x in parts_.items() if name.startswith(title)), "")

    def level(self, **more):
        self.put("job/level.json", {"head": self.head, "level": "full", "tests_gone": ["tests/test_a.py::T.test_b"], **more})

    def test_what_stands_in_it(self):
        self.job(BEFORE, AFTER)
        self.put("job/report.md", REPORT)
        self.level(tests_skipped=["tests/test_a.py::T.test_a", "tests/test_x.py::X.test_other"])
        self.put(f"ci/{self.head[:8]}.json", {"sha": self.head, "verdict": "RED", "line": "GATE x NEW-RED", "parts": [
            {"name": "unit", "reds": [{"id": "t::x", "why": "new", "alone": "red", "error": "assert 2 == 0\nmore"}]}, {"name": "web", "error": "no node"}]})
        self.put("job/prove.json", {"head": self.head, "at": "x", "tests": [{"test": "tests/test_new.py::test_new", "before": "green", "after": "green"}],
                                    "removed": [{"file": "src/a.py", "line": 7, "text": "assert p"}], "same": [{"file": "src/b.py", "line": 3, "text": "x = f(y)", "was": "src/a.py:2"}],
                                    "more": {"removed": 0, "same": 0}, "unread": []})
        said, text, part = self.pack()
        self.assertRegex(said, rf"PACK job {self.head[:8]}: \d+ characters .* 5 files, 0 left out")
        for title, wants in (
                ("New skips", ["`tests/test_a.py::T.test_a`: T.test_a is skipped: it takes a minute", "X.test_other`: the report says nothing of it"]),
                ("The last gate", ["GATE x NEW-RED", "red unit t::x new red: assert 2 == 0", "ERROR web: no node"]),
                ("Tests that may", ["test gone: `tests/test_a.py::T.test_b`: none: three is gone", "checks less than before: `tests/test_a.py::T.test_a`",
                                    "`tests/test_a.py`: 3 lines with an assert out, 1 in", "line 7 before `self.assertEqual(two(), 2)`",
                                    "skip or focus put in: `tests/test_a.py:5` `@unittest.skip('slow')`", "line 6 before `self.assertEqual(1, 1)` -> `tests/test_a.py:7` `self.assertEqual(1, 9)`",
                                    "changed, no sign, so read its diff below: `tests/test_n.py`", "no sign in 1 other test files (0 lines with an assert out, 1 in)"]),
                ("What `kit prove`", ["tests/test_new.py::test_new", "src/a.py:7 (before): assert p", "src/b.py:3: x = f(y)"]),
                ("Files", ["5 files changed"]), ("The builder's report", ["two says 22", "run it"]), ("The spec: docs/specs/job.md", ["1. two says 22"]),
                ("Rows that name", ["docs/BACKLOG.md:2: | 2 | `job` The pack |"]), ("The touched files", ["`src/a.py`, 9 lines", "the a tool"]),
                ("The change", ["-    return 2\n+    return 22", "+    assert 3"]), ("Tests and gate lists", ["### tests/test_a.py", "-        self.assertEqual(two(), 2)"])):
            for want in wants:
                with self.subTest(title, want=want):
                    self.assertIn(want, part(title))
        for absent in ("nobody needs", "- aside", "skip me", "`other`", "NOT IN THIS PACK"):
            self.assertNotIn(absent, text)
        order = [text.index(x) for x in ("## New skips", "## Tests that may", "## Tests and gate lists", "## The builder's report", "### src/a.py", "### tests/test_new.py", "### docs/new.md")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(text.count("### tests/test_a.py"), 1)

    def test_what_is_not_there_is_not_known(self):
        """Never "none" for something nobody looked at."""
        self.job(BEFORE, AFTER)
        self.put("job/brief.md", "Do it.")
        other = self.git("rev-parse", "main")
        for name, write, title, want in (
                ("no level", {}, "New skips", "not known: there is no level of this commit"),
                ("a level without the key", {"job/level.json": {"head": self.head, "level": "full", "tests_gone": []}}, "New skips", "not known: level.json does not say it"),
                ("no skip", {"job/level.json": {"head": self.head, "level": "full", "tests_gone": [], "tests_skipped": []}}, "New skips", "none"),
                ("another commit's level", {"job/level.json": {"head": other, "level": "full", "tests_gone": [], "tests_skipped": []}}, "New skips", "not known: there is no level"),
                ("another commit's level, gone", {}, "Tests that may", "tests gone: not known"),
                ("no prove", {}, "What `kit prove`", "not known: it did not run; `kit prove job`"),
                ("another commit's prove", {"job/prove.json": {"head": other}}, "What `kit prove`", f"not known for this commit: it ran for {other[:8]}"),
                ("a torn prove", {"job/prove.json": "{"}, "What `kit prove`", "not known: prove.json cannot be read"),
                ("no gate", {}, "The last gate", f"no gate ran on {self.head[:8]}: `kit gate run {self.head[:8]}`"),
                ("a torn gate", {f"ci/{self.head[:8]}.json": "{"}, "The last gate", "cannot be read"),
                ("no report", {}, "The builder's report", "(none)")):
            with self.subTest(name):
                for file, what in write.items():
                    self.put(file, what)
                self.assertIn(want, self.pack()[2](title))

    def test_the_newest_gate(self):
        self.job(BEFORE, AFTER)
        h8 = self.head[:8]
        names = [f"{h8}.json", f"{h8}.only.json"]
        for newer, older in (names, names[::-1]):
            for name, at in ((older, 1_700_000_000), (newer, 1_700_000_100)):
                self.put(f"ci/{name}", {"sha": self.head, "verdict": "GREEN", "line": f"GATE of {name}", "parts": []})
                os.utime(self.work / "ci" / name, (at, at))
            with self.subTest(newer):
                self.assertIn(f"GATE of {newer}\n", self.pack()[2]("The last gate"))

    def test_the_limit(self):
        """Edited tests come first, a long diff is cut to its changed lines, and what is left out is named with its command."""
        long = "".join(f"def f{n}():\n    return {n}\n\n\n" for n in range(600))
        many = {f"docs/d{n:03}.md": "word " * 60 + "\n" for n in range(90)}
        self.job({**BEFORE, "src/long.py": long, "logo.png": "a"},
                 {**AFTER, "src/long.py": "".join(f"def f{n}():\n    return {n * 7 if n % 4 == 1 else n}\n\n\n" for n in range(600)),
                  "src/new.py": "".join(f"X{n} = {n}\n" for n in range(3000)), "logo.png": "b\0", "uv.lock": "x\n", ".env.local": "KEY=hidden-value\n", **many})
        said, text, part = self.pack("--cap", "20000")
        self.assertLessEqual(len(text), 20_000)
        self.assertRegex(said, "100 files, [1-9][0-9]? left out")
        self.assertIn("-        self.assertEqual(two(), 2)", part("Tests and gate lists"))
        self.assertIn("### src/long.py (+150 -150), the changed lines alone", text)
        self.assertNotIn("X17 = 17", text), self.assertNotIn("hidden-value", text)
        left = part("Left out")
        for want in (f'- `src/new.py` +3000 -0: `git diff {self.base[:12]} {self.head[:12]} -- "src/new.py"`', "`logo.png` binary", "`uv.lock` +1 -0", "`.env.local` its name says"):
            self.assertIn(want, left)
        self.assertIn(" more: `git diff --stat", left)
        self.assertIn("X17 = 17", self.pack("--cap", "2000000")[1])

    def test_edited_tests_are_never_left_out(self):
        """However long: they stand first, and what cannot be shown of them is named there and first in the list at the end."""
        long = "".join(f"def test_{n}():\n    assert f({n}) == {n}\n\n\n" for n in range(1500))
        text = "[" + ", ".join(f"'word {n}'" for n in range(200)) + "]"
        self.job({**BEFORE, "tests/test_big.py": long + f"WANT = {text}\n", "web/__snapshots__/a.png": "\0a", "tests/fixtures/w.json": '{"a": 1}\n', "tests/fixtures/big.json": "1\n" * 9000},
                 {**AFTER, "tests/test_big.py": long.replace("== ", "!= ") + f"WANT = {text.replace('word 199', 'other')}\n", "web/__snapshots__/a.png": "\0b", "tests/fixtures/w.json": '{"a": 2}\n',
                  "tests/fixtures/big.json": "2\n" * 9000, "big.txt": "a line of some words\n" * 9000, **{f"img/{n:02}.bin": f"\0{n}" for n in range(70)}, **{f"src/x{n:03}.py": f"X = {n}\n" * 40 for n in range(90)}})
        self.put("job/report.md", REPORT)
        said, text, part = self.pack("--cap", "20000")
        first, left = part("Tests and gate lists"), part("Left out").splitlines()[1:]
        for want in ("### tests/test_a.py", "+    assert f(1499) != 1499", "'other'", "+{\"a\": 2}", "`web/__snapshots__/a.png` binary", "`tests/fixtures/big.json` +9000 -9000"):
            self.assertIn(want, first)
        self.assertEqual([x.split("`")[1] for x in left[:3]], ["tests/fixtures/big.json", "web/__snapshots__/a.png", "big.txt"], left[:4])
        self.assertIn("20000", text.split("\n## ")[0])  # it says that it is longer, and why
        self.assertIn("two says 22", part("The builder's report")), self.assertIn("1. two says 22", part("The spec"))
        for want in ("`tests/fixtures/w.json`", "`web/__snapshots__/a.png`"):
            self.assertIn(want, part("Tests that may"))

    def test_where_the_spec_is(self):
        """Its own name, else what the row of this very batch names, else where it was looked for."""
        head = "| # | Batch | Status | Waits on | Spec |\n|---|---|---|---|---|\n"
        rule = "# x\n\n## What must be true\n1. %s\n"
        for name, files, where, says in (
                ("its own", {"docs/specs/job.md": rule % "own"}, "docs/specs/job.md", "1. own"),
                ("a row names it", {"docs/specs/suite.md": rule % "suite", "docs/BACKLOG.md": head + "| 1 | `other` x | ready | `job` | `docs/specs/no.md` |\n| 2 | `job` a \\| b | ready | | `docs/specs/suite.md` |\n"}, "docs/specs/suite.md", "1. suite"),
                ("a link in the row, and it is done", {"docs/specs/done/suite.md": rule % "done", "docs/BACKLOG.md": head + "| 2 | `job` a | ready | | [the suite](specs/suite.md) |\n"}, "docs/specs/done/suite.md", "1. done"),
                ("the row's is gone", {"docs/BACKLOG.md": head + "| 2 | `job` a | ready | | `docs/specs/suite.md` |\n"}, "not found", "looked for: docs/specs/job.md, docs/specs/done/job.md, docs/specs/suite.md, docs/specs/done/suite.md"),
                ("a row that only waits", {"docs/BACKLOG.md": head + "| 1 | `other` x | ready | `job` | `docs/specs/no.md` |\n"}, "not found", "no row of docs/BACKLOG.md names one"),
                ("nothing", {}, "not found", "no row of docs/BACKLOG.md names one")):
            with self.subTest(name):
                self.git("rm", "-r", "-q", "--ignore-unmatch", "."), (self.top / "keep").write_text("x")
                got = parts.spec(self.commit(files), "job", self.work / "job/brief.md")
                self.assertEqual((got[0], says in "\n".join(got[1])), (where, True), got)

    def test_a_batch_that_is_not_as_usual(self):
        self.job(BEFORE, AFTER)
        with self.subTest("not committed"):
            (self.lane / "src/a.py").write_text("x"), (self.lane / "loose.py").write_text("x")
            self.assertRegex(self.pack()[2]("Files"), "NOT IN THIS PACK, not committed: .*loose.py")
        self.put("job/ready.json", {"base": self.base, "head": self.head, "round": 1, "at": "2026-01-02T20:00:00"})
        with self.subTest("a lane that is gone, and main went on"):
            self.commit({"src/z.py": "Z = 1\n"})
            self.git("worktree", "remove", "--force", self.lane)
            self.assertNotIn("src/z.py", self.pack()[1])
        with self.subTest("merged"):
            self.git("merge", "-q", "--no-edit", "job")
            self.assertIn("+    return 22", self.pack()[1])
        for argv, says in ((("nope",), "no batch nope"), (("job", "--cap", "5"), "too small")):
            with self.subTest(argv):
                code, said = self.call(cli.main, "pack", *argv)
                self.assertEqual((code, says in said), (1, True), said)


class Parts(unittest.TestCase):
    def test_touched_declarations(self):
        found = [(1, 0, "const A", True), (3, 0, "class C", True), (4, 1, "go", False), (8, 1, "stop", False), (12, 0, "def last", True)]
        self.assertEqual(parts.touched(found, [2, 5, 6, 9, 13], 14), ["A", "C.go", "C.stop", "last"])
        self.assertEqual(parts.touched(found[1:], [1, 3], 14), ["(module)", "C"])
        there = types.SimpleNamespace(SOURCES=(".py",), outline=lambda path, lines: found)
        with mock.patch.dict(sys.modules, {"lookup": types.SimpleNamespace(outline=there), "lookup.outline": there}), mock.patch.object(change, "text", lambda *_: "x\n" * 14):
            self.assertEqual(parts.map_row("h", "a.py", [([(5, "x")], []), ([], [(13, "y")])], "its job"), "- `a.py`, 14 lines; exports A, C, last; touched: C.go, last; its job")

    def test_the_report_s_word_on_a_test(self):
        report = "- `tests/a.py::T.test_long_one` is off: slow\n* T.test_two: needs a server\ntest_three waits\n"
        for name, want in (("tests/a.py::T.test_long_one", "`tests/a.py::T.test_long_one` is off: slow"), ("tests/a.py::T.test_two", "T.test_two: needs a server"),
                           ("tests/a.py::test_three", "test_three waits"), ("tests/a.py::T.test_long", "the report says nothing of it")):
            with self.subTest(name):
                self.assertEqual(parts.says(report, name), want)

    def test_order(self):
        paths = ["docs/a.md", "tests/test_a.py", "compose.yml", "src/b.py", "src/a.ts", "src/a.test.ts", "data.json"]
        self.assertEqual(sorted(paths, key=change.order), ["src/a.ts", "src/b.py", "compose.yml", "src/a.test.ts", "tests/test_a.py", "data.json", "docs/a.md"])

    def test_signs(self):
        """Ways to weaken a test that leave no assert out: each has a sign, and the right one."""
        it = "it('adds', () => {"
        for gone, came, want in (
                ("from unittest import skip", "from unittest import skip as later", "skip or focus put in"), ("", "    __test__ = False", "skip or focus put in"),
                (it, "it.skipIf(true)('adds', () => {", "skip or focus put in"), (it, "it.runIf(process.env.SLOW)('adds', () => {", "skip or focus put in"), (it, "it.fails('adds', () => {", "skip or focus put in"),
                (it, "it('subtracts', () => {", "tests gone: `adds`"), ("        Assert.Equal(1, f());", "", "assert taken out")):
            with self.subTest(came or gone):
                out = "\n".join(weak.signs("t", [([(1, gone)] * bool(gone), [(1, came)] * bool(came))])[0])
                self.assertIn(want, out)
                self.assertEqual("tests gone" in out, "tests gone" in want, out)
        self.assertIn("table rows: 3 before, 2 now", "\n".join(weak.section({"t.py": []}, [], {"t.py": (3, 2)}, ["t.py"])))
        self.assertEqual(weak.section({"t.py": []}, ["t.py::a"], {}, ["t.py"]), ["- checks less than before: `t.py::a`"])
        self.assertNotIn("table rows", "\n".join(weak.section({"t.py": []}, [], {"t.py": (2, 3)}, ["t.py"])))

    def test_signs_are_bounded(self):
        hunks = {f"tests/test_{n}.py": [([(1, "assert x")] * 9, [])] for n in range(300)}
        out = weak.section(hunks, [f"t{n}" for n in range(300)])
        self.assertLess(len("\n".join(out)), 6_000)
        self.assertIn("and 252 more", out[-1])


if __name__ == "__main__":
    unittest.main()
