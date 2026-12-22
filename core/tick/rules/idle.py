"""A session that owes its batch the next step and stands still for 15 minutes is reminded once; then the breaker."""
from tick import facts

RULE = "idle"


def look(batches, engine, now):
    if batches.away or batches.gap:  # after a sleep of the machine everyone looks idle
        return []
    out = []
    for x in batches:
        key = f"idle:{x['id']}:{x['mark']}:{x['state']}"
        since = None if (batches.acts.get(key) or {}).get("done") else facts.quiet_since(batches, x)
        if since and now - since >= facts.QUIET_S and not facts.owner_stopped(batches, x):
            role, command = x["owes"]
            note = f"Batch {x['id']} is still {x['state']}. Go on; the job ends with: {command}"
            out.append({"key": key, "what": f"{role} reminded", "act": ("kit", "spawn", role, x["id"], "--note", note)})
    return out
