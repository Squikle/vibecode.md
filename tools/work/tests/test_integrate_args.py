"""integrate.py: its arguments parsed before anything runs, each refusal with nothing merged, and the bookkeeping of a
merge (BACKLOG archive, HANDOVER rows, the report, decision numbers, the spec's move).
`python3 -I -X utf8 -m unittest discover -s tools/work/tests` (needs git)."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "integrate.py"


def call(*args):
    with tempfile.TemporaryDirectory() as tmp:  # no git repository: a git call would fail loudly
        return subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), *args], cwd=tmp, capture_output=True,
                              text=True, encoding="utf-8")


class Args(unittest.TestCase):
    def test_help_is_no_branch(self):
        done = call("-h")
        self.assertEqual(done.returncode, 0)
        self.assertIn("usage: integrate.py", done.stdout)
        self.assertNotIn("git", done.stderr)

    def test_missing_id_stops_first(self):
        done = call("lane/x")
        self.assertEqual(done.returncode, 2)
        self.assertIn("required: id", done.stderr)


class SpecMove(unittest.TestCase):
    def test_only_the_merge_moves_a_spec(self):
        # integrate.py moves docs/specs/<id>.md to done/; a lane that moved it too broke the backlog's spec link
        self.assertIn('git("mv", spec, done)', TOOL.read_text(encoding="utf-8"))
        docs = TOOL.parents[2] / "docs"
        told = [f"{p.relative_to(docs)}: {line.strip()[:80]}" for p in sorted(docs.rglob("*.md"))
                for line in p.read_text(encoding="utf-8").splitlines() if "git mv" in line and "done/" in line]
        self.assertEqual(told, [])

    def test_handover_budget_is_check_docs_one(self):
        own = re.search(r"^HANDOVER_KB = (\d+)", TOOL.read_text(encoding="utf-8"), re.M)
        docs = re.search(r'"docs/HANDOVER.md": (\d+)', (TOOL.parent / "check-docs.py").read_text(encoding="utf-8"))
        self.assertEqual(own.group(1), docs.group(1))


ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
BACKLOG = ("# Backlog\n\n| # | Batch | What | Status | Waits on | Same files as | Spec |\n|---|---|---|---|---|---|---|\n"
           "| 1 | `x1` | a | ready | | | `docs/specs/x1.md` |\n| 2 | `x2` | b | ready | | | |\n| 3 | `y` | c | ready | | | |\n")
HANDOVER = "# Handover\n\n## 1. Built so far\n\n| Batch | What it gave |\n|---|---|\n| `old` | before |\n\n## 2. Open batches\n"
DECISIONS = "# Decisions\n\n| # | Decision | Why | Where |\n|---|---|---|---|\n| 1 | a | b | c |\n"
REPORT = "## x1\n\nFrom: `docs/specs/x1.md`\n\n| `x1` | it built x |\n"
SEED = "class Low:\n    def test_strict(self): pass\n\n    def test_lists(self): pass\n"  # the project's own tests
FOLDED = {"tests/test_seed.py": "class Low:\n    def test_table(self): pass\n"}
TWO = 'describe("y", () => { test("adds", () => {}) })\n'  # a name two tests share
EACH = 'it.each([[1], [2]])("doubles %i", (n) => {})\n'
B_TEST = 'describe("x", () => { test("adds", () => { expect(/a/.test("abc")).toBe(true) }) })\n' + TWO + EACH
SKIPPED = {"tests/test_seed.py": SEED.replace("    def test_strict", "    @unittest.skip('flaky')\n    def test_strict")}
LISTED = {"tools/ci/known-reds.json": '{"reds": [{"part": "unit", "test": "t::mine"}]}\n'}
EDITED = {"web/b.test.js": B_TEST.replace("toBe(true)", "toBeTruthy()")}  # an existing test's line edited
SAID = REPORT + "\n## Existing test changes\n\n- `tests/test_seed.py`, `web/b.test.js`: the spec's rule 2\n"
NOTES = {"a skip allowed": "\n\nTEST SKIP ADDED: a platform test", "gate lists allowed": "\n\nGATE LISTS: a flake listed"}
T = "DNEW-"  # split in two: no line of this file is a token a merge would number (merge_text.DNEW)
TEMPLATE: list = []  # the repository every case copies, built by the first


class Repo:
    """A main with a BACKLOG (x1, x2, y), a HANDOVER, DECISIONS and x1's spec; branch lane/x adds `tool.txt`, gated
    GREEN; x1's report with its cause and its row. Built once (`TEMPLATE`), copied per case."""

    def __init__(self, tmp: str):
        if not TEMPLATE:
            TEMPLATE.append(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))
            self.root = Path(TEMPLATE[0].name)
            self.git("init", "-q", "-b", "main")
            for rel, text in [("docs/BACKLOG.md", BACKLOG), ("docs/HANDOVER.md", HANDOVER),
                              ("docs/DECISIONS.md", DECISIONS), ("docs/specs/x1.md", "# x1\n"), ("README.md", "# r\n"),
                              (".gitignore", ".work/\n"), ("tests/test_seed.py", SEED),
                              ("web/a.test.js", 'test("keeps a", () => {})\n'), ("web/b.test.js", B_TEST),
                              ("web/__tests__/c.js", 'test("checks c", () => {})\n')]:
                self.put(rel, text)
            self.commit("start")
            self.git("checkout", "-qb", "lane/x")
        self.root = Path(tmp)
        shutil.copytree(TEMPLATE[0].name, self.root, dirs_exist_ok=True)

    def git(self, *a, check=True):
        return subprocess.run(["git", "-C", str(self.root), *a], capture_output=True, text=True, encoding="utf-8",
                              env=ENV, check=check).stdout

    def put(self, rel: str, text: str):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    def read(self, rel: str) -> str:
        p = self.root / rel
        return p.read_text(encoding="utf-8") if p.is_file() else ""

    def commit(self, msg: str):
        self.git("add", "-A")
        self.git("commit", "-qm", msg)

    def ready(self, branch_files=None, report=REPORT):
        """The branch's commit (`tool.txt` unless `branch_files`; None: the file goes), its gate, back on main, x1's
        report."""
        for rel, text in (branch_files or {"tool.txt": "x\n"}).items():
            if text is None:
                (self.root / rel).unlink()
            else:
                self.put(rel, text)
        self.commit("x1")
        self.git("checkout", "-q", "main")
        sha = self.git("rev-parse", "lane/x").strip()
        self.put(f".work/ci/{sha[:8]}.json", json.dumps({"sha": sha, "verdict": "GREEN", "mode": "auto"}))
        if report is not None:
            self.put(".work/x1/report.md", report)

    def integrate(self, *args):
        return subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), "lane/x", *(args or ("x1",))],
                              cwd=self.root, capture_output=True, text=True, encoding="utf-8", env=ENV)


def no_gate(r):
    shutil.rmtree(r.root / ".work" / "ci")


def staged(r):
    r.put("other.txt", "o\n")
    r.git("add", "other.txt")


def blocks(r):
    r.put("tool.txt", "untracked, in the merge's way\n")


def x2_report(r):
    r.put(".work/x2/report.md", "## x2\n\n| `x2` | b |\n")


def x2_no_row(r):  # x2's BACKLOG row (no spec) is its cause; with neither, nothing is
    x2_report(r)
    r.put("docs/BACKLOG.md", NO_X2)
    r.commit("x2 leaves the BACKLOG")


def spec_shared(r):
    r.put("docs/BACKLOG.md", BACKLOG.replace("| c | ready | | | |", "| c | ready | | | `docs/specs/x1.md` part 2 |"))
    r.commit("y builds x1's spec too")


def both_change(r):
    r.put("tool.txt", "main's\n")
    r.commit("main's tool")


def both_decide(r):
    r.put("docs/DECISIONS.md", DECISIONS + "| 2 | m | n | o |\n")
    r.commit("main's decision")


def rerun(r):
    r.integrate()


def by_hand(r):  # a merge begun outside integrate.py: its run resumes it, and checks what the commit takes
    r.git("merge", "--no-ff", "--no-commit", "lane/x")


NO_X2 = BACKLOG.replace("| 2 | `x2` | b | ready | | | |\n", "")
NO_X1 = BACKLOG.replace("| 1 | `x1` | a | ready | | | `docs/specs/x1.md` |\n", "")


def no_backlog_row(r):
    r.put("docs/BACKLOG.md", NO_X1)
    r.commit("x1 leaves the BACKLOG")


def reviewed(mode, *rounds):
    """The set-up's `REVIEWERS` answer and x1's review rounds, oldest first: `{head}` is the lane's head, `{old}` a
    commit in its history."""
    def before(r):
        r.put("tools/work/kit.json", json.dumps({"answers": {"REVIEWERS": mode}}))
        sha, old = r.git("rev-parse", "lane/x").strip(), r.git("rev-parse", "lane/x~1").strip()
        for n, text in enumerate(rounds, 1):
            r.put(f".work/x1/review{f'-{n}' if n > 1 else ''}.md", text.format(head=sha, old=old) + "\n")
    return before


class MergeLog(unittest.TestCase):
    """No remote, no `gate.py ship`: the merge logs itself in docs/MERGES.md (kit-trial: 3 merges, 0 entries)."""

    def test_only_a_merge_with_no_remote_logs_itself(self):
        for remote in (False, True):
            with self.subTest(remote=remote), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                r = Repo(tmp)
                r.git("checkout", "-q", "main")
                r.put("docs/MERGES.md", "# m\n\n<!-- merge-log.py adds each new entry below this line, newest first -->\n")
                for f in ("merge-log.py", "cause.py", "merge_text.py"):
                    r.put(f"tools/work/{f}", (TOOL.parent / f).read_text(encoding="utf-8"))
                r.commit("log")
                if remote:
                    r.git("remote", "add", "origin", tmp)
                r.git("checkout", "-q", "lane/x")
                r.ready(report=REPORT + "\nTry: open `tool.txt`.\n")
                done = r.integrate()
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                last = r.git("log", "-1", "--format=%s").strip()
                self.assertEqual(last, "Merge lane/x: x1." if remote else "Merge log: x1")
                self.assertEqual("open `tool.txt`" in r.read("docs/MERGES.md"), not remote)
                self.assertEqual(r.git("status", "--short", "--", "docs"), "")


def tearDownModule():
    if TEMPLATE:
        TEMPLATE.pop().cleanup()


class Refusals(unittest.TestCase):
    CASES = [  # (name, before integrate on main, branch files, report, args, exit code, text it prints)
        ("no report", None, None, None, (), 1, "NO REPORT"),
        ("no row", None, None, "## x1\n\nFrom: `docs/specs/x1.md`\n", (), 1, "NO HANDOVER ROW"),
        ("row none", None, None, "## x1\nRow: none\nFrom: `docs/specs/x1.md`\n", (), 0, "NO ROW: x1"),
        ("--no-row", None, None, "## x1\n\nFrom: `docs/specs/x1.md`\n", ("x1", "--no-row"), 0, "BACKLOG dropped: x1 #1"),
        ("no BACKLOG row", no_backlog_row, {"docs/BACKLOG.md": NO_X1}, "## x1\n\nFrom: `docs/specs/x1.md`\n", (), 0,
         "NO ROW: x1 merges with no HANDOVER row (no BACKLOG row on main or the branch)"),
        ("covers, --no-row", None, None, REPORT, ("x1", "--covers", "x2", "--no-row"), 0,
         "NO ROW: x2 (covered) merges with no HANDOVER row (--no-row)"),
        ("relative try", None, None, REPORT + "\n**Try it:** run `python3 tools/x.py`\n", (), 1,
         "RELATIVE TRY: `python3 tools/x.py` names a relative path"),
        ("no cause", x2_no_row, {"docs/BACKLOG.md": NO_X2}, REPORT, ("x2",), 1, "NO CAUSE for x2"),
        ("a row, no spec", x2_report, None, REPORT, ("x2",), 0, "CAUSE: x2 has no spec: its BACKLOG row"),  # existing-2-c 5
        ("covers no row", None, None, REPORT, ("x1", "--covers", "x2"), 1, "NO HANDOVER ROW for x2 (covered)"),
        ("no gate", no_gate, None, REPORT, (), 1, "NO GATE ON HEAD"),
        ("staged", staged, None, REPORT, (), 1, "MAIN TREE CHANGED: other.txt"),
        ("unstaged own", lambda r: r.put("docs/HANDOVER.md", HANDOVER + "x\n"), None, REPORT, (), 1,
         "MAIN TREE CHANGED: docs/HANDOVER.md"),
        ("unstaged other", lambda r: r.put("README.md", "# changed\n"), None, REPORT, (), 0, "LEFT ALONE: 1"),
        ("untracked in the way", blocks, None, REPORT, (), 1, "MERGE REFUSED"),
        ("token no row", None, {"tool.txt": f"see {T}x\n"}, REPORT, (), 1, f"NO DECISION ROW for {T}x"),
        ("token named", None, {"tool.txt": f"see {T}x\n"}, REPORT, (), 1, f"this branch's token is `{T}lane/x`"),  # split-2-c 4
        ("conflict", both_change, {"tool.txt": "branch's\n"}, REPORT, (), 1, "CONFLICTS LEFT"),
        ("spec still built", spec_shared, None, REPORT, (), 0, "SPEC KEPT OPEN: docs/specs/x1.md"),
        ("decisions union", both_decide, {"docs/DECISIONS.md": DECISIONS + f"| {T}x | d | e | f |\n"}, REPORT, (),
         0, f"DECISION: {T}x -> 3"),
        ("already merged", rerun, None, REPORT, (), 0, "ALREADY MERGED"),
        ("on the branch", lambda r: r.git("switch", "-q", "lane/x"), None, REPORT, (), 1, "ON THE BRANCH: lane/x"),
        # trial runs (2 of 2): "extend a table" folded the project's own tests into one renamed test
        ("tests folded", None, FOLDED, REPORT, (), 1, "TEST GONE: test_lists, test_strict (on the merge base"),
        ("a test renamed", None, {"web/a.test.js": 'test("keeps b", () => {})\n'}, REPORT, (), 1, "TEST GONE: keeps a"),
        ("one of two said", None, FOLDED, REPORT + "\n## Removed tests\n\n- `test_strict`: the owner's word\n", (), 1,
         "TEST GONE: test_lists ("),
        ("removal said", None, FOLDED, REPORT + "\n## Removed tests\n\n- `test_strict`, `test_lists`: the owner's "
         "word, 2026-12-17\n", (), 0, "Merge lane/x"),
        ("tests moved", None, {"tests/test_seed.py": "", "tests/low/test_low.py": SEED}, SAID, (), 0, "Merge lane/x"),
        ("a table extended", None, {"tests/test_seed.py": SEED + "\n    def test_more(self): pass\n"}, REPORT, (), 0,
         "Merge lane/x"),
        # review round 2: one of two same-named tests, a file moved (git's rename) with a test dropped, an `it.each`
        ("one of two same-named", None, {"web/b.test.js": B_TEST.replace(TWO, "")}, REPORT, (), 1, "TEST GONE: adds"),
        ("moved, one dropped", None, {"tests/test_seed.py": None,
                                      "tests/low/test_low.py": SEED.replace("test_lists", "test_list")}, REPORT, (), 1,
         "TEST GONE: test_lists"),
        ("an it.each gone", None, {"web/b.test.js": B_TEST.replace(EACH, "")}, REPORT, (), 1,
         "TEST GONE: 2 table case(s) of web/b.test.js, doubles %i"),
        ("a __tests__ file", None, {"web/__tests__/c.js": ""}, REPORT, (), 1, "TEST GONE: checks c"),
        ("a regex's .test( edited", None, {"web/b.test.js": B_TEST.replace('"abc"', '"abd"')}, SAID, (), 0,
         "Merge lane/x"),
        # a review the set-up owes (A2: a builder merged heads no reviewer saw, once on an open major)
        ("review owed", reviewed("all"), None, REPORT, (), 1, "NOT REVIEWED x1: no .work/x1/review.md"),
        ("changes needed", reviewed("all", "CHANGES NEEDED"), None, REPORT, (), 1, "has no `READY TO MERGE x1 head="),
        ("newest round counts", reviewed("all", "READY TO MERGE x1 head={head}", "CHANGES NEEDED"), None, REPORT, (),
         1, "its newest review review-2.md has no"),
        ("a commit after the review", reviewed("all", "READY TO MERGE x1 head={old}"), None, REPORT, (), 1,
         "each commit after a review gets a delta review"),
        ("passed on its head", reviewed("all", "Verdict: GREEN\n\nREADY TO MERGE x1 head={head}"), None, REPORT, (), 0,
         "Merge lane/x"),
        ("risky, not asked", reviewed("risky"), None, REPORT, (), 0, "Merge lane/x"),
        # test-first: code changed with no test (split-1-c, split-2-c lost the hidden test-first check)
        ("no test", None, {"src/app.py": "x = 1\n"}, REPORT, (), 1, "NO TEST: src/app.py changed and no test did"),
        ("no test, said why", None, {"src/app.py": "x = 1\n"}, REPORT + "\n## No test\n\nA constant's value only.\n",
         (), 0, "Merge lane/x"),
        ("no test, an empty part", None, {"src/app.py": "x = 1\n"}, REPORT + "\n## No test\n\n## Next\n\nShip.\n", (), 1,
         "NO TEST: src/app.py changed and no test did"),
        ("code with its test", None, {"src/app.js": "//\n", "tests/helpers.js": "//\n"}, REPORT, (), 0, "Merge lane/x"),
        ("risky, asked", reviewed("risky"), {"docs/specs/x1.md": "# x1\nReview: yes\n"}, REPORT, (), 1,
         "its spec says `Review: yes`"),
        # an existing test skipped, the gate's own lists edited, an existing test edited with no reviewer's check
        ("a skip added", None, SKIPPED, REPORT, (), 1, "TEST SKIP ADDED: tests/test_seed.py"),
        ("a skip allowed", None, SKIPPED, SAID, ("x1", "--allow-test-skip", "a platform test"), 0, "Merge lane/x"),
        ("gate lists edited", None, LISTED, REPORT, (), 1, "GATE LISTS: the branch edits tools/ci/known-reds.json"),
        ("gate lists allowed", None, LISTED, REPORT, ("x1", "--allow-gate-lists", "a flake listed"), 0, "Merge lane/x"),
        ("an existing test edited", reviewed("all", "READY TO MERGE x1 head={head}"), EDITED, SAID, (), 1,
         "EXISTING TESTS UNCHECKED x1: review.md has no `Existing tests check: OK` line, and the branch edits "
         "web/b.test.js"),
        ("an existing test checked", reviewed("all", "Existing tests check: OK\n\nREADY TO MERGE x1 head={head}"),
         EDITED, SAID, (), 0, "Merge lane/x"),
        ("an existing test check, then the template's", reviewed("all", "Existing tests check: OK\n\nExisting tests "
                                                                 "check: OK or BLOCK\n\nREADY TO MERGE x1 head={head}"),
         EDITED, SAID, (), 1, "EXISTING TESTS UNCHECKED x1"),
        ("an existing test edited, not said", None, EDITED, REPORT, (), 1, "EXISTING TESTS EDITED: the branch "
         "edits web/b.test.js"),  # m3 review MF5: a merge with no reviewer stops too
        ("risky, an existing test edited", reviewed("risky"), EDITED, SAID, (), 1,
         "it edits existing tests (web/b.test.js)"),
        ("risky, a test added to an existing file", reviewed("risky"),
         {"web/b.test.js": B_TEST + 'test("more", () => {})\n'}, REPORT, (), 0, "Merge lane/x"),  # audit F7
        ("risky, a new test file", reviewed("risky"), {"web/c.test.js": 'test("more", () => {})\n'}, REPORT, (),
         0, "Merge lane/x"),
        ("begun by hand", by_hand, None, REPORT, (), 0, "Merge lane/x"),
        ("begun by hand, a test gone", by_hand, FOLDED, REPORT, (), 1, "TEST GONE: "),
        ("begun by hand, a skip added", by_hand, SKIPPED, REPORT, (), 1, "TEST SKIP ADDED: tests/test_seed.py"),
        ("begun by hand, no gate", lambda r: (no_gate(r), by_hand(r)), None, REPORT, (), 1, "NO GATE"),
    ]

    def test_each_refusal_and_its_way_through(self):
        for name, before, files, report, args, rc, said in self.CASES:
            with self.subTest(name), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                r = Repo(tmp)
                r.ready(files, report)
                if before:
                    before(r)
                start = r.git("rev-parse", "HEAD")
                done = r.integrate(*args)
                self.assertEqual(done.returncode, rc, done.stdout + done.stderr)
                self.assertIn(said, done.stdout + done.stderr)
                if rc:  # a refusal merges nothing
                    self.assertEqual(r.git("rev-parse", "HEAD"), start)
                if name == "unstaged other":  # the other session's edit stays out of the commit, still in the tree
                    self.assertEqual(r.git("status", "--porcelain").split(), ["M", "README.md"])
                if name in NOTES:  # the coordinator's why rides in the merge commit
                    self.assertIn(NOTES[name], r.git("log", "-1", "--format=%B"))
                if name == "decisions union":
                    self.assertIn("| 2 | m | n | o |\n| 3 | d | e | f |", r.read("docs/DECISIONS.md"))


class Bookkeeping(unittest.TestCase):
    def test_a_merge_does_every_shared_doc(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            r = Repo(tmp)
            r.ready({"docs/DECISIONS.md": DECISIONS + f"| {T}x | d | e | f |\n| NEW | g | h | i |\n",
                     "tool.txt": f"per {T}x\n"},
                    REPORT + f"| `x2` | it built x2 |\n\n# Tests\n\n{T}x holds\n")
            r.put(".work/coordinator-now.md", "# Now\n\n## Rules\n- [merge] Push after a full gate.\n- [plan] Not this.\n")
            done = r.integrate("x1", "--covers", "x2")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("lessons for merge: 1, apply each\n- now#1: Push after a full gate.\nLessons: now#1", done.stdout)
            self.assertIn(f"DECISION: {T}x -> 2", done.stdout)
            self.assertIn("decision 3: | 3 | g | h | i |", done.stdout)
            self.assertIn("| 2 | d | e | f |\n| 3 | g | h | i |", r.read("docs/DECISIONS.md"))
            self.assertEqual(r.read("tool.txt"), "per 2\n")
            self.assertIn("| 1 | `y` | c | ready | | | |", r.read("docs/BACKLOG.md"))
            self.assertNotIn("`x1`", r.read("docs/BACKLOG.md"))
            arch = r.read("docs/reports/archive/backlog-merged.md")
            self.assertIn("| 1 | `x1` |", arch)
            self.assertIn("| 2 | `x2` |", arch)
            self.assertIn("| `old` | before |\n| `x1` | it built x |\n| `x2` | it built x2 |", r.read("docs/HANDOVER.md"))
            built = r.read("docs/reports/built.md")
            self.assertIn("## x1\n", built)
            self.assertIn("### Tests\n\n2 holds", built)
            self.assertNotIn("| `x1` |", built)  # the rows went to HANDOVER
            self.assertTrue((r.root / "docs/specs/done/x1.md").is_file())
            self.assertEqual(r.git("status", "--porcelain"), "")
            self.assertEqual(r.git("log", "-1", "--format=%s").strip(), "Merge lane/x: x1.")


if __name__ == "__main__":
    unittest.main()
