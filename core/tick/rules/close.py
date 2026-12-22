"""A merged batch is cleared away once nobody works in it, or after 15 minutes."""
from tick import facts

RULE = "close"
WAIT_S = 15 * 60


def look(batches, engine, now):
    busy = {s["batch"] for s in batches.sessions.values() if s["ours"] and s["busy"]}
    return [{"key": f"close:{x['id']}:{x['mark']}", "what": "closed", "act": ("kit", "drop", x["id"])}
            for x in batches if x["state"] == "merged"
            and (x["id"] not in busy or now - facts.seconds(x["merged"]["at"]) >= WAIT_S)]
