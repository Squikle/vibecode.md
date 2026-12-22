"""A finished batch goes into `main`. While `main` is red only one that holds the red commit does: its own green gate
is the proof of the fix."""
from tick import facts

RULE = "merge"


def look(batches, engine, now):
    red = batches.main["red"]
    return [{"key": f"merge:{x['id']}:{x['mark']}", "what": "merged",
             "act": ("kit", "merge", x["id"], "--head", x["head"])}
            for x in batches if x["state"] == "mergeable" and (not red or facts.contains(x["head"], red))]
