"""Where a job goes on, a line goes into the trace: `state.py` reckons where it stands, writes that nowhere, and the records it reads
are written over. So does what a job only waited for, or nobody saw: its chat waits for a provider, and no look came for a while."""
import functools
import json
from datetime import datetime, timedelta

import common
from branch import shared, state
from guard.waits import WHY

KINDS = "state", "wait", "gap"
WAITS = "limit", "away", "busy"                             # the cases of `guard/waits.js` that end by themselves
SHORT = timedelta(minutes=5)                                # a wait counts from here on
NOBODY = "nobody looked"


def note(every=None) -> list[str]:
    """A line for each job that went on since its last one, and for each wait and gap. `every`: the jobs as the caller has just read
    them. Gives what is not written yet: the next look tries again, and no command stops for it."""
    try:
        if every is not None and not _new(every):
            return []
        with common.lock("steps"):                          # and read anew: another command may have noted some since
            return [lost for step in _new(state.batches()) if (lost := common.event(**step))]
    except Exception as e:
        return [f"the trace misses the last steps of the jobs: {e}"]


def _new(every: list[dict]) -> list[dict]:
    lines = _lines()
    return [*_states(every, lines), *_waits(every, lines), *_gap(lines)]


def _lines() -> list[dict]:
    path, out = common.work() / "kit" / "events.jsonl", []
    for line in path.read_text(encoding="utf-8", errors="replace").split("\n") if path.is_file() else ():
        try:
            if (one := json.loads(line))["kind"] in KINDS:
                _time(one["time"]), one["about"][0], one["to"]
                out.append(one)
        except (LookupError, TypeError, ValueError):
            continue                                        # cut off
    return out


def _states(every: list[dict], lines: list[dict]) -> list[dict]:
    last, out = {x["about"][0]: (x["to"], _time(x["time"])) for x in lines if x["kind"] == "state"}, []
    waits = functools.cache(lambda: state.queue(every))      # reckoned once, however many jobs are new in it
    for b in every:
        job, closed, since = f"job:{b['id']}", b["closed"] or {}, _time(b["since"])
        to = None if b["state"] == "closed" and closed.get("as") != "merged" else b["state"]
        was, before = last.get(job, (None, None))
        if since <= before if before and was == to else not before and b["state"] == "closed":     # the second: it ended before there was a trace
            continue
        when = since if not before or since >= before else datetime.now().astimezone()     # back to an older state: no record says when
        out.append({"kind": "state", "about": [job, *([f"role:{b['owes'][0]}"] if b["owes"] else [])], "time": when.isoformat(), "was": was, "to": to,
                    "commit": b["head"], "why": _why(b, waits)})
    return out


def _waits(every: list[dict], lines: list[dict]) -> list[dict]:
    """Of the chat that owes a job's next step, by its file of `guard/waits.js`. One that cannot be read says nothing: all stays as it was."""
    last, now, out = {x["about"][0]: x for x in lines if x["kind"] == "wait"}, datetime.now().astimezone(), []
    for b in every:
        job, rec = f"job:{b['id']}", None
        old = last.get(job) or {"to": None}
        before = datetime.fromisoformat(old["time"]).astimezone() if "time" in old else None
        try:
            if b["owes"]:
                chat = common.engine().session_id(b["owes"][0], b["id"])
                rec = common.read(common.work() / "kit" / "waits" / f"{chat}.json")
            # the file outlives the wait when the chat calls no model any more: `until` is over then, and not only while it asks again
            until = _moment(rec["until"]) if rec and rec["case"] in WAITS else None
            if not until or now - until > SHORT:
                if old["to"]:                               # another chat may owe the step by now, and its file says nothing of this wait
                    over = max(before, until) if until and f"chat:{chat}" in old["about"] else now
                    out.append({"kind": "wait", "about": old["about"], "time": over.isoformat(), "was": old["to"], "to": None})
                continue
            since, to, why = _moment(rec["since"]), f"provider:{rec['provider']}", WHY[rec["case"]]
        except (common.Refused, ArithmeticError, LookupError, OSError, TypeError, ValueError):
            continue                                        # half written
        if min(now, until) - since < SHORT or old["to"] == to and since <= before:
            continue
        out.append({"kind": "wait", "about": [job, f"chat:{chat}"], "time": (since if not before or since >= before else now).isoformat(),
                    "was": old["to"], "to": to, "why": why})
    return out


def _gap(lines: list[dict]) -> list[dict]:
    """The time before this look in which there was none, by the last look's `now.json`. A command may have noted it already."""
    from tick.facts import GAP_S  # late, for it reads this folder too; not from `tick.run`: that asks for `follow`, a name `app/follow.py` may have by now
    gaps, now = [x for x in lines if x["kind"] == "gap"], datetime.now()
    try:
        at = _time(common.read(common.work() / "kit" / "now.json")["at"])
    except (common.Refused, LookupError, OSError, TypeError, ValueError):
        return []                                           # no look yet, or nobody knows when
    if (now - at).total_seconds() <= GAP_S or any(x["to"] and _time(x["time"]) == at for x in gaps) and not gaps[-1]["to"]:
        return []
    return [{"kind": "gap", "about": ["kit:look"], "time": when.isoformat(), "was": was, "to": to} for when, was, to in ((at, None, NOBODY), (now, NOBODY, None))]


def _moment(ms: float) -> datetime:
    """To the second, as the trace has it."""
    return datetime.fromtimestamp(ms // 1000).astimezone()


def _time(text: str) -> datetime:
    """By the clock on the wall, as the records have it: they name no zone, and the computer may have moved to another one since."""
    return datetime.fromisoformat(text).replace(tzinfo=None)


def _why(b: dict, waits) -> str | None:
    at = b["state"]
    if at == "queued":
        return waits().get(b["id"])
    if at == "building":
        return "; ".join(f"the owner answered \"{a.get('ask')}\" with \"{a.get('answer')}\"" for a in b["unheard"] or ()) or None
    kind, key = {"stopped": ("stop", "why"), "red": ("gate", "line"), "changes": ("review", "file"), "conflict": ("conflict", "files"),
                 "merged": ("merged", "unreviewed"), "closed": ("closed", "why")}.get(at, ("stop", "why"))
    why = (b[kind] or {}).get(key) or None
    return shared.names(why) if isinstance(why, list) else why
