"""A scratch project with the fake engine, for the tests of `kit view`."""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2])]
import common  # noqa: E402
from view import cli  # noqa: E402


def ago(**time):
    return (datetime.now() - timedelta(**time)).isoformat(timespec="seconds")


def session(sid, role="builder", batch=None, title="A chat", last=None, **more):
    last = last or ago(minutes=1)
    return {"id": sid, "role": role, "batch": batch, "title": title, "parent": None, "ours": sid.startswith("ses_kit"), "busy": False, "waits": False,
            "idle_since": last, "last": last, "failed": None, "updated": last, "closed": False, **more}


def said(text, who="agent"):
    return {"id": "m", "at": ago(minutes=2), "who": who, "text": text, "tools": [], "aborted": False, "failed": None}


class Shop(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.addCleanup(common._on_main.cache_clear)
        self.top = Path(temp.name).resolve() / "garden shop"
        self.top.mkdir()
        os.chdir(self.top)
        self.git("init", "-q", "-b", "main")
        self.put(".kit/kit.json", {"engine": "fake"})
        self.live = self.top / ".work/vault/live"

    def git(self, *args, at=None):
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args], cwd=at or self.top, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self):
        self.git("commit", "-q", "--allow-empty", "-m", "x")
        return self.git("rev-parse", "HEAD")

    def put(self, path, what):
        path = self.top / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(what if isinstance(what, str) else json.dumps(what), encoding="utf-8")

    def world(self, *sessions, messages=None, **more):
        self.put(".work/kit/fake.json", {"sessions": list(sessions), "messages": messages or {}, **more})

    def batch(self, bid, title, **more):
        self.put(f".work/{bid}/batch.json", {"id": bid, "kind": "build", "plan": None, "title": title, "branch": bid, "base": None, "tree": "C:/none", "touch": [f"{bid}/"], "at": ago(hours=1), **more})

    def view(self, out=False):
        """How many notes were written; `out`: what was printed."""
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.assertEqual(cli.main(["view"]), 0)
        return said.getvalue() if out else int(re.match(r"VIEW written (\d+) notes\n", said.getvalue())[1])

    def page(self):
        return (self.live / "Now.md").read_text(encoding="utf-8")

    def notes(self):
        return {p.relative_to(self.live / "sessions").with_suffix("").as_posix(): p.read_text(encoding="utf-8") for p in (self.live / "sessions").rglob("*.md")}
