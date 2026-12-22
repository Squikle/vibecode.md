"""A finished batch goes into `main`, when `main` may take it (`facts.may_merge`)."""
from tick import facts

RULE = "merge"


def look(batches, engine, now):
    return [{"key": f"merge:{x['id']}:{x['mark']}", "what": "merged",
             "act": ("kit", "merge", x["id"], "--head", x["head"])} for x in batches if facts.may_merge(batches, x)]
