"""A scratch project for the tick: git, records and sessions in, acts out. The commands are a stub that writes down each
call; the coding tool is `engine/fake.py`; gate-red.json and gate-green.json are real files of the gate."""
import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import common
from engine import fake
from tick import facts, run

HERE = Path(__file__).resolve().parent
ISO = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")
ROLES = {"roles": {"coordinator": {"on": None, "default": True}, "builder": {"on": None}, "build": {"agent": {}},
                   "reviewer": {"on": "checking", "unless_level": ["quick"], "reviews": True}}}  # as roles/roles.json
READS = {"for-each-ref", "rev-parse", "rev-list", "merge-base"}
LINE = ("merged", "closed")


def ago(minutes):
    return facts.iso(time.time() - 60 * minutes)


class World(unittest.TestCase):
    """main: m0, m1, m2 (a merge). Branch a: a0, a1, a2 from m2. Branch b: b0 from m0, so it lacks m2."""

    @classmethod
    def setUpClass(cls):
        here, temp = os.getcwd(), Path(tempfile.mkdtemp()).resolve()
        cls.addClassCleanup(shutil.rmtree, temp, True)
        cls.addClassCleanup(os.chdir, here)
        cls.tree, cls.checkout, cls.sha = temp / "example", temp / "example-wt" / "main", {}
        common.run(["git", "init", "-q", "-b", "main", cls.tree], 60)
        os.chdir(cls.tree)
        cls.commit("m0")
        for branch, start in (("side", "m0"), ("b", "m0")):
            common.git("switch", "-q", "-c", branch, cls.sha[start])
            cls.commit(f"{branch}0")
        common.git("switch", "-q", "main")
        cls.commit("m1")
        common.git("merge", "-q", "--no-ff", "-m", "m2", "side")
        cls.sha["m2"] = common.git("rev-parse", "HEAD")
        common.git("switch", "-q", "-c", "a")
        for name in ("a0", "a1", "a2"):
            cls.commit(name)
        common.git("switch", "-q", "-c", "trunk")
        common.git("worktree", "add", "-q", cls.checkout, "main")
        cls.work, cls.refs = cls.tree / ".work", {"heads/a": cls.sha["a2"], "remotes/origin/main": None}

    @classmethod
    def commit(cls, name):
        common.git("commit", "-q", "--allow-empty", "-m", name)
        cls.sha[name] = common.git("rev-parse", "HEAD")

    def setUp(self):
        shutil.rmtree(self.work, ignore_errors=True)
        self.ref("heads/a", "<a2>")
        self.ref("remotes/origin/main", None)
        self.calls, self.answers, self.free = [], {}, 100
        send, git, known = fake.send, common.run, {}

        def cached(args, *more, **kw):
            """Git's own answers, asked again once a ref moved: hundreds of looks at one small repository."""
            words = tuple(map(str, args))
            if not READS & set(words):
                known.clear()
                return git(args, *more, **kw)
            if words not in known:
                known[words] = git(args, *more, **kw)
            return known[words]

        def sent(sid, text, key):
            ok = send(sid, text, key)
            self.calls.append(f"to {self.title(sid)}: {text}" + ("" if ok else " (gone)"))
            return ok
        for where, name, new in ((run, "kit", self.kit), (run, "_again", lambda: None), (fake, "send", sent), (common, "run", cached),
                                 (facts, "free_gb", lambda: self.free), (facts, "TABLE", self.work / "roles.json")):
            patch = mock.patch.object(where, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.settings({})
        self.put("roles.json", ROLES)
        self.put("kit/state.json", {"last_ok": ago(1), "mode": {"all": "live"}})
        self.world = {"sessions": [self.session("coordinator", busy=True)], "messages": {}}
        self.put("kit/fake.json", self.world)
        self.main({})

    def kit(self, args):
        if args in (["status"], ["view"]):
            return self.answers.get(args[0], (0, "ok"))
        args = args[:args.index("--key")] if "--key" in args else args
        self.calls.append("kit " + " ".join(args))
        found = next((v for k, v in self.answers.items() if self.calls[-1].startswith(f"kit {k}")), (0, "ok"))
        for path, what in (found[2] if len(found) > 2 else {}).items():
            self.put(path, what)
        return tuple(found[:2])

    def settings(self, more):
        common.write(self.checkout / ".kit" / "kit.json", {"engine": "fake", **more})

    def ref(self, name, to):
        to = self.fill(to)
        if self.refs[name] != to:
            common.git("update-ref", *([f"refs/{name}", to] if to else ["-d", f"refs/{name}"]))
            self.refs[name] = to

    # ---- records ----

    def fill(self, what):
        """`<a2>`: that commit, `<a2:8>`: its short form, `-20m`: twenty minutes ago."""
        if isinstance(what, dict):
            return {self.fill(k): self.fill(v) for k, v in what.items()}
        if isinstance(what, list):
            return [self.fill(v) for v in what]
        if isinstance(what, str):
            if re.fullmatch(r"-\d+m", what):
                return ago(int(what[1:-1]))
            return re.sub(r"<(\w\d)(:8)?>", lambda m: self.sha[m[1]][:8 if m[2] else 40], what)
        return what

    def put(self, path, what):
        path = self.work / self.fill(path)
        if what is None:
            path.unlink(missing_ok=True)
        else:
            common.write(path, self.fill(what))

    def read(self, path):
        return json.loads((self.work / path).read_text(encoding="utf-8"))

    def main(self, more):
        """`main-gate.json`; the default: m2 passed."""
        self.put("kit/main-gate.json", {"id": "main", "head": "<m2>", "base": "<m1>", "pid": 1, "at": "-30m", "exit": 0,
                                        "line": "GATE main", "shipped": None, "ship_error": None, "done": [
                                            {"head": "<m2>", "base": "<m1>", "verdict": "GREEN", "at": "-30m"}], **more})

    def batch(self, name, state, since=0, head=None, **more):
        """The records of a batch in `state`; `more`: keys that differ, by record."""
        shutil.rmtree(self.work / name, ignore_errors=True)
        head = head or {"a": "<a2>", "b": "<b0>"}.get(name)
        at, sha = f"-{since}m", self.fill(head or "")
        if name == "a" and state not in LINE:
            self.ref("heads/a", sha)

        def put(kind, what, number=""):
            self.put(f"{name}/{kind}{number}.json", {"id": name, "at": at, **what, **more.get(kind, {})})
        put("batch", {"kind": "build", "plan": None, "title": name, "branch": name, "base": "<m2>", "touch": [f"{name}/"],
                      "tree": None if state == "queued" else str(self.tree)})
        if state in ("queued", "building"):
            return
        put("ready", {"base": "<m2>", "head": head, "round": 1, "needs_yes": ["test_old"] if state == "asking" else []})
        put("level", {"head": head, "level": "full"})
        gate = {"red": 1, "gate-lost": 5}.get(state, 0)
        put("gate", {"head": head, "base": None, "pid": 1, "exit": gate, "line": f"GATE {name}"})
        if gate != 5:
            result = json.loads((HERE / f"gate-{'red' if gate else 'green'}.json").read_text(encoding="utf-8"))
            self.put(f"ci/{sha[:8]}.json", {**result, "sha": sha, "at": time.time() - 60 * since + 1})
        else:
            self.put(f"ci/{sha[:8]}.json", None)
        if state not in ("red", "gate-lost", "checking") or "review" in more:
            n = more.get("review", {}).get("n", 1)
            put("review", {"n": n, "head": head, "level": "full", "file": f"review-{n}.md",
                           "verdict": "changes" if state == "changes" else "ready"}, f"-{n}")
        if state == "conflict":
            put("conflict", {"head": head, "main": "<m2>", "files": ["src/x"]})
        if state in ("merged", "closed"):
            put("merged", {"head": head, "merge": "<m2>", "by": "kit"})
        if state == "closed":
            put("closed", {"as": "merged", "why": None, "left": None})

    # ---- sessions ----

    def session(self, title, idle=0, **more):
        """`coordinator`: the owner's own; `builder a`: a session of the kit."""
        role, _, batch = title.partition(" ")
        at = ago(idle)
        return {"id": fake.session_id(role, batch) if batch else f"ses_{role}", "role": role, "batch": batch or None,
                "title": title, "parent": None, "ours": bool(batch), "busy": False, "waits": False, "idle_since": at,
                "last": at, "failed": None, "updated": at, "closed": False, **more}

    def title(self, sid):
        return next((s["title"] for s in self.read("kit/fake.json")["sessions"] if s["id"] == sid), "nobody")

    def sessions(self, given):
        """{title: {idle, busy, waits, messages: [[who, minutes ago, text, more]]}}"""
        world = {"sessions": [], "messages": {}}
        for title, how in given.items():
            how = dict(how)
            said = how.pop("messages", [])
            one = self.session(title, **how)
            world["sessions"].append(one)
            world["messages"][one["id"]] = [
                {"id": f"msg{i}", "at": ago(m[1]), "who": m[0], "text": m[2], "tools": [], "aborted": False, "failed": None,
                 **(m[3] if len(m) > 3 else {})} for i, m in enumerate(said)]
        self.put("kit/fake.json", world)

    # ---- time and the tick ----

    def age(self, minutes):
        """Every time in every record moves back; the tick ran a minute ago all the same."""
        def older(m):
            return (datetime.fromisoformat(m[0]) - timedelta(minutes=minutes)).isoformat()
        for path in self.work.rglob("*.json"):
            text = ISO.sub(older, path.read_text(encoding="utf-8"))
            path.write_text(text, encoding="utf-8")
        for path in (self.work / "ci").glob("*.json"):
            result = json.loads(path.read_text(encoding="utf-8"))
            common.write(path, {**result, "at": result["at"] - 60 * minutes})
        self.put("kit/state.json", {**self.read("kit/state.json"), "last_ok": ago(1)})

    def tick(self):
        """(what was done, what the tick printed)."""
        self.calls.clear()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.code = run.once()
        return list(self.calls), out.getvalue()
