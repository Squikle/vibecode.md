"""A made-up project with a coordinator, an owner who types, jobs in a real git, and a clock that a test moves. The engine is the fake one."""
import contextlib
import io
import os
import sys
from datetime import datetime, timedelta
from unittest import mock

import common

sys.path.insert(1, str(common.HERE / "branch" / "tests"))
import scratch  # noqa: E402
from branch import state  # noqa: E402
from engine import fake  # noqa: E402
from owed import book, cli, hear, look, stand  # noqa: E402
from roles import roles  # noqa: E402
from tick import facts, limit  # noqa: E402
from watch.eyes import Watch  # noqa: E402

CHIEF = "ses_coordinator"
OLD = [f"the old wording of rule {n:03}" for n in range(200)]
NEW = [f"a new wording for rule {n:03}" for n in range(200)]


class Owed(scratch.Working):
    def setUp(self):
        super().setUp()
        # yesterday at 8: no test begins behind noon, when the list of the day is due
        self.zero, self.moved, self.memory, self.away = (datetime.now() - timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0).timestamp(), 0, {}, None
        self.world = {"sessions": [self.chat(CHIEF, "coordinator")], "messages": {CHIEF: []}}
        self.save()
        typed = hear.typed  # it counts back from the real time, and here the clock of the test counts
        patches = (mock.patch.object(hear, "typed", lambda days: [x for x in typed(days + 9) if x["at"] >= self.iso(-1440 * days)]), mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": CHIEF, "KIT_TICK": "1"}), mock.patch.object(book, "now", self.now),
                   mock.patch.object(facts, "free_gb", lambda: 100), mock.patch.object(limit, "stops", lambda now=None: None))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    # ---- the clock, in minutes from the start of the test

    def iso(self, minutes=0):
        return facts.iso(self.zero + 60 * (self.moved + minutes))

    def now(self):
        return self.iso()

    def wait(self, minutes):
        self.moved += minutes

    # ---- chats

    def chat(self, sid, role, **more):
        return {"id": sid, "role": role, "batch": None, "title": role, "parent": None, "ours": False, "busy": False, "waits": False, "idle_since": facts.iso(self.zero - 600),
                "last": facts.iso(self.zero), "failed": None, "stopped": None, "updated": facts.iso(self.zero + 9e5), "closed": False, **more}

    def save(self):
        self.put("kit/fake.json", self.world)

    def load(self):
        self.world = common.read(self.work / "kit/fake.json")
        return self.world

    def say(self, text, sid=CHIEF, who="owner", **more):
        """A message now, and the clock goes on by a minute. Its number."""
        self.load()
        some = self.world["messages"].setdefault(sid, [])
        some.append({"id": f"{sid[-3:]}m{len(some):04}", "at": self.iso(), "who": who, "text": text, "tools": [], "aborted": False, "failed": None, **more})
        self.save()
        self.wait(1)
        return hear.number({"id": f"{sid}.{len(some) - 1}"})

    def sent(self, sid=CHIEF):
        return [m["text"] for m in self.load()["messages"].get(sid, []) if m["who"] == "code"]

    # ---- the list

    def owe(self, *argv):
        """(exit code, what it said) of one `kit owe`."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = cli.main(["owe", *map(str, argv)])
            except common.Refused as e:
                print(e)
                code = e.code
        return code, out.getvalue().strip()

    def good(self, *argv):
        code, text = self.owe(*argv)
        self.assertEqual(code, 0, text)
        return text

    def no(self, word, *argv):
        """Refused with this word, and the list is as it was."""
        before = book.path().read_bytes() if book.path().exists() else None
        code, text = self.owe(*argv)
        self.assertNotEqual(code, 0, text)
        self.assertIn(word, text)
        self.assertEqual(book.path().read_bytes() if book.path().exists() else None, before, "nothing changed")

    def add(self, *proofs, says="a thing they said yes to", on=None, more=()):
        """The number of a new box from a new message, a minute later."""
        number = self.say(f"yes, do it: {says} {self.moved}")
        self.good("add", says, "--from", number, "--proof", *(proofs or ("word",)), *(("--on", on) if on else ()), *more)
        self.wait(1)
        return book.read()["next"] - 1

    def box(self, n):
        return next(x for x in book.read()["boxes"] if x["n"] == n)

    def lines(self, n, name="rules", file="rules.md", start=None):
        """A list of so many wordings, copied from `main` as it stands; the proof that names it."""
        path = f".work/plan/{name}.json"
        common.write(self.top / path, {"from": start or common.git("rev-parse", "main"), "lines": [{"file": file, "old": OLD[i], "new": NEW[i]} for i in range(n)]})
        return f"lines:{path}"

    def rules(self, n, changed):
        """The file with `n` rules, of which so many are changed."""
        return {"rules.md": "".join(f"- {(NEW if i < changed else OLD)[i]}\n" for i in range(n))}

    def world_(self):
        return stand.World(state.batches(), self.zero + 60 * self.moved)

    def group(self, n):
        return stand.stand(self.world_(), self.box(n)).group

    def look(self, minutes=5):
        """One look of the watch at the list, so many minutes later: {key: what}."""
        self.wait(minutes)
        now = self.zero + 60 * self.moved
        b = facts.Batches({"acts": {}, "stopped": {}}, now)
        b.extend(state.batches(now))
        b.engine, b.away, b.roles = fake, self.away, roles.table(common.home())
        b.sessions = {s["id"]: s for s in fake.sessions(24 * 30)}
        w = Watch(b, now, {"awake": self.zero - 9e5, **self.memory}, 0)
        found = look.look(w)
        self.memory = {"seen": w.seen, "found": found, "awake": w.awake}
        return {x["key"]: x["what"] for x in found}

    # ---- jobs

    def asked(self, n, pick="not done", answer=None, closed=None, batch=None, at=None):
        """A question to the owner, open or closed."""
        every = [x for x in common.read(self.work / "kit/asks.json") or [] if x["n"] != n]
        old = next((x for x in common.read(self.work / "kit/asks.json") or [] if x["n"] == n), {})
        self.put("kit/asks.json", [*every, {"n": n, "batch": batch, "by": CHIEF, "ask": f"question number {n}?", "pick": pick, "at": at or old.get("at") or self.iso(), "answer": answer,
                                            "done": bool(closed), **({"closed_at": closed} if closed else {})}])

    def handed(self, name="a"):
        """As `kit ready` leaves it, and its gate and its review are done."""
        head, base = self.at(name), common.git("merge-base", "main", self.at(name))
        self.put(f"{name}/ready.json", {"id": name, "base": base, "head": head, "round": 1, "at": facts.iso(self.zero)})
        return head

    def review(self, name="a", text="Fine.", by=None, n=1, head=None):
        self.put(f"{name}/review-{n}.md", text)
        self.put(f"{name}/review-{n}.json", {"id": name, "n": n, "head": head or self.at(name), "level": "full", "verdict": "ready", "file": f"review-{n}.md", "at": facts.iso(self.zero),
                                             "by": by or fake.session_id("reviewer", name)})

    def drop(self, name="a"):
        self.put(f"{name}/closed.json", {"as": "dropped", "why": "it was dropped", "at": facts.iso(self.zero), "merged": None,
                                         "batch": common.read(self.work / name / "batch.json")})
