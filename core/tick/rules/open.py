"""Queued batches start as slots and paths come free, the oldest first. On a nearly full disk every gate would fail, and
near the usage limit nothing new starts (`tick/limit.py`).

A start that was killed or failed once its lane stood is run again: nobody works in that lane yet."""
from branch import state
from tick import facts, limit

RULE = "open"
DISK_GB = 20


def look(batches, engine, now):
    due, queued = [x for x in batches if _begun(batches, x)], [x for x in batches if x["state"] == "queued"]
    if queued and facts.free_gb() >= DISK_GB and not limit.stops(now):
        waits = state.queue(batches)
        due += [x for x in queued if waits[x["id"]] is None]
    return [{"key": f"open:{x['id']}:-", "what": "started", "act": ("kit", "start", x["id"])} for x in due]


def _begun(b, x):
    act = b.acts.get(f"open:{x['id']}:-")
    return x["state"] == "building" and bool(act) and not act["done"] and not b.away \
        and b.engine.session_id("builder", x["id"]) not in b.sessions
