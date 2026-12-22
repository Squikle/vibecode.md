"""A merged batch is cleared away once nobody works in it, or after 15 minutes. Then the coordinator hears of it: one
message for all that merged since the last one."""
from tick import facts

RULE = "close"
WAIT_S = 15 * 60
NEWS_S = 24 * 3600  # an older merge is no news: this rule was off


def look(batches, engine, now):
    busy = {s["batch"] for s in batches.sessions.values() if s["ours"] and s["busy"]}
    due = [{"key": f"close:{x['id']}:{x['mark']}", "what": "closed", "act": ("kit", "drop", x["id"])}
            for x in batches if x["state"] == "merged"
            and (x["id"] not in busy or now - facts.seconds(x["merged"]["at"]) >= WAIT_S)]
    return due + _news(batches, now)


def _news(b, now):
    """A message that a killed tick had begun goes first, in its own words. The first of the new batches holds the
    message, `with` the others."""
    told = {key: act for key, act in b.acts.items() if key.startswith("close:-:")}
    out = [{"key": key, "what": act["what"], "act": ("tell", act["what"])} for key, act in told.items() if not act["done"]]
    new = {key: x for x in b if x["state"] == "closed" and x["closed"].get("as") == "merged"
           and now - facts.seconds(x["since"]) < NEWS_S and (key := f"close:-:{x['id']}:{x['mark']}") not in told}
    if new:
        names = ", ".join(f"{(x['batch'] or {}).get('title') or x['id']} ({x['id']})" for x in new.values())
        text, (first, *more) = f"Merged: {names}. Tell the owner in one line what works now.", new
        out.append({"key": first, "what": text, "act": ("tell", text), "with": more})
    return out
