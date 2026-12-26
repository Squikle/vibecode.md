"""What failed twice is stopped and told at once: a batch by a stop, `main` by a message. While it stands, `watch` tells it again."""
import common
from branch import state
from tick import facts

RULE = "breaker"


def look(batches, engine, now):
    b = batches
    out = [{"key": key, "what": act["what"], "act": ("tell", act["what"])}  # a stop that could not be told yet
           for key, act in b.acts.items() if key.startswith("breaker:") and not act["done"]]
    line = state.queue(b)
    for x in b:
        reasons = _reasons(b, x, now) if x["state"] not in ("closed", "stopped") else ()
        # One that a resume has settled hides none behind it.
        found = next((r for r in reasons if f"breaker:{x['id']}:{x['mark']}:{r[0]}" not in b.acts), None)
        if found:
            kind, why = found
            behind = [name for name, wait in line.items() if (wait or "").startswith(f"behind {x['id']}:")]
            wait = f" Behind it wait: {facts.some(behind)}." if behind else ""
            text = f"Batch {x['id']} stopped: {why}.{wait} Decide: kit batch {x['id']}"
            out.append({"key": f"breaker:{x['id']}:{x['mark']}:{kind}", "what": why,
                        "act": ("stop", x["below"], why, None if kind == "owner" else text)})  # their own stop is no news
        key = f"breaker:{x['id']}:-:record"
        if x["below"] == "stopped" and key not in b.acts:  # `state` stops it itself, for as long as the file is bad
            text = f"Batch {x['id']} stopped: {x['stop']['why']}. It goes on by itself once that file is good"
            out.append({"key": key, "what": text, "act": ("tell", text)})
    for kind, mark, why, text in facts.main_trouble(b):
        if f"breaker:main:{mark}:{kind}" not in b.acts:
            out.append({"key": f"breaker:main:{mark}:{kind}", "what": why, "act": ("stop", kind.split(":")[0], why, text)})
    out += [{"key": key, "what": text, "act": ("tell", text)} for key, (since, text) in facts.held(b).items()
            if now - facts.seconds(since) >= facts.HELD_S and key not in b.acts]
    return out


def _reasons(b, x, now):
    """Each (kind, why) that holds. The kind names the gate or the review too: at one commit there may be a next one."""
    if x["owes"] and facts.owner_stopped(b, x):
        yield "owner", f"the owner stopped its {x['owes'][0]}"
    for key, act in b.acts.items():
        rule, name, mark = key.split(":")[:3]
        if name == x["id"] and facts.at_mark(x, rule, mark) and rule not in ("breaker", "chats") and not act["done"] \
                and act["tries"] >= 2 and act["state"] == x["state"] \
                and (rule, x["state"]) != ("merge", "merged"):  # else the batch moved on, or `main` has it: `close` ends it and tells what is owed
            yield rule, f"{rule} failed twice: {act['what']}"
    if x["state"] == "gate-lost" and facts.settled(b, f"regate:{x['id']}:{x['mark']}"):
        yield "lost", f"its gate was lost twice: {(x['gate'] or {}).get('line') or 'no result'}"
    red = facts.red(x)
    if x["state"] == "red" and any(k.startswith(f"route:{x['id']}:") and ":red:" in k and not k.endswith(f":{x['mark']}:{red}")
                                   for k in b.acts):
        yield red, "2 red gates in a row"
    if x["review"] and x["review"]["verdict"] == "changes" and x["state"] in ("red", "changes") and _changes(x) >= 2:
        yield f"changes:{x['review']['n']}", "a second review asks for changes"
    nudge = b.acts.get(facts.reminder(b, x, x["below"]))
    if nudge and nudge["done"] and not b.gap and not b.away and facts.stands_still(b, x):
        yield "idle", f"still {x['state']}, and its {x['owes'][0]} stands still after a reminder" + "".join(
            f". The owner answered \"{a['ask']}\" with \"{a['answer']}\" since the hand-in, and nobody has handed in since" for a in x["unheard"] or ())


def _changes(x):
    files = (common.work() / x["id"]).glob("review-*.json")
    return sum(facts.record(p).get("verdict") == "changes" for p in files)
