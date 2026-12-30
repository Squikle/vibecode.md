"""A scratch project with its hidden folder, and the kit in that, as `kit deploy` leaves it: every command is a process of its
own, on a real repository with a blank and other letters in its path, no remote, and `engine/fake.py`. Stand-ins answer
for the parts in STAND_INS alone; `.work/stub.json` says how."""
import atexit
import contextlib
import functools
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

import common
from branch import ready
from engine import fake
from world import ago, age

HERE = Path(__file__).resolve().parent
KIT = "tools/kit"
HEAD = '''import json, os, sys, time
import common


def answer(word, *names):
    """What `stub.json` says of this call: true when it is to go on. It ends the command with a refusal else."""
    said = (common.read(common.work() / "stub.json") or {}).get(" ".join((word, *names))) or {}
    common.write(common.work() / "calls" / f"{time.time_ns()}-{os.getpid()}", " ".join((word, *names)))
    rest(f"before {names[0]}")
    if said.get("exit"):
        print(said["say"], file=sys.stderr)
        sys.exit(said["exit"])


def rest(role):
    """The command stands still, before or after its act, for as long as the file `slow` names it."""
    while common.read(common.work() / "slow") == role:
        time.sleep(0.05)
'''
STAND_INS = {
    "guard": '''def main(argv):
    head = common.git("rev-parse", "HEAD", cwd=common.home() / "jobs" / argv[1])
    common.write(common.work() / argv[1] / "level.json", {"head": head, "level": "full", "fixed": False, "why": [],
                 "tests_edited": [], "tests_gone": [], "raised": None, "lowered": None})
''',
    "gate": '''def main(argv):
    from gate import stand_in
    stand_in.answer("gate", argv[1])
    said = (common.read(common.work() / "stub.json") or {}).get("gate") or "green"
    rec = common.read(common.HERE / f"{said}.json")
    common.write(common.work() / "ci" / f"{argv[2][:8]}.json", {**rec, "sha": argv[2], "at": time.time(),
                 "since": argv[argv.index("--base") + 1] if "--base" in argv else None})
    print(f"GATE {argv[2][:8]} {rec['verdict']}")
    return int(said != "green")
''',
    "deploy": '''def main(argv):
    print("KIT 0.1.0 in sync")
''',
    "view": '''def main(argv):
    if argv[0] == "ask":
        from view import ask
        return ask.main(argv)
    print("VIEW ok")
'''}
SPAWN = "from roles import real_cli, stand_in\n\n\n" '''def main(argv):
    if argv[0] == "spawn":
        stand_in.answer(*argv[:3])
    code = real_cli.main(argv)
    if argv[0] == "spawn":
        stand_in.rest(argv[1])
    return code
'''  # the real one, which can be told to refuse or to linger
SENT = '''

_send = send


def send(sid, text, key, **more):
    from roles import stand_in
    stand_in.rest("before sending")
    ok = _send(sid, text, key, **more)
    stand_in.rest("sent")
    return ok
'''  # a sender that can be told to linger, before or after its message is there
REAL = {"guard": "level.py", "view": "show.py"}  # this file is there: so is the command
REPORT = "# x\n\n## What changed\nit\n\n## Try\nit\n\n## Left out\nnothing\n\n## Removed tests\nnone\n"
MERGES = (common.HERE / "branch" / "merge.py").is_file()
GATES = (common.HERE / "gate" / "gate.py").is_file()
TESTS = f'''"{sys.executable}" check.py'''  # a gate of one test, red while a file `red.txt` is there
CHECK = '''import os
red = os.path.exists("red.txt")
with open("out.xml", "w") as out:
    out.write('<testsuite><testcase classname="t" name="no_red">%s</testcase></testsuite>' % ('<failure message="red"/>' * red))
raise SystemExit(int(red))
'''


@functools.cache
def template(gate):
    """`gate`: the real one, not its stand-in."""
    tree = Path(tempfile.mkdtemp()).resolve() / "template"
    atexit.register(shutil.rmtree, tree.parent, True)
    top = tree / common.HIDDEN
    kit = top / KIT
    # Without the parts that `kit ready` runs beside the gate: they end at a time of their own, with a tick in the middle of a test. Nor
    # `habits`: it reads the chats of the real coding tool, and the made-up one keeps none (`test_due.py` asks when it is due).
    shutil.copytree(common.HERE, kit, ignore=shutil.ignore_patterns("tests", "__pycache__", "habits", *ready.BESIDE))
    for part, body in STAND_INS.items():
        if gate and part == "gate":
            continue
        common.write(kit / part / "stand_in.py", HEAD)
        cli = kit / part / "cli.py"
        if part not in REAL or not (kit / part / REAL[part]).is_file():
            common.write(cli, f"import time\nimport common\n\n\n{body}")
    common.write(kit / "roles" / "stand_in.py", HEAD)
    (kit / "roles" / "cli.py").replace(kit / "roles" / "real_cli.py")
    common.write(kit / "roles" / "cli.py", SPAWN)
    for name in ("green", "red"):
        shutil.copy(HERE / f"gate-{name}.json", kit / f"{name}.json")
    with open(kit / "engine" / "fake.py", "a", encoding="utf-8", newline="\n") as out:
        out.write(SENT)
    common.write(tree / ".gitignore", "__pycache__/\n")
    common.write(top / ".gitignore", ".work/\njobs/\n__pycache__/\n")
    common.write(top / ".kit" / "kit.json", {"engine": "fake"})
    common.write(top / ".kit" / "ci.json", {"cpu_slots": 0, "cache": False, "parts": [
        {"name": "unit", "cmd": TESTS, "paths": ["*"], "junit": "out.xml"}]})
    common.write(tree / "check.py", CHECK)
    for at in tree, top:
        common.run(["git", "init", "-q", "-b", "main", at], 60)
    common.write(tree / ".git/info/exclude", f"/{common.HIDDEN}/\n")
    made = common.run([sys.executable, "-I", "-X", "utf8", kit / "kit.py", "roles", "gen"], 60, cwd=top)  # no start without its agent file
    assert not made.returncode, made.stderr
    commit(tree, "the project"), commit(top, "the kit")
    return tree


def commit(tree, text, files=None):
    for name, what in (files or {}).items():
        common.write(tree / name, what)
    common.git("add", "-A", cwd=tree)
    common.git("commit", "-q", "-m", text, cwd=tree)
    return common.git("rev-parse", "HEAD", cwd=tree)


class Project(unittest.TestCase):
    gate = False

    def setUp(self):
        here, temp = os.getcwd(), Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, temp, True)
        self.addCleanup(os.chdir, here)
        self.tree, self.top = temp / "Мой проект", temp / "Мой проект" / common.HIDDEN
        self.wt, self.work = self.top / "jobs", self.top / ".work"
        shutil.copytree(template(self.gate), self.tree)
        os.chdir(self.tree)
        self.kit("roles", "gen")  # each role is told where the project lies: here, and not at the template
        common.git("commit", "-q", "--allow-empty", "-a", "-m", "the roles", cwd=self.top)
        at = ago(0)
        self.put("kit/fake.json", {"sessions": [{
            "id": "ses_his", "role": "coordinator", "batch": None, "title": "coordinator", "parent": None, "ours": False,
            "busy": False, "waits": False, "idle_since": at, "last": at, "failed": None, "updated": at, "closed": False}],
            "messages": {}})
        self.mode(ship="off")  # else each merge starts a gate of `main`, whose end starts a tick
        self.put("brief.md", "Do it.\n\nFrom: `a wish`\n")

    def mode(self, **more):
        """Every rule is live but those of `more`."""
        old = self.read("kit/state.json") or {"last_ok": ago(0)}
        self.put("kit/state.json", {**old, "mode": {"all": "live", **({} if MERGES else {"merge": "off"}), **more}})

    # ---- commands: each a process ----

    def argv(self, *argv):
        return [sys.executable, "-I", "-X", "utf8", self.top / KIT / "kit.py", *argv]

    def kit(self, *argv, code=0, wakes=False):
        """What it said. It starts no tick, the test does; unless it `wakes` one, as a session's command does."""
        done = common.run(self.argv(*argv), 120, cwd=self.top, env={**os.environ, **({} if wakes else {"KIT_TICK": "1"})})
        self.assertEqual(done.returncode, code, (argv, done.stdout, done.stderr))
        return (done.stdout + done.stderr).strip()

    def tick(self, code=0):
        """What the tick did: its keys without the commits, and a word when it was no success."""
        lines = self.kit("tick", "once", code=code).splitlines()
        return [" ".join([":".join(x for x in line.split(" ")[0].split(":") if len(x) < 40),
                          *(w for w in ("not now", "failed") if f" {w}: " in line)])
                for line in lines if line != "TICK nothing"]

    def start(self, name, touch=None):
        return self.kit("start", name, "--title", name, "--brief", self.work / "brief.md", "--touch", touch or f"{name}/")

    def built(self, name):
        """A commit in its lane and `kit ready`; its gate has ended, and so has the tick that a gate starts at its end.
        That one finds every rule off: what is due is left to the test."""
        before = self.read("kit/state.json")
        self.put("kit/state.json", {**before, "mode": {}, "last_ok": "2026-12-21T20:00:00"})
        self.put(f"{name}/report.md", REPORT)
        head = commit(self.wt / name, name, {f"{name}/x.txt": "x\n"})
        self.kit("ready", name)
        self.until(lambda: self.read("kit/state.json")["last_ok"] > "2026-12-21T20:00:00" and not common.locked("tick"))
        self.assertIsNotNone(self.read(f"{name}/gate.json")["exit"])
        self.put("kit/state.json", before)
        return head

    def review(self, name, head, **how):
        """The builder's turn has ended, and the reviewer says ready."""
        self.session("builder", name, busy=False)
        self.put(f"{name}/found.md", "good\nLooked at: all\nNot looked at: nothing")
        self.kit("review", name, "--head", head, "--verdict", "ready", "--file", self.work / name / "found.md", **how)

    def merged(self, name):
        """As `kit merge` leaves it: one commit, the job's own ones in no history."""
        head = common.git("rev-parse", "HEAD", cwd=self.wt / name)
        common.git("merge", "-q", "--squash", head), common.git("commit", "-q", "--allow-empty", "-m", name)
        self.put(f"{name}/merged.json", {"id": name, "head": head, "merge": common.git("rev-parse", "main"), "by": "kit",
                                         "gate": None, "review": None, "unreviewed": None, "tests_edited": [],
                                         "after_error": None, "at": ago(0)})
        return head

    def until(self, check, seconds=60):
        end = time.monotonic() + seconds
        while not (got := check()):
            if time.monotonic() > end:
                self.fail("\n".join(["it did not come", str(self.read("kit/tick.log")), str(self.read("kit/state.json")),
                                     self.kit("batch")]))
            time.sleep(0.05)
        return got

    # ---- records ----

    def put(self, path, what):
        if what is None:
            (self.work / path).unlink(missing_ok=True)
        else:
            common.write(self.work / path, what)

    def read(self, path):
        return common.read(self.work / path)

    def age(self, minutes):
        age(self.work, minutes)

    def state(self, name):
        from branch import state
        return state.of(name)["state"]

    def acts(self):
        return self.read("kit/state.json").get("acts") or {}

    def stopped(self):
        return {k: v["state"] for k, v in self.read("kit/state.json")["stopped"].items()}

    def session(self, role, batch, **more):
        """That session as it is now; `more`: what it does from here on."""
        sid = fake.session_id(role, batch)
        with common.lock("fake") if more else contextlib.nullcontext():  # a tick may be writing there too
            world = self.read("kit/fake.json")
            one = next((s for s in world["sessions"] if s["id"] == sid), None)
            if more:
                one.update(more)
                self.put("kit/fake.json", world)
        return one

    def said(self, sid="ses_his"):
        """The texts that code sent there, but for the good news."""
        return [text for text in self._sent(sid) if not text.startswith("Merged: ")]

    def news(self):
        return [text.split(". Tell")[0] for text in self._sent("ses_his") if text.startswith("Merged: ")]

    def _sent(self, sid):
        return [m["text"] for m in self.read("kit/fake.json")["messages"].get(sid, []) if m["who"] == "code"]

    def everything(self):
        """All that a command may change, but for the tick's own notes and what only says that a command ran."""
        out = {p.relative_to(self.work).as_posix(): p.read_bytes() for p in self.work.rglob("*") if p.is_file()
               and not {"locks", "calls", "vault"} & set(p.parts) and p.name not in ("state.json", "tick.log", "again", "slow")}
        if page := out.get("kit/now.json"):                 # when the kit looked last: new at every look, and nothing else in it may be
            out["kit/now.json"] = re.sub(rb'^ "at": .*$', b"", page, count=1, flags=re.M)
        return {**out, "refs": common.git("for-each-ref"), "lanes": common.git("worktree", "list", "--porcelain"),
                "main": common.git("status", "--porcelain")}