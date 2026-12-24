"""A small repository for the tests of this part, and a call of its commands as `kit.py` makes it."""
import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import common
from lookup import cli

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


def run(*argv):
    """(exit code, lines, what a refusal says)"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main([str(a) for a in argv])
        except common.Refused as error:
            code = error.code
            print(error, file=err)
    return code, out.getvalue().splitlines(), err.getvalue()


@contextlib.contextmanager
def folder(path):
    was = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(was)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@example.com", "-c", "user.name=t", "-c",
                           "core.autocrlf=false", "-c", "commit.gpgsign=false", *args], check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout.strip()


def commit(repo, files, message="c"):
    for rel, body in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body.encode("utf-8"))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


class Base(unittest.TestCase):
    NAME = "r"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.repo = self.dir / self.NAME
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        commit(self.repo, {"web/a.ts": A_TS, "api/b.py": B_PY, "docs/x.md": "# x\n\none\n"})
