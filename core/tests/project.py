"""A scratch project with a scratch remote and the whole kit in it, put there by `kit deploy` from a scratch kit. Nothing
stands in for a part but the coding tool: `engine/fake.py`. Every command is a process of its own, as in a real project."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

import common

PY = [sys.executable, "-I", "-X", "utf8"]
WAIT_S = 120
TEST = "import unittest\nimport {0}\n\n\nclass T(unittest.TestCase):\n    def test_{0}(self):\n        self.assertEqual({0}.{0}(), {1})\n"
PARTS = {"parts": [{"name": "unit", "cmd": f'"{sys.executable}" -X utf8 -m unittest', "paths": ["*.py"], "timeout": 2}]}
REPORT = "# Report\n\n## What changed\n- it\n\n## Try\n`{1}`\n\n## Left out\nnothing\n\n## Removed tests\n{0}\n\nNo test: the one that is there sees it\n"


def module(name, value):
    """A file and its test."""
    return {f"{name}.py": f"def {name}():\n    return {value}\n", f"test_{name}.py": TEST.format(name, value)}


OURS = ".work/", ".kit/", ".opencode/", ".fake/", "tools/kit/"  # what lies in the hidden folder


class Project(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        top = Path(folder.name).resolve()
        self.source, self.top, self.remote = top / "the kit", top / "my prüject", top / "remote.git"
        shutil.copytree(common.HERE, self.source / "core", ignore=shutil.ignore_patterns("__pycache__", ".work", "tests"))
        self.put({".gitignore": "__pycache__/\n", "core/tests/test_tiny.py": TEST.format("common", "None").replace("common.common()", "None")}, self.source)
        self.git("init", "-q", cwd=self.source)
        self.first = self.commit("The kit", cwd=self.source)
        self.git("init", "-q", "--bare", self.remote, cwd=top)
        self.git("clone", "-q", self.remote, self.top, cwd=top)
        self.home = self.top / common.HIDDEN
        self.git("init", "-q", "-b", "main", self.home, cwd=top)
        self.put({".git/info/exclude": f"/{common.HIDDEN}/\n"})
        self.put({"app.py": "def app():\n    return 1\n", "test_app.py": TEST.format("app", 1),
                  ".kit/kit.json": json.dumps({"engine": "fake"})})
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.top)  # `common` looks at the project it stands in
        self.addCleanup(self.quiet)

    # The project

    def put(self, files, top=None):
        for path, text in files.items():
            common.write((top or (self.home if path.startswith(OURS) else self.top)) / path, text)

    def git(self, *args, cwd=None):
        return common.git(*args, cwd=cwd or self.top).strip()

    def commit(self, text, files=(), cwd=None):
        self.put(dict(files), cwd)
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-q", "-m", text, cwd=cwd)
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def deployed(self, parts=True):
        """The kit in the project, its tick on and the owner's chat with the coordinator open."""
        if parts:
            self.put({".kit/ci.json": json.dumps(PARTS)})
        self.commit("The project")
        self.git("push", "-q", "-u", "origin", "main")
        self.deploy()
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIn("in sync", self.kit("status"))
        self.world(lambda w: w["sessions"].append({
            "id": "ses_chat", "role": "coordinator", "batch": None, "title": "chat", "parent": None, "ours": False,
            "busy": False, "waits": False, "idle_since": None, "last": None, "failed": None,
            "updated": "2999-01-01T00:00:00", "closed": False}))
        self.kit("tick", "mode", "all", "live")

    def deploy(self, *more, code=0):
        return self.run_kit(self.source / "core/kit.py", ["deploy", self.top, *(more or ("--from", self.source))], self.top, code)

    # The kit

    def kit(self, *args, cwd=None, code=0):
        return self.run_kit(self.home / "tools/kit/kit.py", args, cwd or self.home, code)

    def run_kit(self, file, args, cwd, code):
        done = common.run([*PY, file, *args], 600, cwd=cwd)
        if code is not None:
            self.assertEqual(done.returncode, code, f"kit {' '.join(map(str, args))}\n{done.stdout}{done.stderr}")
        return done.stdout + done.stderr

    def tick(self):
        """Ticks until nothing is left to do: `kit ready` and others start one of their own."""
        end = time.monotonic() + WAIT_S
        self.quiet("tick")  # asked while one runs, that one only looks once more
        while "TICK nothing" not in (said := self.kit("tick", "once")):
            self.assertLess(time.monotonic(), end, f"the tick comes to no end: {said}\n{self.log()}")
            self.quiet("tick")

    def quiet(self, lock="*"):
        """Nobody holds that lock any more. Any lock: no process of this project runs on, which Windows needs to remove
        its folder."""
        end = time.monotonic() + WAIT_S
        while any(common.locked(p.stem) for p in (self.home / ".work/kit/locks").glob(f"{lock}.lock")) and time.monotonic() < end:
            time.sleep(0.1)

    def start(self, batch, *touch, files=None, code=0, by="start"):
        """A batch with a lane; with `files` its builder has committed them too."""
        self.put({f".work/brief-{batch}.md": f"# {batch}\n\nFrom: `a wish`\n"})
        said = self.kit(by, batch, "--title", f"Title {batch}", "--brief", f".work/brief-{batch}.md", "--touch",
                        ",".join(touch), code=code)
        if files:
            self.commit(f"Work of {batch}", files, cwd=self.lane(batch))
        return said

    def lane(self, batch):
        return Path(self.record(batch, "batch")["tree"])

    def record(self, batch, name):
        return common.read(self.home / ".work" / batch / f"{name}.json")

    def hand_in(self, batch, removed="none", code=0, see="python app.py"):
        self.put({f".work/{batch}/report.md": REPORT.format(removed, see)})
        said = self.kit("ready", batch, cwd=self.lane(batch), code=code)
        self.turn_ends("builder", batch)
        return said

    def ready(self, batch, removed="none", ends="checking", **more):
        """The builder's last word, and the end of its gate."""
        self.assertIn(f"READY FOR REVIEW {batch}", self.hand_in(batch, removed, **more))
        self.until(batch, lambda: self.record(batch, "gate") and self.record(batch, "gate")["exit"] is not None)
        self.tick()
        self.assertEqual(self.state(batch), ends, self.log())
        return self.record(batch, "ready")["head"]

    def review(self, batch, verdict="ready"):
        self.put({f".work/{batch}/found.md": "# Found\n\n1. it\n\nLooked at: all\nNot looked at: nothing\nCore: no\n"})
        head = self.record(batch, "ready")["head"]
        self.kit("review", batch, "--head", head, "--verdict", verdict, "--file", self.home / f".work/{batch}/found.md")
        self.turn_ends("reviewer", batch)
        self.tick()
        return head

    def merged(self, *batches):
        """The tick has merged them and cleared them away."""
        for batch in batches:
            self.until(batch, lambda: self.record(batch, "closed"))
            at = self.home if (self.record(batch, "batch") or self.record(batch, "closed")["batch"]).get("of") else self.top
            self.git("merge-base", "--is-ancestor", self.record(batch, "merged")["merge"], "main", cwd=at)
            self.assertFalse(self.lane(batch).exists(), "its lane stands")

    # What there is to see

    def until(self, what, holds):
        end = time.monotonic() + WAIT_S
        while not holds():
            self.assertLess(time.monotonic(), end, f"waited too long for {what}\n{self.log()}")
            time.sleep(0.1)

    def state(self, batch):
        return self.kit("batch", batch).split()[2]

    def log(self):
        return common.read(self.home / ".work/kit/tick.log") or ""

    def page(self):
        self.kit("view")
        return (self.home / ".work/vault/live/Now.md").read_text(encoding="utf-8")

    def world(self, change=None):
        """What the coding tool has: sessions and messages."""
        path = self.home / ".work/kit/fake.json"
        if not change:
            return common.read(path)
        with common.lock("fake"):  # a tick may be writing there too
            world = common.read(path)
            change(world)
            common.write(path, dict(world))
        return world

    def turn_ends(self, role, batch):
        """Its last command is through: the session stands still."""
        def still(world):
            for s in world["sessions"]:
                if (s["role"], s["batch"]) == (role, batch):
                    s.update(busy=False, idle_since=datetime.now().isoformat(timespec="seconds"))
        self.world(still)

    def session(self, role, batch):
        return next((s for s in self.world()["sessions"] if (s["role"], s["batch"]) == (role, batch)), None)

    def told(self, role, batch=None):
        """The texts code sent to that role's session."""
        there = self.session(role, batch)
        return [m["text"] for m in self.world()["messages"].get(there["id"], [])] if there else []

    def detached(self, *args):
        """A command of the kit that the test may kill."""
        return subprocess.Popen([*PY, str(self.home / "tools/kit/kit.py"), *args], cwd=self.home, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
