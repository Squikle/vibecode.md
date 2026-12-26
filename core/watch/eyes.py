"""What a check of the watch may use, and how it says that it cannot tell."""
import importlib
import sys

import common
from tick import facts
from watch import noted

REPEAT_S = facts.REPEAT_S


def stood(at, now, awake):
    """How long something stands, by the time that the machine ran without a gap. A time that lies ahead is from before the clock was set back."""
    return now - max(at if at <= now + 60 else 0, awake)


def gate(*names):
    """The gate's own modules of these names: they find each other as plain files of one folder."""
    folder = str(common.HERE / "gate")
    sys.path.insert(0, folder)
    try:
        return [importlib.import_module(name) for name in names]
    finally:
        sys.path.remove(folder)


class Unknown(Exception):
    """This check cannot say anything now, and that is no fault: what it found before still stands."""


class Watch:
    """`b`: `facts.Batches`. `said`: what somebody asked for; `unread`: why that cannot be read now, then the last that could holds.
    `looked`: when that was. `was`: the findings of the last look, by key. `awake`: since when the machine ran without a gap, for after a sleep everything
    looks stopped. A clock that was set back does the same: a time from before it would lie ahead, and nothing be late until then."""

    def __init__(self, b, now, memory, looked):
        self.b, self.now, self.unread = b, now, None
        try:
            self.said = noted.read()
        except common.Refused as e:
            self.said, self.unread = noted.lists(memory.get("said") or {}), e.why
        self.back = max(looked, memory.get("awake") or 0) > now + 60
        self.old, self.seen = {} if self.back else memory.get("seen") or {}, {}
        self.was = {} if self.back else {x["key"]: x for x in memory.get("found") or []}
        self.awake = now if b.gap or self.back else memory.get("awake") or 0

    def first(self, key, mark="", at=None):
        """The memory of `key` with this `mark`: {"at": when it was first seen, "mark", and what a check adds}. `at`: when it
        began, if something tells."""
        one = self.seen.get(key) or self.old.get(key)
        if not one or one["mark"] != mark:
            one = {"at": self.now if at is None else min(self.now, at), "mark": mark}
        self.seen[key] = one
        return one

    def job(self, sha8):
        """The title of the job whose newest commit that is, else the short commit."""
        title = next((x["title"] for x in self.b if (x["head"] or "").startswith(sha8)), None)
        return f'"{title}"' if title else sha8

    def clock(self, at):
        return facts.clock(facts.iso(at), self.now)
