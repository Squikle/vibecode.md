"""The builder of a job at its gate or in review is kept warm while that costs less than its cold start; a role's chat over the
owner's `context` is told once to write down what is open and to end. The numbers and the sum: `warm/look.py`."""
from tick import facts
from warm import look as warm

RULE = "chats"
FAR = 1.2  # so far over the line a chat is that the coding tool would have shortened, had it been set to do it there


def look(batches, engine, now):
    if batches.away:
        return []
    waiting = {engine.session_id("builder", x["id"]): x for x in batches if x["state"] == "checking"}
    roles = [s for s in batches.sessions.values() if warm.is_role(batches, s) and (warm.told_key(s["id"]) in batches.acts or _in_use(s, now))]
    seen = warm.last(engine, {*waiting, *(s["id"] for s in roles)})
    return [*_pings(batches, waiting, seen), *_long(batches, roles, seen)]


def _pings(b, waiting, seen):
    out = []
    for sid, x in waiting.items():
        if warm.job(b, x, seen)[0] == "due":
            n = sum(act["done"] for act in warm.pings(b, x)) + 1
            out.append({"key": f"{RULE}:{x['id']}:{x['mark']}:ping-{n}", "what": f"kept {x['id']}'s builder warm",
                        "act": ("send", sid, f"{warm.PING}: {x['id']} is at its gate or in review, and a fix may come. Do nothing, call no tool, answer only: ok")})
    return out


def _in_use(s, now):
    """A message to a chat that rests would only cost: it hears of its limit when it works again."""
    return s["busy"] or not s["parent"] and not s["ours"] and bool(s["idle_since"]) and now - facts.seconds(s["idle_since"]) < warm.AWAKE_S


def _long(b, roles, seen):
    out, top = [], warm.most()
    for s, size in warm.full(b, {x["id"]: seen[x["id"]] for x in roles if x["id"] in seen}):
        key = warm.told_key(s["id"])
        told = b.acts.get(key) or {}
        if told.get("done"):
            out.append({"key": key, "what": told["what"], "act": None})
        elif _in_use(s, b.now):
            next_one = " The next coordinator reads `Now.md` and the backlog, no note of yours: an ask that waits needs its row (`kit plan add`), a question `kit ask`. Then tell the owner to open a new chat, which goes on from there." \
                if b.roles[s["role"]].get("default") else ""
            out.append({"key": key, "what": f"{s['title']} is at {size // 1000}k tokens, over {top // 1000}k: told to end", "act": ("send", s["id"],
                f"Your chat is at {size // 1000}k tokens, over the owner's `context` of {top // 1000}k. {warm.NORMAL} Take no new work. {warm.ends(s['id'])}{next_one} "
                f"From now on starts, searches and web pages are refused here.{warm.way(s['id'])}")})
    return [*out, *_higher(b, seen, top)]


def _higher(b, seen, top):
    """The coding tool shortens a chat by itself, and here only far above `context`: the coordinator hears it once for each `context`."""
    one = max((x for sid, x in seen.items() if sid in b.sessions and warm.is_role(b, b.sessions[sid]) and (x["context"] or 0) > top * FAR), key=lambda x: x["context"], default=None)
    to = facts.coordinator(b)
    if not one or not to or not _in_use(b.sessions[to], b.now):
        return []
    row, size = warm.price(one["model"], one["context"]), f"{one['context'] // 1000}k"
    cost = f", about {warm.money(one['context'] * row['read'] / 1e6)} at {size}" if row else ""
    text = f"A chat grew to {size} tokens and was not shortened by the coding tool, so its own line lies above the owner's `context` of {top // 1000}k. That is allowed and stops nothing, " \
           f"but unusual: each step reads the whole chat again{cost}. Say it to the owner once. The way back: `input` of {one['model']} under `models` in `.kit/kit.json` is {round(top / .7)}: 30 % of it stays free"
    return [{"key": f"{RULE}:-:higher-than-{top}", "what": f"chats are shortened above {top // 1000}k only", "act": ("tell", text)}]
