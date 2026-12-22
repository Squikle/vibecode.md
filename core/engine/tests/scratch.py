"""A scratch project for the engine lane's tests: a repository on `main`, and a lane beside it."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

CORE = Path(__file__).resolve().parents[2]


def git(at, *args):
    return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args], cwd=at,
                          check=True, capture_output=True, text=True).stdout.strip()


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.main = Path(temp.name).resolve() / "pro ject"
        self.main.mkdir()
        git(self.main, "init", "-q", "-b", "main")
        self.put(self.main / ".gitignore", ".work/\n")
        self.commit(self.main)
        self.lane = self.main.with_name("lane é")
        git(self.main, "worktree", "add", "-q", "-b", "lane", str(self.lane))
        os.chdir(self.main)

    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def commit(self, at):
        git(at, "add", "-A")
        git(at, "commit", "-q", "-m", "x")
