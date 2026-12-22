"""`main` is gated after a merge, and shipped again once when the push failed. `kit check main` does both."""
import common
from tick import facts

RULE = "ship"


def look(batches, engine, now):
    b, m = batches, batches.main
    if m["running"]:
        return []
    act = ("kit", "check", "main")
    if m["head"] != b.main_head and _uncovered(b):
        return [{"key": f"ship:main:{b.main_head}", "what": "main's gate started", "act": act}]
    if common.owner("ship") == "auto" and m["shipped"] and m["covered"] \
            and not facts.contains(m["shipped"], m["covered"]):
        return [{"key": f"ship:main:{m['covered']}:push", "what": "ship tried again", "act": act}]
    return []


def _uncovered(b):
    """`main` has a merge that no passed gate covers."""
    if not b.main["covered"]:
        return any(x["merged"] for x in b)
    return bool(facts.git("rev-list", "--merges", "-n", "1", f"{b.main['covered']}..{b.main_head}").stdout.strip())
