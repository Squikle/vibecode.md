"""Queued batches start as slots and paths come free, the oldest first. On a nearly full disk every gate would fail."""
from branch import state
from tick import facts

RULE = "open"
DISK_GB = 20


def look(batches, engine, now):
    queued = [x for x in batches if x["state"] == "queued"]
    if not queued or facts.free_gb() < DISK_GB:
        return []
    waits = state.queue(batches)
    return [{"key": f"open:{x['id']}:{x['mark']}", "what": "started", "act": ("kit", "start", x["id"])}
            for x in queued if waits[x["id"]] is None]
