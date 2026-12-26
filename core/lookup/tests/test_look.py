"""`kit map`, `who`, `grep`, `tail` and `section` on small files and repositories made in the test."""
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project import B_PY, Base, commit, folder, git, run  # noqa: E402

import selftest  # noqa: E402
from lookup import cli, grep, texts, who  # noqa: E402

MANY = {f"web/m{k:02}.ts": "hit a\nhit b\n" for k in range(35)}  # 70 hits in 35 files
LEFT = " more hits in {} file(s) (--all, or narrow with --in; --count: hits per file)"
TS = """import { x } from "./x";

export interface Deps {
  load(id: string): void;
  name: string;
}

const SHARED = ["a"];

export class Frame {
  private readonly n = 1;
  constructor(private d: Deps) {}
  async start(): Promise<void> {
    if (this.n) return;
  }
  private follow<T>(s: T): void {}
}

export function frameDebug() {
  return { ghosts() {} };
}
"""
PY = '''"""A module."""
LIMIT = 3
_hidden = 1


class Store:
    def __init__(self):
        pass

    async def read(self):
        pass


def _helper():
    pass
'''
DOC = """# Plan

## 1. Goal
all of it

### 1.1 Why
because

```
## no heading, it stands in a fence
```

## 2. Steps
1. first
2. second,
   and its second line
3. third

## Notes on steps
end
"""


class Tail(Base):
    def test_numbers_the_last_lines_cuts_a_long_one_and_reads_a_bad_byte(self):
        path = self.dir / "x.log"
        lines = [f"line {k}" for k in range(1, 50)] + ["y" * 500]
        path.write_bytes(("\n".join(lines) + "\n").encode("utf-8") + b"\xff \x1b[31mbad\x1b[0m\n\n")
        code, out, _ = run("tail", path, "-n", "4")
        self.assertEqual(code, 0)
        self.assertEqual(out, [f"{path}: lines 49-52 of 52", "49: line 49", "50: " + "y" * (texts.WIDTH - 1) + "…",
                               "51: \ufffd bad", "52: "])

    def test_by_default_shows_the_cap_and_says_where_it_starts(self):
        path = self.dir / "x.log"
        path.write_text("".join(f"l{k}\n" for k in range(1, 61)), encoding="utf-8")
        code, out, _ = run("tail", path)
        self.assertEqual((code, len(out), out[0]), (0, texts.CAP + 1, f"{path}: lines 21-60 of 60"))
        _, every, _ = run("tail", path, "--all")
        self.assertEqual((len(every), every[1]), (61, "1: l1"))

    def test_grep_shows_the_last_matches_and_counts_the_rest(self):
        path = self.dir / "x.log"
        path.write_text("".join(f"line {k}\n" for k in range(1, 30)), encoding="utf-8")
        self.assertEqual(run("tail", path, "-n", "2", "--grep", r"line 1\d"), (0, [
            f"{path}: the last 2 of 10 lines matching /line 1\\d/ (8 earlier: -n 10)", "18: line 18", "19: line 19"], ""))
        self.assertEqual(run("tail", path, "--grep", "none")[:2], (1, [f"{path}: none of 29 lines matches /none/"]))

    def test_an_empty_file_says_so(self):
        path = self.dir / "e.log"
        path.write_bytes(b"")
        self.assertEqual(run("tail", path), (0, [f"{path}: empty"], ""))

    def test_bad_input_exits_2(self):
        (self.dir / "x.log").write_text("a\n", encoding="utf-8")
        for args, said in ((["x.lgo"], "nearest: "), (["x.log", "--grep", "("], "bad --grep"), (["x.log", "-n", "0"], "-n must"),
                           (["."], "is a folder")):
            with self.subTest(args=args):
                code, out, err = run("tail", self.dir / args[0], *args[1:])
                self.assertEqual((code, out), (2, []))
                self.assertIn(said, err)

    def test_nearest_puts_a_file_of_the_same_name_first(self):
        found = texts.nearest("web/src/board/client.ts", ["web/src/x.ts", "web/src/api/client.ts", "web/src/board/clients.ts"])
        self.assertEqual(found[0], "web/src/api/client.ts")
        self.assertIn("web/src/board/clients.ts", found)


class Who(Base):
    def test_groups_hits_by_file_under_their_declaration_and_merges_spans(self):
        commit(self.repo, {"web/a.ts": "export function draw(value: number) {\n  return value;\n}\n"})
        code, out, _ = run("who", "value", "--repo", self.repo, "-C", "1")
        self.assertEqual(code, 0)
        at = out.index("== api/b.py (4 hits)")
        self.assertEqual(out[at + 1:at + 13], [
            "  -- def load (:5)", "      5  def load(path):", "      6>     value = path.read()", "      7>     return value",
            "      8  ", "  -- class Store (:10)", "     10  class Store:", "     11>     def save(self, value):",
            "     12          x = 1", "     13>         return value", "== web/a.ts (2 hits)", "  -- function draw (:1)"])

    def test_a_symbol_gives_its_declaration_first(self):
        code, out, _ = run("who", "save", "--repo", self.repo, "-C", "0")
        self.assertEqual(code, 0)
        self.assertEqual(out, ["defined api/b.py:11  (Store) def save(self, value):", "== api/b.py (1 hits)",
                               "  -- Store.save (:11)", "     11> def save(self, value):"])

    def test_more_declarations_than_it_shows_are_counted(self):
        commit(self.repo, {f"api/m{k}.py": "def twin():\n    pass\n" for k in range(7)})
        out = run("who", "twin", "--repo", self.repo, "-C", "0")[1]
        self.assertEqual([row for row in out if not row.startswith((" ", "=="))][4:],
                         ["defined api/m4.py:1  def twin():", "+2 more declarations (kit map --find twin)"])
        self.assertEqual(run("who", "twin", "--repo", self.repo, "--in", "api/m3.py", "-C", "0")[1][:2],
                         ["defined api/m3.py:1  def twin():", "== api/m3.py (1 hits)"])

    def test_in_narrows_and_a_pattern_may_start_with_a_dash(self):
        commit(self.repo, {"web/d.ts": "a\n-> b\n"})
        self.assertEqual(run("who", "-> b", "--repo", self.repo, "--in", "web", "-C", "0"),
                         (0, ["== web/d.ts (1 hits)", "      2> -> b"], ""))
        self.assertEqual(run("who", "line 2", "--repo", self.repo, "--in", "web/a.ts", "-C", "0"),
                         (0, ["== web/a.ts (1 hits)", "      2> line 2"], ""))
        self.assertEqual(run("who", "LINE 2", "--repo", self.repo, "--flat")[0], 1)
        self.assertEqual(run("who", "LINE 2", "--repo", self.repo, "--flat", "-i"), (0, ["web/a.ts:2: line 2"], ""))

    def test_caps_each_mode_and_counts_the_hits_it_left_out(self):
        commit(self.repo, MANY)
        for mode, cap, first, left, every in (
                ([], texts.CAP, [f"      2  web/m{k:02}.ts" for k in range(10)] + ["+25 files"], "+52" + LEFT.format(26), 105),
                (["--flat"], who.FLAT, ["web/m00.ts:1: hit a", "web/m00.ts:2: hit b"], "+41" + LEFT.format(21), 70),
                (["--count"], who.FLAT, [f"      2  web/m{k:02}.ts" for k in range(29)],
                 "+12 more hits in 6 file(s) (--all, or narrow with --in)", 35)):
            with self.subTest(mode=mode):
                code, out, _ = run("who", "hit", "--repo", self.repo, *mode)
                self.assertEqual((code, len(out), out[:len(first)], out[-1]), (0, cap, first, left))
                self.assertEqual(len(run("who", "hit", "--repo", self.repo, *mode, "--all")[1]), every)

    def test_cuts_a_long_line_and_a_capped_answer_under_4_kb(self):
        commit(self.repo, {"web/min.js": ("q" * 5000 + "\n") * 60})
        for mode in ([], ["--flat"], ["--count"]):
            with self.subTest(mode=mode):
                code, out, _ = run("who", "q+", "--repo", self.repo, *mode)
                self.assertEqual(code, 0)
                self.assertLessEqual(max(map(len, out)), texts.WIDTH)
                self.assertLess(len("\n".join(out).encode("utf-8")), 4096)
                if mode != ["--count"]:  # one row of 60 hits: nothing to cut
                    self.assertTrue(any(len(line) == texts.WIDTH and line.endswith("…") for line in out))
                    self.assertRegex(out[-1], r"\+\d+" + re.escape(LEFT.format(1)))

    def test_a_name_is_no_regex_and_a_whole_word(self):
        commit(self.repo, {"web/d.ts": "const $el = 1;\nuse($el);\nlet price$ = $el;\nelse price$2;\nlist[0]\nlist0\n"})
        for name, lines in (("$el", [1, 2, 3]), ("price$", [3]), ("price$2", [4]), ("list", [5]), ("lis", [])):
            with self.subTest(name):
                out = run("who", name, "--in", "web", "--flat", "--repo", self.repo)[1]
                self.assertEqual([int(row.split(":")[1]) for row in out if row.startswith("web/")], lines)
        self.assertEqual(run("who", "list[1-9]|list[0].", "--repo", self.repo)[:2], (1, ["no hits for list[1-9]|list[0]."]))
        commit(self.repo, {"web/e.ts": "take(row[7])\n"})
        self.assertEqual(run("who", "row[7]", "--repo", self.repo)[1],
                         ["no hits for row[7] as a regex; as a plain text it is in 1 file(s): kit grep"])

    def test_a_file_that_is_new_is_searched_and_an_ignored_one_refused(self):
        commit(self.repo, {".gitignore": ".work/\n"})
        for rel in ("web/new.ts", ".work/old.ts"):
            (self.repo / rel).parent.mkdir(exist_ok=True)
            (self.repo / rel).write_text("call(brandNew)\n", encoding="utf-8")
        self.assertEqual(run("who", "brandNew", "--flat", "--repo", self.repo), (0, ["web/new.ts:1: call(brandNew)"], ""))
        self.assertEqual(run("grep", "brandNew", "--repo", self.repo), (0, ["web/new.ts:1:call(brandNew)"], ""))
        (self.repo / "own").mkdir()  # a repository of its own: git looks into none
        git(self.repo / "own", "init", "-q")
        commit(self.repo / "own", {"a.py": "brandNew = 1\n"})
        refused = [".work", "own", "own/a.py"]
        for command in (*(c for p in refused for c in (["who", "brandNew", "--in", p], ["grep", "brandNew", p])),
                        ["grep", "brandNew", "*.tsq"]):
            with self.subTest(command):
                self.assertEqual(run(*command, "--repo", self.repo)[0], 2)

    def test_a_file_git_keeps_is_searched_though_an_ignore_rule_names_it(self):
        commit(self.repo, {"build/t[1].py": "def held(): pass\n", "build/u.py": "held()\n"})
        commit(self.repo, {".gitignore": "build/[ul]*\nbuild/t\\[1].py\n", "api/u.py": "held()\n"})
        commit(self.repo, {"build/t1.py": "held()\n"})  # no rule names it, but as a pattern the name of the one with brackets does
        (self.repo / "build/loose.py").write_text("held()\n", encoding="utf-8")  # ignored, and git does not keep it
        kept = ["build/t[1].py:1:def held(): pass", "build/u.py:1:held()"]
        free = "build/t1.py:1:held()"
        for argv, want in ((["held"], ["api/u.py:1:held()", free, *kept]), (["held", "build"], [free, *kept]), (["held", "build/u.py"], kept[1:]),
                           (["held", "build/*.py", "-l"], ["build/t1.py", "build/t[1].py", "build/u.py"]), (["held", "api"], ["api/u.py:1:held()"])):
            with self.subTest(argv):
                self.assertEqual(run("grep", *argv, "--repo", self.repo), (0, want, ""))
        flat = ["api/u.py:1: held()", "build/t1.py:1: held()", "build/t[1].py:1: def held(): pass", "build/u.py:1: held()"]
        self.assertEqual(run("who", "held", "--flat", "--repo", self.repo)[1][-4:], flat)
        self.assertEqual(run("who", "held", "--flat", "--in", "build/u.py", "--repo", self.repo), (0, flat[3:], ""))
        with folder(self.repo):  # the two that ask in another way
            self.assertIn("build/t[1].py:1  def held(): pass", run("map", "--find", "held")[1])
        self.assertIn("build/u.py", texts.known_files(self.repo))  # `kit test` and `kit section`
        with folder(self.repo / "api"):
            self.assertEqual(run("grep", "held", "../build/u.py")[1], ["../build/u.py:1:held()"])

    def test_no_hit_exits_1_and_bad_input_2(self):
        self.assertEqual(run("who", "nowhere_at_all", "--repo", self.repo), (1, ["no hits for nowhere_at_all"], ""))
        (self.repo / ".git/info/exclude").write_text("*.log\n")
        (self.repo / "run.log").write_text("value\n")  # ignored: `git grep` would say no hits
        for args, said in ((["value", "--in", "api/bb.py"], "nearest: api/b.py"), (["(", "--in", "api"], "git grep"),
                           (["value", "--in", "run.log"], "not searched: run.log: git ignores it, or it is a repository of its own; fix: one file: kit tail run.log"),
                           (["value", "-C", "-1"], "-C must be"), ([], "the following arguments")):
            with self.subTest(args=args):
                code, out, err = run("who", *args, "--repo", self.repo)
                self.assertEqual((code, out), (2, []))
                self.assertIn(said, err)

    def test_spans_that_touch_are_one_and_a_gap_keeps_them_two(self):
        self.assertEqual(who.spans([3, 8], 2, 20), [[1, 10]])
        self.assertEqual(who.spans([3, 9], 2, 20), [[1, 5], [7, 11]])
        self.assertEqual(who.spans([19], 2, 20), [[17, 20]])


class Grep(Base):
    """The argv is a list, so a quote, a `(` or an option after the text breaks nothing."""

    def setUp(self):
        super().setUp()
        commit(self.repo, {"web/g.ts": "one\nsay \"hi\"\na.b(c)\n-> d\n", "api/g.py": "a.b(c)\nx\ny\n"})

    def test_builds_its_argv_options_first_and_each_pattern_after_e(self):
        for argv, want in (
                (["x"], ["-F", "-e", "x", "--"]),
                (["x", "web", "-A", "2"], ["-F", "-A", "2", "-e", "x", "--", "web"]),  # an option after it goes first
                (["-E", "a|b", "web", "api"], ["-E", "-e", "a|b", "--", "web", "api"]),
                (["-e", "a", "-e", "b", "web"], ["-F", "-e", "a", "-e", "b", "--", "web"]),  # with -e every word is a path
                (["--", "-> d", "-i"], ["-F", "-e", "-> d", "--", "-i"]),  # after `--`, words only
                (["-w", "x", "--", "-l"], ["-F", "-w", "-e", "x", "--", "-l"]),
                (["x", "-w", "-l", "-C", "1"], ["-F", "-w", "-l", "-C", "1", "-e", "x", "--"]),
                (["-n", "x", "web"], ["-F", "-e", "x", "--", "web"])):  # `-n` from habit: always on
            with self.subTest(argv=argv):
                parser = cli.Args("grep")
                grep.options(parser)
                args = grep.parse(parser, argv)
                self.assertEqual([*grep.flags_of(args), "--", *grep.split(args)[1]], grep.ALWAYS + want)

    def test_finds_what_a_hand_quoted_git_grep_missed(self):
        for argv, want in (
                (["a.b(c)", "web/g.ts", "api/g.py"], ["api/g.py:1:a.b(c)", "web/g.ts:3:a.b(c)"]),  # fixed: no regex
                (["say \"hi\"", "web"], ["web/g.ts:2:say \"hi\""]),  # a quote is just a character
                (["x", "api/g.py", "-A", "1"], ["api/g.py:2:x", "api/g.py-3-y"]),
                (["-E", "^(one|x)$", "web/g.ts", "api/g.py"], ["api/g.py:2:x", "web/g.ts:1:one"]),
                (["-e", "one", "-e", "-> d", "web/g.ts"], ["web/g.ts:1:one", "web/g.ts:4:-> d"])):
            with self.subTest(argv=argv):
                self.assertEqual(run("grep", *argv, "--repo", self.repo), (0, want, ""))

    def test_caps_its_rows_and_cuts_a_long_line(self):
        commit(self.repo, {"web/m.ts": ("hit " + "q" * 300 + "\n") * 50})
        code, out, _ = run("grep", "hit", "--repo", self.repo)
        self.assertEqual((code, len(out), out[-1]), (0, texts.CAP, "+11 more lines (--all)"))
        self.assertEqual(max(map(len, out)), texts.WIDTH)
        self.assertTrue(out[0].endswith("…"))
        self.assertEqual(len(run("grep", "hit", "--repo", self.repo, "--all")[1]), 50)

    def test_no_hit_exits_1_and_bad_input_2(self):
        (self.repo / ".git/info/exclude").write_text("*.log\n")
        (self.repo / "run.log").write_text("x\n")
        for argv, code, said in ((["nowhere_at_all"], 1, ""), (["x", "apii"], 2, "no such path"),
                                 (["x", "run.log"], 2, "not searched: run.log"), ([], 2, "needs a text"),
                                 (["x", "--nope"], 2, "--nope")):
            with self.subTest(argv=argv):
                got, out, err = run("grep", *argv, "--repo", self.repo)
                self.assertEqual((got, out), (code, ["no hits"] if code == 1 else []))
                self.assertIn(said, err)
        with folder(self.repo / "web"):  # from a folder in it: the answer says that it looked only there
            self.assertEqual(run("grep", "LIMIT")[1], ["no hits", "(looked only in web/, the folder it was started in)"])
            self.assertEqual(run("map", "--find", "load")[1][-1], "(looked only in web/, the folder it was started in)")
            self.assertEqual(run("grep", "LIMIT", "../api")[1], ["../api/b.py:2:LIMIT = 3"])


class Map(Base):
    def put(self, files):
        for name, text in files:
            (self.dir / name).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / name).write_text(text, encoding="utf-8", newline="\n")

    def map(self, *args):
        with folder(self.dir):
            return run("map", *args)

    def test_a_file_is_outlined_with_its_line_numbers(self):
        for name, text, expected in (
                ("frame.ts", TS, ["frame.ts: 21 lines", "    3  interface Deps", "    4    load", "    8  const SHARED",
                                  "   10  class Frame", "   12    constructor", "   13    start", "   16    follow",
                                  "   19  function frameDebug"]),
                ("store.py", PY, ["store.py: 15 lines", "    2  const LIMIT", "    6  class Store", "    7    __init__",
                                  "   10    read", "   14  def _helper"]),
                ("bom.py", "\ufeffA = 1\r\n\fB = '\\d'\r\n", ["bom.py: 2 lines", "    1  const A", "    2  const B"]),
                ("plan.md", "# A\n\n## B\nx\n", ["plan.md: 4 lines, 12 B", "    1      12  # A", "    3       7    ## B"]),
                ("bad.py", "def (:\n", ["bad.py: 1 lines", "  no outline, it does not parse: "]),
                ("index.ts", 'export { a as b } from "./a";\nexport type {\n  C,\n} from "./c";\nexport * from "./d";\n'
                             "export const { e, f: g } = x;\nexport default h;\nexport var i = 1;\nnamespace J {}\n", [
                                 "index.ts: 9 lines", '    1  export { a as b } from "./a";', '    2  export type { C, } from "./c";',
                                 '    5  export * from "./d";', "    6  export const { e, f: g } = x;", "    7  export default h;",
                                 "    8  var i", "    9  namespace J"]),
                ("four.ts", "class A {\n    /** x */\n    go(): void {\n        run();\n    }\n    on = async (x: T) => {\n    };\n"
                            "    n = (1 + 2) * 3;\n}\n", ["four.ts: 9 lines", "    1  class A", "    3    go", "    6    on"]),
                ("x.sql", "select 1\n", ["x.sql: 1 lines", "  no outline: only .ts, "])):
            with self.subTest(name):
                self.put([(name, text)])
                code, out, err = self.map(name)
                self.assertEqual((code, err, len(out)), (0, "", len(expected)))
                self.assertEqual([row[:len(want)] if name in ("bad.py", "x.sql") else row for row, want in zip(out, expected)],
                                 expected)

    def test_a_folder_lists_each_source_file_with_its_exports_and_leaves_tests_out(self):
        self.put([("dist/frame.ts", TS), ("dist/store.py", PY), ("dist/frame.test.ts", TS), ("dist/node_modules/x.ts", TS),
                  ("dist/bad.py", "def (:\n")])  # the folder itself may bear a name that is skipped below it
        code, out, _ = self.map(str(self.dir / "dist"))
        self.assertEqual((code, out[1:]), (0, ["frame.ts 21: Deps, Frame, frameDebug", "store.py 15: LIMIT, Store"]))
        self.assertTrue(out[0].startswith("bad.py 1: (does not parse: "), out)
        self.put([("index/a.ts", 'export { a as b, c } from "./a";\nexport * as d from "./d";\nexport * from "./e";\n'),
                  ("tests/test_a.py", "def helper():\n    pass\n")])
        self.assertEqual(self.map("index")[1], ['a.ts 3: b, c, d, * from "./e"'])
        self.assertEqual(self.map("tests")[:2], (0, ["test_a.py 2: helper"]))  # a folder of tests alone is not empty
        self.assertEqual(self.map("r/docs")[0], 1)

    def test_a_big_folder_is_cut_and_says_how_much_is_left_out(self):
        self.put([(f"big/m{k:03}.py", "A = 1\n") for k in range(120)])
        out = self.map("big")[1]
        self.assertEqual((len(out), out[-1]), (100, "+21 more files (--all, or name a folder in it)"))
        self.assertEqual(len(self.map("big", "--all")[1]), 120)

    def test_find_names_each_symbols_file_line_and_declaration_and_says_when_one_is_unknown(self):
        long_ts = TS + "\nexport function wide(\n  a: number,\n  b: string,\n): void {}\n"
        self.put([("f/src/frame.ts", long_ts), ("f/tools/docs/store.py", PY), ("f/node_modules/x.ts", TS), ("f/bad.py", "def (:\n")])
        with folder(self.dir / "f"):
            code, out, _ = run("map", "--find", "Frame", "start", "Store.read", "wide", "LIMIT", "Fram", "nope")
        self.assertEqual(code, 1)  # a symbol was not found
        self.assertEqual(out if selftest.loose(self.dir) else out[:-1], [  # in a repository a last row says that only this folder of it was searched
            "src/frame.ts:10  export class Frame {",
            "src/frame.ts:13  (Frame) async start(): Promise<void> {",
            "tools/docs/store.py:10  (Store) async def read(self):",
            "src/frame.ts:23  export function wide( a: number, b: string, ): void {}",
            "tools/docs/store.py:2  LIMIT = 3",
            "Fram: not found among the declarations (close: Frame, frameDebug); every place it stands in: kit who Fram",
            "nope: not found among the declarations; every place it stands in: kit who nope",
            "+1 files do not parse, what they declare is not known: bad.py",
        ])
        self.assertTrue(run("map", "--find", "$el")[1][0].endswith("kit who '$el'"))  # a shell takes a bare `$el` for its own

    def test_find_sees_what_stands_deeper_and_what_is_only_passed_on(self):
        self.put([("f/a.py", "def out():\n    def inner():\n        pass\n\n\nif out:\n    def late(): pass\ntry:\n    class Top:\n"
                             "        def m(self): pass\nexcept Err:\n    pass\n"),
                  ("f/real.ts", "export function both() {}\n"), ("f/index.ts", 'export { both, x as only } from "./real";\n')])
        with folder(self.dir / "f"):
            code, out, err = run("map", "--find", "inner", "late", "Top.m", "both", "only")
            self.assertEqual((code, out if selftest.loose(self.dir) else out[:-1], err), (0, [
                "a.py:2  (out) def inner():", "a.py:7  def late(): pass", "a.py:10  (Top) def m(self): pass",
                "real.ts:1  export function both() {}", 'index.ts:1  export { both, x as only } from "./real";'], ""))

    def test_a_missing_path_exits_2_with_the_nearest(self):
        self.put([("frame.ts", TS)])
        for args, said in ((["fraem.ts"], "frame.ts"), ([], "needs a file or a folder"), (["x", "--find", "y"], "together")):
            with self.subTest(args=args):
                code, out, err = self.map(*args)
                self.assertEqual((code, out), (2, []))
                self.assertIn(said, err)


class Section(Base):
    def setUp(self):
        super().setUp()
        self.first = commit(self.repo, {"docs/PLANNING.md": DOC, "docs/specs/a-job.md": "# A job\n\n## Goal\nit works\n",
                                        "docs/one/same.md": "# 1\n", "docs/two/same.md": "# 2\n"})

    def section(self, *args):
        return run("section", *args, "--repo", self.repo)

    def test_one_section_by_its_number_its_text_a_part_of_it_or_a_rule(self):
        def part(a, z):
            rows = DOC.split("\n")[a - 1:z]
            return [f"docs/PLANNING.md:{a}-{z} ({len(chr(10).join(rows)) + 1} B)", *rows]
        goal = part(3, 12)
        for ref, want in (("1", goal), ("Goal", goal), ("1. goal", goal), ("## 1. Goal", goal),
                          ("1.1", part(6, 12)),
                          ("notes", part(19, 20)),
                          ("rule 2", ["docs/PLANNING.md:15-16 (rule 2.)", "2. second,", "   and its second line"]),
                          ("3", ["docs/PLANNING.md:17-17 (rule 3.)", "3. third"])):
            with self.subTest(ref):
                self.assertEqual(self.section("docs/PLANNING.md", ref), (0, want, ""))

    def test_several_or_none_give_the_headings_to_choose_from(self):
        two = ["   13      65    ## 2. Steps", "   19      22    ## Notes on steps"]
        code, out, _ = self.section("docs/PLANNING.md", "step")
        self.assertEqual((code, out), (1, ["docs/PLANNING.md: 'step' names 2 sections:", *two]))
        code, out, _ = self.section("docs/PLANNING.md", "nothing")
        self.assertEqual((code, out[0], len(out)), (1, "docs/PLANNING.md: no section 'nothing'; its headings:", 6))
        self.assertEqual(out[4:], two)

    def test_without_a_heading_it_lists_them_with_line_and_size(self):
        code, out, _ = self.section("docs/PLANNING.md")
        self.assertEqual((code, out[0], len(out)), (0, f"docs/PLANNING.md: 20 lines, {len(DOC)} B", 6))

    def test_a_short_name_finds_the_doc_and_a_file_needs_no_repository(self):
        for name, head in (("planning", "docs/PLANNING.md:"), ("a-job", "docs/specs/a-job.md:"), ("PLANNING.md", "docs/PLANNING.md:"),
                           ("a-job#goal", "docs/specs/a-job.md:3-4")):
            with self.subTest(name):
                code, out, err = self.section(name)
                self.assertEqual(code, 0, err)
                self.assertTrue(out[0].lower().startswith(head.lower()), out[0])  # a disk may not tell PLANNING from planning
        loose = self.dir / "loose.md"
        loose.write_bytes(b"\xef\xbb\xbf# A\r\n\r\n## B\r\nx\r\n")
        self.assertEqual(run("section", loose, "b"), (0, [f"{loose.as_posix()}:3-4 (7 B)", "## B", "x"], ""))

    def test_with_repo_that_projects_own_docs_folder_counts(self):
        commit(self.repo, {".kit/kit.json": '{"docs_folder": "notes/"}', "notes/how.md": "# How\n\n## Goal\nyes\n"})
        was = os.getcwd()
        self.assertEqual(self.section("how", "goal")[:2], (0, ["notes/how.md:3-4 (12 B)", "## Goal", "yes"]))
        self.assertEqual(os.getcwd(), was)

    def test_a_name_of_two_docs_or_of_none_exits_2_and_names_some(self):
        for name, said in (("same", "docs/one/same.md, docs/two/same.md"), ("docs/PLANING.md", "nearest: docs/PLANNING.md")):
            with self.subTest(name):
                code, out, err = self.section(name)
                self.assertEqual((code, out), (2, []))
                self.assertIn(said, err)

    def test_several_in_one_call(self):
        plan, job = self.section("docs/PLANNING.md", "2")[1], self.section("a-job", "goal")[1]
        self.assertEqual(self.section("--section", "docs/PLANNING.md#2", "--section", "a-job#goal"), (0, [*plan, *job], ""))
        self.assertEqual(self.section("docs/PLANNING.md", "2", "--toc", "a-job")[1], [*plan, *self.section("a-job")[1]])
        code, out, _ = self.section("--section", "a-job#nope", "--section", "docs/PLANNING.md#2")
        self.assertEqual((code, out[-len(plan):]), (1, plan))  # one is not there: the other is shown all the same
        for argv in ([], ["--section", "a-job"], ["--section", "#goal"]):
            with self.subTest(argv=argv):
                self.assertEqual(self.section(*argv)[:2], (2, []))

    def test_it_reads_a_revision(self):
        commit(self.repo, {"docs/specs/a-job.md": "# A job\n\n## Goal\nchanged\n"})
        git(self.repo, "rm", "-q", "docs/PLANNING.md")
        self.assertEqual(self.section("a-job", "goal", "--rev", self.first)[1][-1], "it works")
        self.assertEqual(self.section("a-job", "goal")[1][-1], "changed")
        self.assertEqual(self.section("docs/PLANNING.md", "2", "--rev", self.first)[0], 0)
        self.assertIn("not a revision: nope", self.section("a-job", "--rev", "nope")[2])


class Help(unittest.TestCase):
    def test_each_command_says_how_it_is_used(self):
        for command in cli.HOW:
            with self.subTest(command):
                code, out, _ = run(command, "--help")
                self.assertEqual((code, out[0]), (0, cli.HOW[command]))


if __name__ == "__main__":
    unittest.main()
