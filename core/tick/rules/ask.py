"""Removed tests with no word of the owner yet: the coordinator asks for it, from `kit ready` on."""
import hashlib

RULE = "ask"


def look(batches, engine, now):
    out = []
    for x in batches:
        if x["asks"] and x["state"] != "stopped":
            names = ", ".join(x["asks"])
            text = (f"Batch {x['id']} removes tests with no replacement: {names}. Ask the owner, then run: "
                    f"kit owner yes tests-{x['id']} --words \"<his words>\"")
            # By the names, not the head: a new commit with the same names asks nothing again.
            out.append({"key": f"ask:{x['id']}:{hashlib.sha256(names.encode()).hexdigest()[:12]}",
                        "what": f"asked for {names}", "act": ("tell", text)})
    return out
