"""`tools/work/lk.py`: look, tail and samediff on tiny files and git repositories made in the test."""
import contextlib
import importlib.util
import io
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("lk", Path(__file__).resolve().parents[1] / "lk.py")
lk = importlib.util.module_from_spec(SPEC)
sys.modules["lk"] = lk
SPEC.loader.exec_module(lk)

A_TS = "".join(f"line {k}\n" for k in range(1, 11))
B_PY = '''"""doc"""
LIMIT = 3


def load(path):
    value = path.read()
    return value


class Store:
    def save(self, value):
        x = 1
        return value
'''
MANY = {f"web/m{k:02}.ts": "hit a\nhit b\n" for k in range(35)}  # 70 hits in 35 files
LEFT = " more hits in {} file(s) (--all, or narrow with --in; --count: hits per file)"


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = lk.main([str(a) for a in argv])
    return code, out.getvalue().splitlines(), err.getvalue()


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", "-c",
                           "core.autocrlf=false", *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, files, message="c"):
    for rel, body in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body.encode("utf-8"))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.repo = self.dir / "r"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        commit(self.repo, {"web/a.ts": A_TS, "api/b.py": B_PY, "docs/x.md": "# x\n\none\n"})

    def tearDown(self):
        self.tmp.cleanup()

    def branch(self, name, files):
        git(self.repo, "checkout", "-q", "-b", name)
        sha = commit(self.repo, files)
        git(self.repo, "checkout", "-q", "main")
        return sha


class Tail(Base):
    def test_numbers_the_last_lines_cuts_a_long_one_and_reads_a_bad_byte(self):
        path = self.dir / "x.log"
        lines = [f"line {k}" for k in range(1, 50)] + ["y" * 500]
        path.write_bytes(("\n".join(lines) + "\n").encode("utf-8") + b"\xff bad\n\n")
        code, out, _ = run("tail", path, "-n", "4")
        self.assertEqual(code, 0)
        self.assertEqual(out, [f"{path}: lines 49-52 of 52", "49: line 49", "50: " + "y" * (lk.WIDTH - 1) + "…",
                               "51: � bad", "52: "])

    def test_by_default_shows_the_cap_and_says_where_it_starts(self):
        path = self.dir / "x.log"
        path.write_text("".join(f"l{k}\n" for k in range(1, 61)), encoding="utf-8")
        code, out, _ = run("tail", path)
        self.assertEqual((code, len(out), out[0]), (0, lk.CAP + 1, f"{path}: lines 21-60 of 60"))
        _, every, _ = run("tail", path, "--all")
        self.assertEqual((len(every), every[1]), (61, "1: l1"))

    def test_grep_shows_the_last_matches_and_counts_the_rest(self):
        path = self.dir / "x.log"
        path.write_text("".join(f"line {k}\n" for k in range(1, 30)), encoding="utf-8")
        self.assertEqual(run("tail", path, "-n", "2", "--grep", r"line 1\d"), (0, [
            f"{path}: the last 2 of 10 lines matching /line 1\\d/ (8 earlier: -n 10)", "18: line 18", "19: line 19"], ""))

    def test_an_empty_file_says_so(self):
        path = self.dir / "e.log"
        path.write_bytes(b"")
        self.assertEqual(run("tail", path), (0, [f"{path}: empty"], ""))

    def test_bad_input_exits_2(self):
        (self.dir / "x.log").write_text("a\n", encoding="utf-8")
        for args, said in ((["x.lgo"], "nearest: "), (["x.log", "--grep", "("], "bad --grep")):
            with self.subTest(args=args):
                code, out, err = run("tail", self.dir / args[0], *args[1:])
                self.assertEqual((code, out), (2, []))
                self.assertIn(said, err)

    def test_nearest_puts_a_file_of_the_same_name_first(self):
        found = lk.nearest("web/src/board/client.ts", ["web/src/x.ts", "web/src/api/client.ts", "web/src/board/clients.ts"])
        self.assertEqual(found[0], "web/src/api/client.ts")
        self.assertIn("web/src/board/clients.ts", found)


class Look(Base):
    def test_groups_hits_by_file_under_their_declaration_and_merges_windows(self):
        commit(self.repo, {"web/a.ts": "export function draw(value: number) {\n  return value;\n}\n"})
        code, out, _ = run("look", "value", "--repo", self.repo, "-C", "1")
        self.assertEqual(code, 0)
        at = out.index("== api/b.py (4 hits)")
        self.assertEqual(out[at + 1:at + 13], [
            "  -- def load (:5)", "      5  def load(path):", "      6>     value = path.read()", "      7>     return value",
            "      8  ", "  -- class Store (:10)", "     10  class Store:", "     11>     def save(self, value):",
            "     12          x = 1", "     13>         return value", "== web/a.ts (2 hits)", "  -- function draw (:1)"])

    def test_a_symbol_gives_its_declaration_first(self):
        code, out, _ = run("look", "save", "--repo", self.repo, "-C", "0")
        self.assertEqual(code, 0)
        self.assertEqual(out, ["defined api/b.py:11  (Store) def save(self, value):", "== api/b.py (1 hits)",
                               "  -- Store.save (:11)", "     11> def save(self, value):"])

    def test_in_narrows_and_a_pattern_may_start_with_a_dash(self):
        commit(self.repo, {"web/d.ts": "a\n-> b\n"})
        self.assertEqual(run("look", "-> b", "--repo", self.repo, "--in", "web", "-C", "0"),
                         (0, ["== web/d.ts (1 hits)", "      2> -> b"], ""))
        self.assertEqual(run("look", "line 2", "--repo", self.repo, "--in", "web/a.ts", "-C", "0"),
                         (0, ["== web/a.ts (1 hits)", "      2> line 2"], ""))

    def test_caps_each_mode_and_counts_the_hits_it_left_out(self):
        commit(self.repo, MANY)
        for mode, cap, first, left, every in (
                ([], lk.CAP, [f"      2  web/m{k:02}.ts" for k in range(10)] + ["+25 files"], "+52" + LEFT.format(26), 105),
                (["--flat"], lk.FLAT, ["web/m00.ts:1: hit a", "web/m00.ts:2: hit b"], "+41" + LEFT.format(21), 70),
                (["--count"], lk.FLAT, [f"      2  web/m{k:02}.ts" for k in range(29)],
                 "+12 more hits in 6 file(s) (--all, or narrow with --in)", 35)):
            with self.subTest(mode=mode):
                code, out, _ = run("look", "hit", "--repo", self.repo, *mode)
                self.assertEqual((code, len(out), out[:len(first)], out[-1]), (0, cap, first, left))
                self.assertEqual(len(run("look", "hit", "--repo", self.repo, *mode, "--all")[1]), every)

    def test_cuts_a_long_line_and_a_capped_answer_under_4_kb(self):
        commit(self.repo, {"web/min.js": ("q" * 5000 + "\n") * 60})
        for mode in ([], ["--flat"], ["--count"]):
            with self.subTest(mode=mode):
                code, out, _ = run("look", "q+", "--repo", self.repo, *mode)
                self.assertEqual(code, 0)
                self.assertLessEqual(max(map(len, out)), lk.WIDTH)
                self.assertLess(len("\n".join(out).encode("utf-8")), 4096)
                if mode != ["--count"]:  # one row of 60 hits: nothing to cut
                    self.assertTrue(any(len(line) == lk.WIDTH and line.endswith("…") for line in out))
                    self.assertRegex(out[-1], r"\+\d+" + re.escape(LEFT.format(1)))

    def test_no_hit_exits_1_and_bad_input_2(self):
        self.assertEqual(run("look", "nowhere_at_all", "--repo", self.repo), (1, ["no hits for nowhere_at_all"], ""))
        (self.repo / "run.log").write_text("value\n")  # untracked: `git grep` would say no hits
        for args, said in ((["value", "--in", "api/bb.py"], "nearest: api/b.py"), (["(", "--in", "api"], "git grep"),
                           (["value", "--in", "run.log"], "not tracked: run.log; a log: lk tail")):
            with self.subTest(args=args):
                code, out, err = run("look", *args, "--repo", self.repo)
                self.assertEqual((code, out), (2, []))
                self.assertIn(said, err)

    def test_windows_that_touch_are_one_and_a_gap_keeps_them_two(self):
        self.assertEqual(lk.windows([3, 8], 2, 20), [[1, 10]])
        self.assertEqual(lk.windows([3, 9], 2, 20), [[1, 5], [7, 11]])
        self.assertEqual(lk.windows([19], 2, 20), [[17, 20]])


class SameDiff(Base):
    def merged(self, tested_files, main_files):
        """A branch tested at its first commit, main moved by `main_files`, then main merged into the branch."""
        tested = self.branch("feat", tested_files)
        commit(self.repo, main_files)
        git(self.repo, "checkout", "-q", "feat")
        git(self.repo, "merge", "-q", "--no-edit", "main")
        new = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "main")
        return tested, new

    def test_same_when_main_moved_another_file(self):
        tested, new = self.merged({"web/a.ts": A_TS.replace("line 2\n", "line two\n")}, {"web/c.ts": "c\n"})
        code, out, _ = run("samediff", tested, new, "--repo", self.repo)
        self.assertEqual((code, len(out)), (0, 1))
        self.assertRegex(out[0], r"^SAME \d+ [0-9a-f]{12}$")

    def test_different_when_main_moved_the_same_file(self):
        tested, new = self.merged({"web/a.ts": A_TS.replace("line 2\n", "line two\n")},
                                  {"web/a.ts": A_TS.replace("line 5\n", "line five\n")})  # inside the change's context
        code, out, _ = run("samediff", tested, new, "--repo", self.repo)
        self.assertEqual(code, 1)
        self.assertRegex(out[0], r"^DIFFERENT a=\d+/[0-9a-f]{12} b=\d+/[0-9a-f]{12} first: web/a\.ts$")

    def test_different_after_a_new_change_and_reads_only_its_paths(self):
        tested, _ = self.merged({"web/a.ts": A_TS.replace("line 2\n", "line two\n")}, {"docs/x.md": "# y\n"})
        git(self.repo, "checkout", "-q", "feat")
        newer = commit(self.repo, {"api/b.py": B_PY + "\nEXTRA = 1\n"})
        code, out, _ = run("samediff", tested, newer, "--repo", self.repo)
        self.assertEqual(code, 1)
        self.assertTrue(out[0].endswith("first: api/b.py"), out)
        self.assertEqual(run("samediff", tested, newer, "--repo", self.repo, "--paths", "web")[0], 0)

    def test_a_change_of_the_same_size_differs_by_its_bytes(self):
        tested = self.branch("feat", {"web/a.ts": A_TS.replace("line 2\n", "line X\n")})
        git(self.repo, "checkout", "-q", "feat")
        new = commit(self.repo, {"web/a.ts": A_TS.replace("line 2\n", "line Y\n")})
        git(self.repo, "checkout", "-q", "main")
        code, out, _ = run("samediff", tested, new, "--repo", self.repo)
        a, b = re.fullmatch(r"DIFFERENT a=(\d+)/\w+ b=(\d+)/\w+ first: web/a\.ts", out[0]).groups()
        self.assertEqual((code, a), (1, b))

    def test_an_unknown_sha_exits_2(self):
        code, out, err = run("samediff", "nope", "main", "--repo", self.repo)
        self.assertEqual((code, out), (2, []))
        self.assertIn("unknown", err)


if __name__ == "__main__":
    unittest.main()
