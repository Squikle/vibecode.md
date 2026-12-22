"""A red gate, a review with changes and a conflict go to the builder, each once a head."""
import common
from tick import facts

RULE = "route"


def look(batches, engine, now):
    out = []
    for x in batches:
        if x["state"] not in ("red", "changes", "conflict"):
            continue
        end = f", fix each item, then run: kit ready {x['id']}"
        due = {}
        if x["state"] == "red":
            logs = facts.reds(x["result"])[1] if x["gate"]["exit"] != 6 else []
            due["red"] = f"GATE RED. Read {' and '.join(logs)}" if logs else f"GATE RED: {x['gate']['line']}. Read it"
        if x["review"] and x["review"]["verdict"] == "changes":
            due["changes"] = f"CHANGES NEEDED. Read {common.work() / x['id'] / x['review']['file']}"
        if x["state"] == "conflict":
            due["conflict"] = f"CONFLICT with main in {', '.join(x['conflict']['files'])}. Run git merge main in your lane"
        for kind, text in due.items():
            text = f"Batch {x['id']}, head {x['head'][:8]}: {text}{end}"
            out.append({"key": f"route:{x['id']}:{x['mark']}:{kind}", "what": f"{kind} sent to the builder",
                        "act": ("send", engine and engine.session_id("builder", x["id"]), text)})
    return out
