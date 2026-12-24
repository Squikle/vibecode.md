"""A small project with one batch, `job`, for the tests of `kit pack` and `kit prove`."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CORE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CORE))
import common  # noqa: E402


class Project(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.temp, True)
        self.addCleanup(os.chdir, os.getcwd())
        self.top, self.lane, self.work = self.temp / "my shop", self.temp / "my shop-wt" / "job", self.temp / "my shop/.work"
        self.top.mkdir()
        os.chdir(self.top)
        self.git("init", "-q", "-b", "main")
        self.git("config", "core.autocrlf", "false")
        common._on_main.cache_clear()

    def git(self, *args, cwd=None):
        done = subprocess.run(["git", *map(str, args)], cwd=cwd or self.top, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, files, cwd=None):
        for name, text in files.items():
            path = (cwd or self.top) / name
            if text is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(text.encode())
        self.git("add", "-A", cwd=cwd), self.git("commit", "-q", "--allow-empty", "-m", "a change", cwd=cwd)
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def job(self, before, after):
        """The batch `job` in its lane: its branch takes `before`, what `main` has, to `after`."""
        self.base = self.commit({".gitignore": ".work/\nnode_modules/\n.venv/\n", **before})
        self.git("worktree", "add", "-q", "-b", "job", self.lane)
        self.head = self.commit(after, self.lane)
        self.put("job/batch.json", {"id": "job", "kind": "build", "plan": None, "title": "a job", "branch": "job", "base": self.base, "tree": self.lane.as_posix(),
                                    "touch": ["src/"], "at": "2026-01-02T20:00:00"})

    def put(self, name, what):
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(what if isinstance(what, str) else json.dumps(what), encoding="utf-8")

    def record(self, name):
        return json.loads((self.work / name).read_text(encoding="utf-8"))

    def call(self, main, *argv):
        """(exit code, what it said)."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = main(list(argv))
            except common.Refused as e:
                code = e.code
                print(e)
        return code, out.getvalue()
