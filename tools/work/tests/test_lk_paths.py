"""lk's git path lists: in a project whose own folder has a space and an em dash, a tracked file with a space or an
em dash in its path is one real path to `lk look` (`lk.tracked`), `lk test` (a bare test file name it finds) and
`lk status` (`lk_ci.merge_state`, a conflict's files). Without `-z` (or `core.quotepath=off`) git quotes a non-ASCII
path (`"docs/a \\342\\200\\224 b.md"`), so it was no file of the project."""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORK))
import lk  # noqa: E402
import lk_ci  # noqa: E402
import lk_test  # noqa: E402

NAMES = ["docs/How it works/a note.md", "docs/a — b.md"]
TESTS = ["tests/test_a b.py", "tests/test_a — b.py"]


class Paths(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.repo = tmp / "a project — x"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        for name in NAMES + TESTS:
            self.put(name, "one\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")

    def git(self, *a):
        return subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "-c",
                               "commit.gpgsign=false", *a], cwd=self.repo, capture_output=True, text=True,
                              encoding="utf-8", check=True).stdout.strip()

    def put(self, rel, text):
        (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / rel).write_text(text, encoding="utf-8", newline="\n")

    def test_a_spaced_or_em_dash_path_comes_back_whole(self):
        for name in NAMES + TESTS:
            with self.subTest(look=name):
                self.assertIn(name, lk.tracked(self.repo))
        for name in TESTS:
            with self.subTest(test=name):  # a bare name: `lk test` finds the one tracked file ending in it
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    lk_test.test([Path(name).name, "--repo", str(self.repo)], lk)
                self.assertEqual(out.getvalue().splitlines()[0], f"ran: {name}")  # found (unittest then skips a
                # module name with a space or a dash: its exit code is not this test's)
        self.git("checkout", "-q", "-b", "lane")
        for name in NAMES:
            self.put(name, "lane\n")
        self.git("commit", "-q", "-a", "-m", "lane")
        sha = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        for name in NAMES:
            self.put(name, "main\n")
        self.git("commit", "-q", "-a", "-m", "main")
        with self.subTest("merge conflict"):
            self.assertEqual(lk_ci.merge_state(self.repo, sha, lk),
                             f"MERGE docs-only conflict with main: {', '.join(sorted(NAMES))}")

    def test_a_conflict_path_git_would_c_quote_comes_back_whole(self):
        """A `"`, a `\\` or a tab: `core.quotepath=off` still quotes it, only `-z` keeps it whole. No file system
        holds all three, so the commits are built in an index of their own, never checked out (`protectNTFS` off for
        that index alone: git refuses such a path there by default where the file system would)."""
        odd = 'docs/say "hi"\\ a\tb.md'
        index = Path(tempfile.mkdtemp()) / "index"
        self.addCleanup(shutil.rmtree, index.parent, True)

        def commit(parent, text):
            env = {**os.environ, "GIT_INDEX_FILE": str(index)}
            run = lambda *a, inp=None: subprocess.run(["git", *a], cwd=self.repo, input=inp, env=env,
                                                      capture_output=True, check=True).stdout.decode().strip()
            run("read-tree", parent)
            blob = run("hash-object", "-w", "--stdin", inp=text.encode())
            run("-c", "core.protectNTFS=false", "update-index", "--add", "-z", "--index-info",
                inp=f"100644 {blob}\t{odd}\0".encode())
            return self.git("commit-tree", run("write-tree"), "-p", parent, "-m", text)

        base = self.git("rev-parse", "main")
        lane = commit(base, "lane")
        self.git("update-ref", "refs/heads/main", commit(base, "main"))
        self.assertEqual(lk_ci.merge_state(self.repo, lane, lk), f"MERGE docs-only conflict with main: {odd}")


if __name__ == "__main__":
    unittest.main()
