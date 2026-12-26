"""A scratch project with a made clock: what the watch says at minute 0, 5, 60, as the tick would send it."""
import os
import sys
import time
from datetime import datetime
from unittest import mock

import common

sys.path.insert(1, str(common.HERE / "tick" / "tests"))
from engine import fake  # noqa: E402
from tick import facts, run  # noqa: E402
from tick.rules import watch as rule  # noqa: E402
from watch import machine, noted, tree  # noqa: E402
from world import World  # noqa: E402

HEAD = "The watch found:\n"


class Seen(World):
    """`at(minutes)`: the lines that the coordinator gets then. The clock starts at the real time, for a process and its files
    are judged by that."""
    GIT = False  # each call of git takes a while: only the tests of the main folder need its answer

    def setUp(self):
        super().setUp()
        self.zero, self.acts, self.jobs, self.modes = time.time(), {}, [], {}
        self.chats, self.away, self.gap, self.red, self.deaf = [], None, False, None, False
        if not self.GIT:
            self.stub(tree, "_git", lambda top, *args: "")
        for where, name, new in ((machine.shutil, "which", lambda name: None), (run, "mode", lambda rule: self.modes.get(rule, "live"))):
            self.stub(where, name, new)

    def stub(self, where, name, new):
        patch = mock.patch.object(where, name, new)
        patch.start()
        self.addCleanup(patch.stop)

    def iso(self, minutes):
        return facts.iso(self.zero + 60 * minutes)

    def put_old(self, path, text, minutes):
        """A file of the main checkout or, under `.work/`, of the main tree, last written at that minute."""
        path = (self.tree if path.startswith(".work/") else self.checkout) / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        os.utime(path, (self.zero + 60 * minutes,) * 2)
        return path

    def hold(self, name, who, minutes, pid=None):
        self.put_old(f".work/{name}", f"{who} {self.iso(minutes)}\npid {pid or os.getpid()}", 0)

    def job(self, name, state, since=0, begun=None, **more):
        """A job as `branch.state` gives it; `since` and `begun` in minutes."""
        batch = {"id": name, "title": f"Job {name}", "tree": "gone", "at": self.iso(since if begun is None else begun), "spawn": True}
        return {"id": name, "title": batch["title"], "branch": name, "touch": [f"{name}/"], "tree": None if state == "queued" else "gone",
                "state": state, "below": state, "since": self.iso(since), "head": more.pop("head", None), "mark": "-", "review_owed": False,
                "batch": batch, "merged": {"at": self.iso(since)} if state == "merged" else None, "closed": None, **more}

    def look(self, minutes):
        """The tick's own part around the rule: done acts are kept, a `:page` one goes once it is not named."""
        b = facts.Batches({"acts": self.acts, "stopped": {}}, self.zero + 60 * minutes, self.gap)
        b.extend(self.jobs)
        b.engine, b.main, b.away = fake, {"head": None, "red": self.red}, self.away
        b.roles = {"coordinator": {"default": True}}
        b.sessions = {s["id"]: s for s in [self.session("coordinator"), *self.chats]}
        items = rule.look(b, fake, b.now)
        os.utime(self.work / "kit/watch-seen.json", (b.now,) * 2)
        if not self.away:
            for key in {k for k in self.acts if k.startswith("watch:")} - {x["key"] for x in items}:
                del self.acts[key]
        said = []
        for x in items:
            act = self.acts.setdefault(x["key"], {"at": facts.iso(b.now), "done": False, "tries": 0, "what": x["what"], "with": x.get("with", ()),
                                                  "text": x["act"] and x["act"][1]})
            if act["done"] or act["tries"] >= run.TRIES:
                continue
            said += [act["text"]] if x["act"] else []
            act.update(done=not (x["act"] and self.deaf), tries=act["tries"] + 1)
            for key in [x["key"], *act["with"]] if act["done"] else ():
                self.acts[key] = {"at": act["at"], "done": True, "what": x["what"]}
        return said

    def at(self, minutes):
        """The lines of the one message, or []."""
        said = self.look(minutes)
        self.assertLessEqual(len(said), 1)
        return [x[2:] for x in said[0].removeprefix(HEAD).splitlines() if x.startswith("- ")] if said else []

    def page(self):
        return {x["key"]: x for x in common.read(self.work / "kit" / "watch.json")}

    def runs(self, name, steps):
        """steps: [(minute, what a line must hold, or None: nothing is said)]."""
        for minute, want in steps:
            said = self.at(minute)
            with self.subTest(name, minute=minute):
                self.assertEqual(len(said), want is not None, said)
                self.assertIn(want or "", "\n".join(said))


def day(iso):
    return datetime.fromisoformat(iso).timestamp()


__all__ = ["Seen", "day", "noted"]
