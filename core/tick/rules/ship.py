"""`main` is gated after a merge, and shipped again once when the push failed. `kit check main` does both.
What a job takes away holds it until the owner has said yes or no to each; the coordinator hears of it once.
Where the server alone changes `main` (`ship` is `request`), what it took comes in first, by `kit pull`."""
import hashlib

import common
from branch import missing, send, server
from tick import facts

RULE = "ship"


def look(batches, engine, now):
    b, m = batches, batches.main
    if m["running"]:
        return []
    if m["behind"]:
        return [{"key": f"ship:main:{b.main_head}:pull:{m['shipped'][:8]}", "what": "the server's main came in", "act": ("kit", "pull")}]
    act = ("kit", "check", "main")
    if m["head"] != b.main_head and _uncovered(b):
        return [{"key": f"ship:main:{b.main_head}", "what": "main's gate started", "act": act}]
    if common.owner("ship") == "auto" and m["shipped"] and m["covered"] \
            and not facts.contains(m["shipped"], m["covered"]):
        return _asks(b) or [{"key": f"ship:main:{m['covered']}:push", "what": "ship tried again", "act": act}]
    if server.on() and send.on() and m["shipped"] and m["covered"] and not m["red"] and not server.has_all(m["shipped"], m["covered"]):
        text = "What is new in main is tested together. Now kit send, then give the owner the link of the merge request in one line"
        return _asks(b) or [{"key": f"ship:main:{m['covered']}:send", "what": text, "act": ("tell", text)}]
    return []


def _asks(b):
    """What stands in the way: something that was there is taken away, and the owner has said neither yes nor no to it. The key is not one of `main`:
    those end with its commit (`run.tidy`), and this one is told once for each set."""
    if not (found := missing.holding(b.main["covered"])):
        return []
    text = f"main is tested and does not go out yet, for the owner has said neither yes nor no to this: {missing.names(found)}. Now {missing.HOW}. Either way it goes out then"
    return [{"key": f"ship:-:left:{hashlib.sha256(repr([x['row'] for x in found]).encode()).hexdigest()[:12]}", "what": text, "act": ("tell", text)}]


def _uncovered(b):
    """`main` has a merge that no passed gate covers."""
    if not b.main["covered"]:
        return any(x["merged"] for x in b)
    since = f"{b.main['covered']}..{b.main_head}"
    new = set(facts.git("rev-list", since).stdout.split())  # a job's one commit is a merge by its record alone
    return any(x["merged"] and x["merged"]["merge"] in new for x in b) or bool(facts.git("rev-list", "--merges", "-n", "1", since).stdout.strip())
