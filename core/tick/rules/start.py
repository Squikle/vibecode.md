"""A role starts when a batch reaches the state its entry in roles.json names in `on`."""
from tick import facts

RULE = "start"


def look(batches, engine, now):
    out, roles = [], {name: role for name, role in facts.roles().items() if role.get("on")}
    busy = {s["id"] for s in batches.sessions.values() if s["busy"]}
    for x in batches:
        for name, role in roles.items():
            if role["on"] != x["state"] or x["level"] in role.get("unless_level", ()) \
                    or role.get("reviews") and not x["review_owed"] \
                    or engine and engine.session_id(name, x["id"]) in busy:
                continue
            out.append({"key": f"start:{x['id']}:{x['mark']}:{name}", "what": f"{name} started",
                        "act": ("kit", "spawn", name, x["id"])})
    return out
