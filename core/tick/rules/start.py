"""A role starts when a batch reaches the state its entry in roles.json names in `on`. The reviewer is asked again
at the same commit when the report is new since its review."""
RULE = "start"


def look(batches, engine, now):
    out, roles = [], {name: role for name, role in batches.roles.items() if role.get("on")}
    busy = {s["id"] for s in batches.sessions.values() if s["busy"]}
    for x in batches:
        for name, role in roles.items():
            answers = role.get("reviews") and (x["ready"] or {}).get("answers")
            if role["on"] != x["state"] or x["level"] in role.get("unless_level", ()) and not answers \
                    or role.get("reviews") and not x["review_owed"] \
                    or engine and engine.session_id(name, x["id"]) in busy:
                continue
            again = f"The report is new since review {answers}, at the same commit. Judge what the builder wrote there"
            out.append({"key": f"start:{x['id']}:{x['mark']}:{name}" + (f":{answers + 1}" if answers else ""),
                        "what": f"{name} started", "act": ("kit", "spawn", name, x["id"], *(("--note", again) if answers else ()))})
    return out
