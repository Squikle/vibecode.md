"""A gate that ended with no result runs once more, for a batch or for `main`; the second time the breaker."""
RULE = "regate"


def look(batches, engine, now):
    lost = [(x["id"], x["mark"]) for x in batches if x["state"] == "gate-lost"]
    if batches.main["lost"] and batches.main["head"] == batches.main_head:  # an older head: rule `ship` gates the new one
        lost.append(("main", batches.main_head))
    return [{"key": f"regate:{name}:{mark}", "what": "gate started again", "act": ("kit", "check", name)}
            for name, mark in lost]
