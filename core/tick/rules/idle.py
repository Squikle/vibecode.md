"""A session that ended its turn and still owes its batch the next step is reminded once; then the breaker."""
import common
from tick import facts
from tick.rules.ask import held

RULE = "idle"


def look(batches, engine, now):
    if batches.away or batches.gap:  # after a sleep of the machine everyone looks idle
        return []
    out = []
    for x in batches:
        key = facts.reminder(batches, x, x["state"])
        if not (batches.acts.get(key) or {}).get("done") and facts.stands_still(batches, x) \
                and not any(a.get("by") == engine.session_id(x["owes"][0], x["id"]) and held(batches, a, now) for a in batches.asks):
            role, command = x["owes"]
            note = f"Batch {x['id']} is still {x['state']}. Go on; the job ends with: {common.typed(command)}"
            if role == "builder":
                note += ". A question to the owner holds nothing up: write your pick into the report and go on"
            out.append({"key": key, "what": f"{role} reminded", "act": ("kit", "spawn", role, x["id"], "--note", note)})
    return out
