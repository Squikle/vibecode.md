"""The `pre-commit` of `main_hook.mjs` on real git: no commit on any branch takes the lines of an open conflict, and a commit of
docs on `main` runs `kit docs check --staged`, where the kit has that part."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import guard_run

OPEN = "a\n<<<<<<< HEAD\nb\n=======\nc\n>>>>>>> lane\n"
# stands in for `kit`: writes down that it was asked, and ends as the file `says` wants it
KIT = """import pathlib, sys
top = pathlib.Path.cwd()
with open(top / ".git/asked", "a") as f: f.write(" ".join(sys.argv[1:]) + "\\n")
print("docs/a.md:3: a dead link"); sys.exit(int((top / ".git/says").read_text()))
"""


@unittest.skipIf(guard_run.NODE is None or shutil.which("git") is None, "no node or git")
class Commits(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root, self.lane = self.tmp / "r", self.tmp / "lane"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "a")
        self.git("worktree", "add", "-q", "-b", "lane", str(self.lane))
        own = self.root / ".git/hooks/pre-commit"
        own.parent.mkdir(exist_ok=True)
        own.write_text("#!/bin/sh\necho his >> \"$(git rev-parse --git-common-dir)/his\"\n", newline="\n")
        own.chmod(0o755)
        done = subprocess.run([guard_run.NODE, str(guard_run.GUARD / "main_hook.mjs"), "install", str(self.root)],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertIn("pre-commit (yours runs first: pre-commit.main-chained)", done.stdout, done.stderr)

    def git(self, *a, at=None):
        python = str(Path(sys.executable).parent)
        env = {**{k: v for k, v in os.environ.items() if k not in ("VIBECODE_MAIN", "GIT_DIR")}, "PATH": python + os.pathsep + os.environ["PATH"]}
        return subprocess.run(["git", "-C", str(at or self.root), "-c", "user.name=t", "-c", "user.email=t@t", *a], env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=60)

    def commits(self, at, files, *more):
        """(did the commit go in, what git and the hooks said). What was not taken is unstaged again."""
        for name, text in files.items():
            (at / name).parent.mkdir(parents=True, exist_ok=True)
            (at / name).write_text(text, encoding="utf-8", newline="\n")
            self.git("add", "-f", "--", name, at=at)
        done = self.git("commit", "-q", "-m", "x", *more, at=at)
        if done.returncode:
            self.git("reset", "-q", "--hard", at=at)
        return done.returncode == 0, done.stderr

    def test_no_commit_takes_an_open_conflict(self):
        for name, files, taken in (
                ("code", {"src/a b.js": OPEN}, False), ("a file nobody checks", {"x.lock": "b\n>>>>>>> lane\n"}, False),
                ("the first mark only", {"a.txt": "<<<<<<< HEAD\n"}, False), ("a heading", {"r.rst": "Install\n=======\n\ntext \n"}, True),
                ("marks that are its content", {".gitattributes": "case.txt conflict-marker-size=32\n", "case.txt": OPEN}, True),
                ("in the middle of a line", {"b.md": "`<<<<<<< HEAD` begins it, >>>>>>> ends it\n"}, True), ("no fault", {"c.js": "1\n"}, True)):
            for at in (self.root, self.lane):
                with self.subTest(name, at=at.name):
                    went, said = self.commits(at, files)
                    self.assertEqual(went, taken, said)
                    self.assertEqual("lines of an open conflict are staged:\n  " in said and "leftover conflict marker" in said, not taken)
        self.assertGreater((self.root / ".git/his").read_text().count("his"), 13)  # his own hook ran first, each time

    def test_a_merge_that_was_not_solved_is_not_committed(self):
        self.commits(self.root, {"a.txt": "one\n"})
        self.commits(self.lane, {"a.txt": "two\n"})
        self.assertNotEqual(self.git("merge", "-q", "main", at=self.lane).returncode, 0)
        self.git("add", "a.txt", at=self.lane)
        self.assertIn("a.txt:1: leftover conflict marker", self.git("commit", "-q", "-m", "x", at=self.lane).stderr)
        (self.lane / "a.txt").write_text("both\n")
        self.git("add", "a.txt", at=self.lane)
        self.assertEqual(self.git("commit", "-q", "-m", "x", at=self.lane).returncode, 0)

    def test_docs_on_main_are_checked_where_the_kit_can(self):
        asked, says = self.root / ".git/asked", self.root / ".git/says"
        self.commits(self.root, {"docs/first.md": "a\n"})
        self.assertFalse(asked.exists())
        for at in (self.root, self.lane):
            self.commits(at, {"tools/kit/kit.py": KIT, "tools/kit/docs/cli.py": ""})
        for name, at, file, code, taken, asks, word in (
                ("good", self.root, "docs/a.md", 0, True, 1, ""), ("red", self.root, "docs/b.md", 1, False, 1, "dead link"),
                ("a readme", self.root, "src/README.md", 1, False, 1, "`kit docs check --staged` is red"),
                ("code after it", self.root, "src/a.py", 1, True, 0, ""), ("in a lane", self.lane, "docs/b.md", 1, True, 0, ""),
                ("it cannot run", self.root, "docs/c.md", 2, True, 1, "could not be checked (exit 2)")):
            with self.subTest(name):
                asked.unlink(missing_ok=True)
                says.write_text(str(code))
                went, said = self.commits(at, {file: f"{name}\n"})
                self.assertEqual((went, asked.read_text() if asked.exists() else ""), (taken, "docs check --staged\n" * asks), said)
                self.assertIn(word, said)


if __name__ == "__main__":
    unittest.main()
