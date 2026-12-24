"""What the other parts tell the page. The one file here that knows them by name.

A part, a function or a file that is not there gives None, and no line stands on the page. What fails gives its error in its
place, which the page names. None of it is about the owner's word, so a page without it still says truly what waits on them."""
import importlib
import re
from pathlib import Path

import common
from view.now import stamp

NEXT = 5                                # rows of the backlog that the page shows
OVER = ("merged", "closed")


def gather(batches, sessions, now):
    """{what: what `facts.others` reads}. `walk` is a function: only a job on the page is asked for."""
    kit = common.work() / "kit"
    open_ = [b for b in batches if b["state"] not in (*OVER, "queued", "stopped")]
    out = {"at_work": lambda: _at_work(sessions), "eta": lambda: _call("tally.eta", "eta", [b["id"] for b in open_]) if open_ else None,
           "estimates": lambda: common.read(kit / "estimates.json"),
           **{name: lambda name=name: common.read(kit / f"{name}.json") for name in ("night", "watch", "rounds")},
           "planning": lambda: _planning(batches, sessions, now), "next": lambda: _next(batches)}
    return {**{name: _tried(make) for name, make in out.items()}, "walk": lambda bid: common.read(common.work() / bid / "walk.json")}


def _tried(make):
    try:
        return make()
    except Exception as e:
        return e


def _part(name):
    """The module, or None while its part is not in the kit yet. A part that is there and misses something else is broken."""
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as e:
        if name == e.name or name.startswith(f"{e.name}."):
            return None
        raise


def _call(name, what, *args):
    act = getattr(_part(name), what, None)
    return act(*args) if act else None


def _at_work(sessions):
    """A turn that a restart cut off never ended: a chat silent for long is at work only when the coding tool says so."""
    rows = _call("tally.live", "live")
    if not rows or isinstance(sessions, Exception):
        return rows
    busy = {s["id"] for s in sessions if s.get("busy")}
    return [x for x in rows if not isinstance(x, dict) or x.get("sure") is not False or x["id"] in busy]


def _source(one):
    """Without its numbers: "the last 12 merges" is no other source than "the last 11"."""
    return re.sub(r"\d+", "", one.get("from") or "")


def estimates(kept, batches, etas, now):
    """{id: {"began", "low", "high", "from"}}: hours from the start to the merge. The first one stays, so what a job took is held
    against what was said, not against a guess made later; only another source (the builder's own word) takes its place."""
    fresh, out = {e["id"]: e for e in etas or [] if e.get("low") is not None and e.get("high") is not None}, {}
    for b in batches:
        one, new = (kept or {}).get(b["id"]), fresh.get(b["id"])
        done = stamp((b["merged"] or {}).get("at"))
        if b["state"] == "queued" or b["closed"] and not done or done and (now - done).days >= 2:
            continue
        if new and not done and (not one or _source(one) != _source(new)):
            began = one["began"] if one else b["since"] if b["state"] == "building" else (b.get("batch") or b)["at"]
            one = {"began": began, "low": new["low"], "high": new["high"], "from": new.get("from")}
        if one:
            out[b["id"]] = one
    return out


def _planning(batches, sessions, now):
    """The roles that were started for a file. `newer`: when that file, or the newest one in that folder, was written."""
    part = _part("tick.rules.planning")
    if not part or isinstance(sessions, Exception):
        return None
    world = importlib.import_module("tick.facts").Batches({"acts": {}, "stopped": {}}, now.timestamp())       # as the tick gives it to a rule
    world.engine, world.sessions = common.engine(), {s["id"]: s for s in sessions}
    world.extend(batches)
    return [{**row, "newer": _written(row["result"])} for row in part.open(world)]


def _written(result):
    path = common.home() / str(result)
    files = path.rglob("*") if path.is_dir() else [path]
    return max((x.stat().st_mtime for x in files if x.is_file()), default=None)


def _next(batches):
    """{"rows": [{"id", "title", "why", "plan": (parts done, parts) or None}], "more": how many follow, "names": {id: title}}:
    what is neither at work nor done, in the order of the backlog."""
    part = _part("plan.rows")
    if not part:
        return None
    book, jobs = part.Backlog(common.home()), {b["id"]: b["state"] for b in batches}
    if book.raw is None:
        return None
    now = part.Now(book)
    now.jobs = jobs                                         # else it reads every job once more
    rows = [row for row in book.rows if jobs.get(row.id, "closed") == "closed"]
    plans = _plans(now, jobs)
    return {"rows": [{"id": row.id, "title": row.title or row.id, "why": now.why(row), "plan": plans(row.id)} for row in rows[:NEXT]],
            "more": len(rows[NEXT:]), "names": {row.id: row.title for row in book.rows if row.id and row.title}}


def _plans(now, jobs):
    """A function that tells how far the plan of a row is. Its parts: every name in the lines ROWS and PLANNED of its `pass.md`."""
    plans = []
    for path in (common.work() / "plan").glob("*/pass.md"):
        said = "\n".join(x for x in (common.read(path) or "").splitlines() if re.match(r"\s*\*\*(ROWS|PLANNED):\*\*", x))
        plans.append((path.stat().st_mtime, list(dict.fromkeys(re.findall(r"`([^`\n]+)`", said)))))

    def of(name):
        parts = next((ids for _, ids in sorted(plans, reverse=True) if name in ids), [])
        parts = [x for x in parts if now.said.get(x) != "drop"]
        return (sum(jobs.get(x) == "merged" or x not in now.open and now.over(x) for x in parts), len(parts)) if len(parts) > 1 else None
    return of
