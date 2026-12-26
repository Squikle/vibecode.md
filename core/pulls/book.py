"""What the kit keeps of each pull request, in `.work/kit/pulls.json`, where no role writes: which commit was shown and when, what the
reviewer said of it, and the owner's word."""
import contextlib

import common
from branch import shared


def _path():
    return common.work() / "kit" / "pulls.json"


def all_():
    return common.read(_path()) or {}


def of(n):
    return all_().get(str(n)) or {}


def keep(n, **what):
    with common.lock("pulls"):
        have = all_()
        common.write(_path(), {**have, str(n): {**(have.get(str(n)) or {}), **what}})


def _hourly():
    return common.work() / "kit" / "pulls-hourly.json"


def hourly():
    """Does the watch ask GitHub once an hour? Only where the owner turned it on, on this computer."""
    return bool((common.read(_hourly()) or {}).get("on"))


def turn(on, words=""):
    common.write(_hourly(), {"on": on, "words": words, "at": shared.now()})


def job(n, kept=None):
    """The job it was taken as, the last one. Not taken yet: the name of the first."""
    return ((of(n) if kept is None else kept).get("taken") or {}).get("job") or f"pull-{n}"


def settled(n):
    """The chat of its reviewer leaves the owner's list."""
    if look := of(n).get("look"):
        with contextlib.suppress(common.Refused):
            engine = common.engine()
            engine.close(engine.session_id("reviewer", f"pull-{n}-{look['head'][:8]}"))


def shown(pulls, whole=False):
    """These commits are shown now. `whole`: `pulls` are all that are open, so what is kept of another one goes, unless it was taken."""
    with common.lock("pulls"):
        old = all_()
        new = {n: x for n, x in old.items() if not whole or x.get("taken")}
        for p in pulls:
            one = old.get(str(p["n"])) or {}
            seen = one.get("shown") or []
            if not seen or seen[-1]["head"] != p["head"]:
                seen = [*seen, {"head": p["head"], "at": shared.now()}]
            new[str(p["n"])] = {**one, "shown": seen}
        if new != old:
            common.write(_path(), new)
    return new


def read(n, head):
    """The reviewer's verdict on this very commit, or None."""
    look = of(n).get("look") or {}
    return look if look.get("head") == head and look.get("verdict") else None
