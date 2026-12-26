"""A red gate, a review with changes and a conflict go to the builder, each once: its key names the gate, the review, `main`."""
import common
from tick import facts

RULE = "route"


def look(batches, engine, now):
    out = []
    for x in batches:
        if x["state"] not in ("red", "changes", "conflict"):
            continue
        end = f", fix each item, then run: {common.typed('kit ready ' + x['id'])}"
        due = {}
        if x["state"] == "red":
            gate = x["gate"] or x["result"]  # a gate run by hand leaves its result alone
            logs = facts.reds(x["result"])[1] if gate.get("exit") != 6 else []
            due[facts.red(x)] = f"GATE RED. Read {' and '.join(logs)}" if logs else f"GATE RED: {gate.get('line')}. Read it"
        if x["review"] and x["review"]["verdict"] == "changes":
            due[f"changes:{x['review']['n']}"] = f"CHANGES NEEDED. Read {common.work() / x['id'] / x['review']['file']}"
        if x["state"] == "conflict":
            due[f"conflict:{x['conflict']['main'][:8]}"] = f"CONFLICT with main in {', '.join(map(facts.plain, x['conflict']['files']))}. Run git merge main in your lane"
        for kind, text in due.items():
            text = f"Batch {x['id']}, head {x['head'][:8]}: {text}{end}"
            out.append({"key": f"route:{x['id']}:{x['mark']}:{kind}", "what": f"{kind.split(':')[0]} sent to the builder",
                        "act": ("send", engine and engine.session_id("builder", x["id"]), text)})
    return out
