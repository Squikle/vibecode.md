"""`tools/work/review-pack.py`: the capped `.work/<id>/pack.md` pages a reviewer reads first: the head's gate line and
reds, commits and diffstat, the builder's report and its What/Try, the spec, the ROADMAP/BACKLOG rows naming the
batch, a map row per touched file, and the diffs over pages. Every test builds a scratch repository; nothing calls a
model or the network. Run: python3 -I -X utf8 -m unittest discover -s tools/work/tests."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORK_DIR = Path(__file__).resolve().parents[1]
# deployed, map.py sits beside the script; in the kit's templates it comes from the always layer
MAP = next(p for p in (WORK_DIR / "map.py", WORK_DIR.parents[2] / "always/tools/work/map.py") if p.exists())
KEPT = next(p for p in (WORK_DIR / "kept_tests.py", WORK_DIR.parents[2] / "always/tools/work/kept_tests.py") if p.exists())
COPY = SCRIPT = pack = None  # setUpModule's: a scratch tools/work, so a `-k` run that picks none leaks no folder


def setUpModule():
    global COPY, SCRIPT, pack
    COPY = Path(tempfile.mkdtemp()) / "tools" / "work"
    COPY.mkdir(parents=True)
    shutil.copy2(WORK_DIR / "review-pack.py", COPY)
    shutil.copy2(MAP, COPY)
    shutil.copy2(WORK_DIR / "weak_tests.py", COPY)  # the pack's test-diff part
    shutil.copy2(WORK_DIR / "pack_pages.py", COPY)
    shutil.copy2(KEPT, COPY)  # the existing tests a branch edits
    shutil.copy2(KEPT.with_name("test_parse.py"), COPY)  # what kept_tests.py reads a test file with
    SCRIPT = COPY / "review-pack.py"
    spec = importlib.util.spec_from_file_location("review_pack", SCRIPT)
    pack = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pack)


def tearDownModule():
    shutil.rmtree(COPY.parents[1], ignore_errors=True)


ROADMAP = ("# roadmap\n\n| | Batch | What you get | Try |\n|---|---|---|---|\n"
           "| x | `rp-batch` [#9] | the pack | run it |\n| y | `other` [#8] | not this | no |\n")
BACKLOG = "# backlog\n\n| # | Batch | Area |\n|---|---|---|\n| 3 | `rp-batch` The pack | Upkeep |\n| 4 | `other` | x |\n"
TOOLS_MAP = "# The map\n\n| Area | File | Job |\n|---|---|---|\n| T | `tools/a.py` | the a tool: one and two |\n"
A_PY = "def one():\n    return 1\n\n\ndef two():\n    return 2\n\n\nclass Three:\n    def go(self):\n        return 3\n"
REPORT = ("## rp-batch\n\nintro line\n\n### What changed\n- the pack is one file\n\n### Try on the board\n"
          "- run review-pack.py\n\n### Skipped\n- the long part nobody needs\n")
GATE = "GATE %s KNOWN-RED 1m15s | unit ok | api 9/1"  # the status line the kit's gate.py writes as `line`


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def write(root: Path, path: str, text: str) -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(text, encoding="utf-8", newline="\n")


class Scratch(unittest.TestCase):
    """A repository with `main` and the branch `rp-batch` (two commits: a small change to `tools/a.py`'s `two`, many
    spread changes to the 400-line `tools/big.py`, a new doc), and a `.work` with the report and the head's gate."""

    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.repo, self.work = repo, work = tmp / "repo", tmp / "work"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        for key, value in (("user.email", "t@t"), ("user.name", "t"), ("core.autocrlf", "false")):
            git(repo, "config", key, value)
        write(repo, "docs/ROADMAP.md", ROADMAP)
        write(repo, "docs/BACKLOG.md", BACKLOG)
        write(repo, "docs/architecture/tools.md", TOOLS_MAP)
        write(repo, "tools/a.py", A_PY)
        write(repo, "docs/specs/rp-batch.md", "# rp-batch\n\n## What must be true\n- one pack\n\n## How\n- skip me\n")
        write(repo, "tools/big.py", "".join(f"def f{i}():\n    return {i}\n\n\n" for i in range(100)))
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "base")
        git(repo, "checkout", "-q", "-b", "rp-batch")
        write(repo, "tools/a.py", A_PY.replace("return 2", "return 22"))
        git(repo, "commit", "-qam", "rp-batch: two says 22")
        write(repo, "tools/big.py", "".join(f"def f{i}():\n    return {i * (7 if i % 3 == 0 else 1)}\n\n\n"
                                            for i in range(100)))
        write(repo, "docs/new.md", "# new\n\nwords\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "rp-batch: big moves, a new doc")
        self.head = git(repo, "rev-parse", "HEAD")
        write(work, "rp-batch/report.md", REPORT)
        write(work, f"ci/{self.head[:8]}.json", json.dumps({
            "sha": self.head, "verdict": "KNOWN-RED", "line": GATE % self.head[:8], "parts": [
            {"name": "unit", "passed": 1, "failed": 0},
            {"name": "api", "machine": "dev", "passed": 9, "failed": 1,
             "reds": [{"id": "tests/test_x.py::test_y", "why": "listed", "error": "assert 2 == 0"}]}]}))

    def run_pack(self, branch: str = "rp-batch", *extra: str, base: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", "-X", "utf8", str(SCRIPT), branch, *(["--base", "main"] if base else []),
                               "--repo", str(self.repo), "--work", str(self.work), *extra],
                              capture_output=True, text=True, encoding="utf-8")

    def make(self, *extra: str) -> tuple[subprocess.CompletedProcess, str]:
        done = self.run_pack("rp-batch", *extra)
        out = self.work / "rp-batch" / "pack.md"
        return done, out.read_text(encoding="utf-8") if out.exists() else ""

    def pages(self) -> list[str]:
        folder = self.work / "rp-batch"
        names = ["pack.md", *sorted((p.name for p in folder.glob("pack-*.md")), key=lambda n: int(n[5:-3]))]
        return [(folder / n).read_text(encoding="utf-8") for n in names if (folder / n).exists()]


class Contents(Scratch):
    def test_the_pack_holds_gate_commits_diffstat_report_spec_rows_map_and_diff(self):
        done, text = self.make()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(done.stdout.startswith(f"PACK rp-batch {self.head[:8]}") and "pack.md" in done.stdout)
        s8 = self.head[:8]
        for part in (GATE % s8, f"red api/dev tests/test_x.py::test_y listed: assert 2 == 0",
                     "rp-batch: two says 22", "rp-batch: big moves, a new doc", "3 files changed",
                     str(self.work / "rp-batch" / "report.md"), "- the pack is one file", "- run review-pack.py",
                     "## Spec: docs/specs/rp-batch.md\n- one pack", "| x | `rp-batch` [#9] | the pack | run it |",
                     "| 3 | `rp-batch` The pack | Upkeep |", "tools/a.py 11: one, two, Three", "touched: two",
                     "job: the a tool: one and two", "-    return 2\n+    return 22"):
            with self.subTest(present=part):
                self.assertIn(part, text)
        for part in ("the long part nobody needs", "skip me", "`other`", "uncommitted"):
            with self.subTest(absent=part):
                self.assertNotIn(part, text)

    def test_with_no_base_the_pack_measures_from_local_main(self):
        done = self.run_pack(base=False)  # there is no `origin/main` at all
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"`rp-batch` {self.head[:8]} on main (merge base",
                      (self.work / "rp-batch" / "pack.md").read_text(encoding="utf-8"))

    def test_the_gate_line_comes_from_the_newest_result_or_says_how_to_get_one(self):
        """`.json` and `.only.json` both there: the newer one's; a result with no `line` (an older gate) gets one."""
        s8, ci = self.head[:8], self.work / "ci"
        full, only = ci / f"{s8}.json", ci / f"{s8}.only.json"
        write(self.work, f"ci/{s8}.only.json", json.dumps({"sha": self.head, "verdict": "GREEN", "parts": []}))
        for newer, older, says in ((only, full, f"GATE {s8} GREEN\n({only})"), (full, only, f"{GATE % s8}\n({full})")):
            os.utime(older, (1_700_000_000, 1_700_000_000))
            os.utime(newer, (1_700_000_100, 1_700_000_100))
            with self.subTest(newer=newer.name):
                self.assertIn(says, self.make()[1])
        full.unlink()
        only.unlink()
        _, text = self.make()
        self.assertIn(f"no gate result for {s8}: `python3 tools/ci/gate.py run {s8}`", text)

    def test_uncommitted_files_in_the_branch_s_worktree_are_named(self):
        write(self.repo, "tools/scratch.py", "x = 1\n")
        _, text = self.make()
        self.assertIn("1 uncommitted files in ", text.split("## Builder report", 1)[0])

    def test_a_weaker_test_diff_is_named_before_the_commits(self):
        """the test diff's signs of a weaker test, by `weak_tests.py`, up top: a test gone, a skip added, an
        assertion dropped, an expected value edited; a test file with none is only counted."""
        git(self.repo, "checkout", "-q", "main")
        tests = ("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(1, 1)\n"
                 "        self.assertEqual(2, 2)\n\n    def test_b(self):\n        self.assertEqual(3, 3)\n")
        write(self.repo, "tests/test_m.py", tests)
        write(self.repo, "tests/test_n.py", "def test_n():\n    assert 1\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "tests")
        git(self.repo, "checkout", "-q", "rp-batch")
        git(self.repo, "merge", "-q", "--no-edit", "main")
        write(self.repo, "tests/test_m.py", tests.replace("    def test_a", "    @unittest.skip('slow')\n    def test_a")
              .replace("        self.assertEqual(2, 2)\n", "").replace("\n    def test_b(self):\n        self.assertEqual(3, 3)\n", "")
              .replace("assertEqual(1, 1)", "assertEqual(1, 9)"))
        write(self.repo, "tests/test_n.py", "def test_n():\n    assert 1\n    assert 2\n")
        git(self.repo, "commit", "-qam", "rp-batch: tests")
        _, text = self.make()
        top = text.split("## Commits", 1)[0]
        self.assertIn("## Test-diff highlight", top)
        for part in ("- `tests/test_m.py`: 3 assertion line(s) out, 1 in", "tests gone: `test_b`",
                     "skip or focus added: `tests/test_m.py:5` `@unittest.skip('slow')`",
                     "assertion dropped (3 out, 1 in): base line 7 `self.assertEqual(2, 2)`",
                     "assertion edited: base line 6 `self.assertEqual(1, 1)` -> `tests/test_m.py:7` `self.assertEqual(1, 9)`",
                     "- no sign in 1 other test file(s) (1 assertion line(s) in, 0 out)"):
            with self.subTest(part=part):
                self.assertIn(part, top)

    def test_each_existing_test_and_gate_file_edited_is_shown_whole_before_the_report(self):
        """An existing test file the branch edits and a gate list go in whole above the report, over pages when long;
        a test file only grown by new tests (audit 2026-12-21 F7) and a new one stay in the diff's order."""
        git(self.repo, "checkout", "-q", "main")
        write(self.repo, "tests/test_m.py", "def test_m():\n    assert 1 == 1\n")
        write(self.repo, "tests/test_g.py", "def test_g():\n    assert 1\n")
        write(self.repo, "tools/ci/known-reds.json", '{"reds": []}\n')
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "tests")
        git(self.repo, "checkout", "-q", "rp-batch")
        git(self.repo, "merge", "-q", "--no-edit", "main")
        write(self.repo, "tests/test_m.py", "def test_m():\n    assert 1 in (1, 2)\n" + "".join(
            f"# note {i}\n" for i in range(300)))
        write(self.repo, "tests/test_g.py", "def test_g():\n    assert 1\n\n\ndef test_h():\n    assert 2\n")
        write(self.repo, "tests/test_new.py", "def test_new():\n    assert 3\n")
        write(self.repo, "tools/ci/known-reds.json", '{"reds": [{"part": "unit", "test": "t::m"}]}\n')
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "rp-batch: tests edited")
        self.make("--cap", "3000")
        text = "".join(self.pages())
        top = text.split("## Builder report", 1)[0]
        self.assertIn("## Existing tests & gates modified", top)
        for part in ("### tests/test_m.py: 1 assertion line(s) out, 1 in", "-    assert 1 == 1", "+# note 299",
                     "### tools/ci/known-reds.json: 0 assertion line(s) out, 0 in", '+{"reds": [{"part": "unit"'):
            with self.subTest(part=part):
                self.assertIn(part, top)
        self.assertNotIn("### tests/test_g.py", top)
        self.assertNotIn("### tests/test_new.py", top)
        self.assertEqual(text.count("### tests/test_m.py"), 1 + text.count("### tests/test_m.py: 1 assertion line(s) "
                                                                            "out, 1 in (continued)"))


class Paging(Scratch):
    def test_each_code_diff_is_whole_by_default_and_its_hunks_alone_only_with_big(self):
        _, whole = self.make()
        self.assertIn("def f4():", whole.split("### tools/big.py", 1)[1])
        self.assertIn("+    return 693", whole)
        self.assertNotIn("hunks only", whole)
        self.assertIn("1 page", whole.splitlines()[1])
        _, text = self.make("--big", "20")
        big = text.split("### tools/big.py", 1)[1].split("\n### ", 1)[0]
        self.assertIn("hunks only", big)
        self.assertNotIn("def f4():", big)

    def test_the_code_runs_on_over_pages_and_a_test_past_the_room_is_its_stat_line(self):
        """A pack that leaves out code sends the reviewer back to read it: the code goes in whole over pages; a test
        or doc goes in where it fits, else as its stat line. A shorter pack drops the old pages and nothing else."""
        write(self.repo, "tests/test_big.py", "".join(f"def test_{i}():\n    assert {i}\n\n\n" for i in range(150)))
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "rp-batch: many tests")
        done, _ = self.make("--cap", "1500")
        got = self.pages()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertGreaterEqual(len(got), 2)
        self.assertIn(f"in {len(got)} pages", done.stdout)
        for n, page in enumerate(got, 1):
            with self.subTest(page=n):
                self.assertLessEqual(len(page), 1500)
        self.assertIn(f"{len(got)} pages (`pack.md`, then `pack-2.md` .. `pack-{len(got)}.md`", got[0])
        self.assertTrue(got[1].startswith("# Review pack: `rp-batch` "))
        self.assertIn(f"page 2 of {len(got)}", got[1].splitlines()[0])
        code = "".join(got)
        self.assertIn("### tools/big.py (+33 -33) (continued)", code)
        for i in range(3, 100, 3):  # every changed line of the code's diff, over the pages
            self.assertIn(f"+    return {i * 7}\n", code)
        self.assertNotIn("+def test_149():", code)
        self.assertIn("- `tests/test_big.py` +600 -0: `git diff main...rp-batch -- tests/test_big.py`", got[-1])
        write(self.work, "rp-batch/pack-notes.md", "a builder's own file\n")
        self.make()
        self.assertFalse((self.work / "rp-batch" / "pack-2.md").exists())
        self.assertTrue((self.work / "rp-batch" / "pack-notes.md").exists())

    def test_the_diffstat_report_and_spec_are_whole_past_a_diff_line_s_length(self):
        """Each is many lines: only a single line is cut at `LINE`, never the part as one line."""
        for i in range(40):
            write(self.repo, f"tools/many/m{i:02}.py", f"X = {i}\n")
        rules = "".join(f"{n}. rule number {n} says this and that, at some length.\n" for n in range(40))
        write(self.repo, "docs/specs/rp-batch.md", f"# rp-batch\n\n## What must be true\n{rules}\n## How\n- skip me\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "rp-batch: many files")
        write(self.work, "rp-batch/report.md", REPORT.replace("- the pack is one file", "- a long line\n" * 150))
        self.assertGreater(len(rules), pack.LINE)
        _, text = self.make()
        self.assertIn("tools/many/m39.py", text.split("## Builder report", 1)[0])
        self.assertIn("44 files changed", text)
        for part in ("39. rule number 39", "- run review-pack.py"):
            with self.subTest(part=part):
                self.assertIn(part, text)
        self.assertNotIn("(cut)", text)


class Folder(Scratch):
    def test_the_report_is_found_by_its_title_when_the_id_is_not_the_branch(self):
        (self.work / "rp-batch").rename(self.work / "RPB")
        write(self.work, "RPB/report.md", "# RPB report: the pack (branch `rp-batch`)\n\n## Done\n- packed\n")
        done = self.run_pack()
        self.assertEqual(done.returncode, 0, done.stderr)
        text = (self.work / "RPB" / "pack.md").read_text(encoding="utf-8")
        self.assertIn(str(self.work / "RPB" / "report.md"), text)
        self.assertIn("- packed", text)

    def test_the_report_that_names_the_branch_as_its_own_beats_one_that_mentions_it(self):
        """A title that says "cut from `pay-2`" must not take pay-2's pack, sorted first or not; `## pay-2` must not
        match a `## pay-2x` title."""
        titles = {"AAA": "# AAA report (branch `aaa`: cut from `pay-2`, after `pay-gate` and `pay`)\n",
                  "PAY2": "# PAY2 report (branch `pay-2`, head 1234)\n", "PAYG": "# PAYG report (branch `pay-gate`)\n",
                  "C00": "## pay-2x\n", "PAY": "## pay\n"}
        for name, title in titles.items():
            write(self.work, f"{name}/report.md", title)
        for branch, folder in (("pay-2", "PAY2"), ("pay-gate", "PAYG"), ("pay", "PAY")):
            with self.subTest(branch=branch):  # `pay` is `PAY` on a case-blind file system
                self.assertTrue(pack.find_folder(self.repo, self.work, branch, None).samefile(self.work / folder))

    def test_an_id_that_is_not_one_folder_name_is_refused(self):
        for bad in ("../out", "a/b", "a\\b", "..", "."):
            with self.subTest(id=bad):
                done = self.run_pack("rp-batch", "--id", bad)
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn("--id", done.stderr)
        self.assertFalse((self.work.parent / "out").exists())


class Refusals(Scratch):
    def test_a_commit_with_no_report_and_an_unknown_branch_fail_in_one_line(self):
        cases = ((self.head[:8], "--id"), ("no-such", "PACK no-such FAIL"))
        for branch, says in cases:
            with self.subTest(branch=branch):
                done = self.run_pack(branch)
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn(says, done.stderr)
                self.assertEqual(len(done.stderr.strip().splitlines()), 1, done.stderr)
                self.assertTrue(done.stderr.startswith(f"PACK {branch} FAIL"), done.stderr)
                self.assertFalse((self.work / branch).exists())


class Parts(unittest.TestCase):
    def test_touched_names_come_from_the_hunks_lines(self):
        outline = [(1, 0, "def one", True), (5, 0, "def two", True), (9, 0, "class Three", True), (10, 1, "go", False)]
        for ranges, names in (([(6, 6)], ["two"]), ([(2, 2), (11, 11)], ["one", "Three.go"])):
            with self.subTest(ranges=ranges):
                self.assertEqual(pack.touched(outline, ranges, 11), names)
        self.assertEqual(pack.new_ranges("@@ -6 +6,2 @@ x\n-a\n+b\n+c\n@@ -20,0 +21 @@\n+d\n"), [(6, 7), (21, 21)])

    def test_the_cap_goes_to_the_code_first_then_its_config_tests_and_docs(self):
        paths = ["docs/x.md", "tools/ci/Dockerfile", "tests/test_x.py", "docker-compose.ci.yml", "tools/ci/known.json",
                 "tools/ci/results.py", "tools/ci/relay.mjs", "tools/a.toml", "tools/ci/Dockerfile.dockerignore",
                 "src/App.tsx"]
        self.assertEqual(sorted(paths, key=pack.order), [
            "src/App.tsx", "tools/ci/relay.mjs", "tools/ci/results.py",
            "docker-compose.ci.yml", "tools/a.toml", "tools/ci/Dockerfile", "tools/ci/Dockerfile.dockerignore",
            "tests/test_x.py", "docs/x.md", "tools/ci/known.json"])

    def test_the_not_shown_list_never_takes_a_page_of_its_own(self):
        """A test or doc goes in only where the stat lines after it still fit, so they never fill a page alone."""
        p = pack.Pages(1200, "t")
        self.assertTrue(p.diff("### a.py (+40 -0)", ["+" + "x" * 15] * 40))
        left = p.room()
        # need 357 fits the room 367 alone; with the reserve (167) it does not
        self.assertFalse(p.diff("### t.py (+20 -0)", ["+" + "y" * 14] * 20, whole=True, reserve=left - 200))
        self.assertTrue(p.diff("### t.py (+20 -0)", ["+" + "y" * 5] * 20, whole=True, reserve=left - 200))
        self.assertEqual(len(p.texts()), 1)

    def test_page_one_keeps_room_for_the_page_names_filled_in_last(self):
        """`pack.md` names the pages once they are counted: a page 1 filled to its room still fits the cap."""
        p = pack.Pages(600, "t")
        p.lines([f"{pack.PAGES}: read each", *["z"] * 900])
        got = p.texts()
        self.assertGreater(len(got), 2)
        self.assertIn(f"`pack-{len(got)}.md` beside it", got[0])
        for n, page in enumerate(got, 1):
            with self.subTest(page=n):
                self.assertLessEqual(len(page), 600)


if __name__ == "__main__":
    unittest.main()
