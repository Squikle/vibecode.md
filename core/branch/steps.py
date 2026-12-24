"""Where a job goes on, a line goes into the trace: `state.py` reckons where it stands, writes that nowhere, and the records it reads
are written over."""
import functools
import json
from datetime import datetime

import common
from branch import shared, state


def note(every=None) -> list[str]:
    """A line for each job that went on since its last one. `every`: the jobs as the caller has just read them. Gives what is not
    written yet: the next look tries again, and no command stops for it."""
    try:
        if every is not None and not _new(every):
            return []
        with common.lock("steps"):                          # and read anew: another command may have noted some since
            return [lost for step in _new(state.batches()) if (lost := common.event("state", **step))]
    except Exception as e:
        return [f"the trace misses the last steps of the jobs: {e}"]


def _new(every: list[dict]) -> list[dict]:
    path, last, out = common.work() / "kit" / "events.jsonl", {}, []
    waits = functools.cache(lambda: state.queue(every))      # reckoned once, however many jobs are new in it
    for line in path.read_text(encoding="utf-8", errors="replace").split("\n") if path.is_file() else ():
        try:
            if '"state"' in line and (one := json.loads(line))["kind"] == "state":
                last[one["about"][0]] = one["to"], _time(one["time"])
        except (LookupError, TypeError, ValueError):
            continue                                        # cut off
    for b in every:
        job, closed, since = f"job:{b['id']}", b["closed"] or {}, _time(b["since"])
        to = None if b["state"] == "closed" and closed.get("as") != "merged" else b["state"]
        was, before = last.get(job, (None, None))
        if since <= before if before and was == to else not before and b["state"] == "closed":     # the second: it ended before there was a trace
            continue
        when = since if not before or since >= before else datetime.now().astimezone()     # back to an older state: no record says when
        out.append({"about": [job, *([f"role:{b['owes'][0]}"] if b["owes"] else [])], "time": when.isoformat(), "was": was, "to": to,
                    "commit": b["head"], "why": _why(b, waits)})
    return out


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
