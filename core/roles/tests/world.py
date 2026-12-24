"""A scratch project for the tests of `roles/`: a repository on `main` with blanks and Cyrillic letters in its path, and a
lane beside it. Commands run in this process, on `engine/fake.py` where a test says no other."""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import common
from roles import cli, roles

CORE = Path(__file__).resolve().parents[2]


def git(at, *args):
    return subprocess.run(["git", *args], cwd=at, check=True, capture_output=True, encoding="utf-8").stdout.strip()


class Clock:
    """Stands in for `time`: a wait costs nothing."""
    now = 0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        patch = mock.patch.dict(os.environ, {"KIT_TICK": "1"})  # no test starts a tick
        patch.start()
        os.environ.pop("OPENCODE_SESSION_ID", None)
        self.clock = Clock()
        clock = mock.patch.object(roles, "time", self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        self.addCleanup(patch.stop)
        self.main = Path(temp.name).resolve() / "Мой pro ject"
        self.main.mkdir()
        git(self.main, "init", "-q", "-b", "main")
        self.put(".gitignore", ".work/\n")
        self.kit_json()
        self.commit()
        self.lane = self.main.with_name(f"{self.main.name}-wt") / "b1"
        git(self.main, "worktree", "add", "-q", "-b", "b1", str(self.lane))
        os.chdir(self.main)

    def put(self, path, what, at=None):
        path = (at or self.main) / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((what if isinstance(what, str) else json.dumps(what)).encode("utf-8"))
        return path

    def kit_json(self, at=None, **more):
        self.put(".kit/kit.json", {"engine": "fake", **more}, at)

    def commit(self, at=None):
        git(at or self.main, "add", "-A")
        git(at or self.main, "commit", "-q", "--allow-empty", "-m", "x")
        return git(at or self.main, "rev-parse", "HEAD")

    def kit(self, *args):
        """(exit code, stdout, stderr) of `kit <args>`."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(list(args))
            except common.Refused as e:
                code = e.code
                print(e, file=err)
            except SystemExit as e:
                code = e.code
        return code, out.getvalue().strip(), err.getvalue().strip()

    def batch(self, name="b1", ready=None, **more):
        """A batch in its lane; with `ready`, the tests that are gone, also a finished commit, whose review is open."""
        base, tip = git(self.main, "rev-parse", "main"), self.commit(self.lane)
        at = {"at": "2026-01-10T10:00:00"}
        folder = f".work/{name}"
        self.put(f"{folder}/batch.json", {"id": name, "kind": "build", "plan": None, "title": "A title", "branch": name,
                                          "base": base, "tree": str(self.lane), "touch": ["a/"], **at, **more})
        self.put(f"{folder}/brief.md", "Do it.\n")
        if ready is not None:
            self.put(f"{folder}/report.md", "## What changed\n## Removed tests\n" + "".join(f"- {x} -> none: {x} said nothing\n" for x in ready))
            self.put(f"{folder}/level.json", {"head": tip, "level": "full", "files": [], "tests_edited": [], "tests_gone": ready, **at})
            self.put(f"{folder}/ready.json", {"id": name, "base": base, "head": tip, "round": 1, **at})
        return base, tip

    def world(self, **more):
        """Lays keys over the fake engine's world, and gives it."""
        path = self.main / ".work/kit/fake.json"
        have = {**(json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}), **more}
        self.put(".work/kit/fake.json", have)
        return have