"""A finished batch goes into `main`, when `main` may take it (`facts.may_merge`). So does the end of a merge that was
killed: what the project does after one (`after_error`)."""
from tick import facts, run

RULE = "merge"


def look(batches, engine, now):
    return [{"key": f"merge:{x['id']}:{x['mark']}", "what": "merged",
             "act": ("kit", "merge", x["id"], "--head", x["head"])} for x in batches if facts.may_merge(batches, x) or begun(batches, x)]


def begun(b, x):
    """A merge of the tick that is in `main` and has not come to its end."""
    act = b.acts.get(f"merge:{x['id']}:{x['mark']}")
    return x["state"] == "merged" and bool(act) and not act["done"] and act["tries"] < run.TRIES and bool(x["merged"].get("after_error"))
