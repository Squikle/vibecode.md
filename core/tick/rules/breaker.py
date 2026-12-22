"""What failed twice is stopped and told once: a batch by a stop, `main` by a message."""
import common
from tick import facts

RULE = "breaker"


def look(batches, engine, now):
    b = batches
    out = [{"key": key, "what": act["what"], "act": ("tell", act["what"])}  # a stop that could not be told yet
           for key, act in b.acts.items() if key.startswith("breaker:") and not act["done"]]
    for x in b:
        found = x["state"] not in ("closed", "stopped") and _reason(b, x, now)
        if found and f"breaker:{x['id']}:{x['mark']}:{found[0]}" not in b.acts:
            kind, why = found
            text = f"Batch {x['id']} stopped: {why}. Decide: kit batch {x['id']}"
            out.append({"key": f"breaker:{x['id']}:{x['mark']}:{kind}", "what": why, "act": ("stop", x["below"], why, text)})
        key = f"breaker:{x['id']}:-:record"
        if x["below"] == "stopped" and key not in b.acts:  # `state` stops it itself, for as long as the file is bad
            text = f"Batch {x['id']} stopped: {x['stop']['why']}. It goes on by itself once that file is good"
            out.append({"key": key, "what": text, "act": ("tell", text)})
    for kind, mark, why, text in facts.main_trouble(b):
        if f"breaker:main:{mark}:{kind}" not in b.acts:
            out.append({"key": f"breaker:main:{mark}:{kind}", "what": why, "act": ("stop", kind, why, text)})
    out += [{"key": key, "what": text, "act": ("tell", text)} for key, (since, text) in facts.held(b).items()
            if now - facts.seconds(since) >= facts.HELD_S and key not in b.acts]
    return out


def _reason(b, x, now):
    """(kind, why), or None."""
    for key, act in b.acts.items():
        rule, name, mark = key.split(":")[:3]
        if name == x["id"] and facts.at_mark(x, rule, mark) and rule not in ("breaker", "ask") and not act["done"] \
                and act["tries"] >= 2 and act["state"] == x["state"]:  # else the batch moved on
            return rule, f"{rule} failed twice: {act['what']}"
    if x["state"] == "gate-lost" and facts.settled(b, f"regate:{x['id']}:{x['mark']}"):
        return "lost", f"its gate was lost twice: {(x['gate'] or {}).get('line') or 'no result'}"
    if x["state"] == "red" and any(k.startswith(f"route:{x['id']}:") and k.endswith(":red") and x["mark"] not in k
                                   for k in b.acts):
        return "red", "2 red gates in a row"
    if x["review"] and x["review"]["verdict"] == "changes" and x["state"] in ("red", "changes") and _changes(x) >= 2:
        return "changes", "a second review asks for changes"
    nudge = b.acts.get(f"idle:{x['id']}:{x['mark']}:{x['below']}")
    if nudge and nudge["done"] and not b.gap and not b.away:
        since = facts.quiet_since(b, x)  # the reminder's own time counts
        if since and now - since >= facts.QUIET_S and not facts.owner_stopped(b, x):
            return "idle", f"still {x['state']}, and its {x['owes'][0]} stands still after a reminder"


def _changes(x):
    files = (common.work() / x["id"]).glob("review-*.json")
    return sum(facts.record(p).get("verdict") == "changes" for p in files)
