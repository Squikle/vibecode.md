"""The builder of a job at its gate or in review is kept warm while that costs less than its cold start; a role's chat over the
owner's `context` is told once to write down what is open and to end. The numbers and the sum: `warm/look.py`.
Of two coordinator chats at work each is told once of the other one."""
import common
from branch import records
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
    return [*_pings(batches, waiting, seen), *_long(batches, roles, seen), *_two(batches)]


def _pings(b, waiting, seen):
    out = []
    for sid, x in waiting.items():
        if warm.job(b, x, seen)[0] == "due":
            n = sum(act["done"] for act in warm.pings(b, x)) + 1
            out.append({"key": f"{RULE}:{x['id']}:{x['mark']}:ping-{n}", "what": f"kept {x['id']}'s builder warm",
                        "act": ("send", sid, f"{warm.PING}: {x['id']} is at its gate or in review, and a fix may come. Do nothing, call no tool, answer only: ok")})
    return out


def _two(b):
    """The news goes to one chat, where the owner wrote last. Another one that has work of its own running would wait for it in vain, and
    news to both would start the same work twice: so each hears once of the other, and the owner's page says it for as long as it holds."""
    to, out = facts.coordinator(b), []
    for s in facts.talks(b):
        # A full chat that was told to end goes over to the new one: that is no accident, but where the owner let it go on it is one more.
        if s["id"] == to or not (work := _work(b, s)) or warm.refusal(s["id"]).startswith("FULL"):
            continue
        new, old = (f'"{x["title"]}" (since {facts.clock(x["began"], b.now)})' for x in (b.sessions[to], s))
        way = "The chat they write in gets the news; they go on in one of the two and close the other"
        head, pair = "The owner has two coordinator chats at work in this project: this one, and", sorted((to, s["id"]))
        for sid, other, text in ((s["id"], to, f"{head} {new}. They wrote there last, so the news and the questions of the kit go there, also about what this one has running ({work}). "
                                               "Start nothing new until they say which one goes on."),
                                 (to, s["id"], f"{head} {old}, which has work running: {work}. They wrote here last, so the news and the questions of the kit come to you, also about that. "
                                               "Do not start that work again; `kit batch` shows every open job.")):
            out.append({"key": f"{RULE}:{sid}:{other}:two", "what": f"told of the other coordinator chat, {new if sid == s['id'] else old}", "act": ("send", sid, f"{text} Say it to the owner now, as \"you\": {way}.")})
        out.append({"key": f"{RULE}:{pair[0]}:{pair[1]}:two:page", "act": None,
                    "what": f"Two coordinator chats are at work. The news goes to {new}, where you wrote last; {old} hears nothing of what it has running: {work}. Go on in one of the two and close the other: the one you write in gets the news"})
    return out


def _work(b, s):
    """What this chat has running, in words, or "": an old one that only stands open has nothing. A record of before v3.1.0 does not say
    which chat started the job: it may be each that was there then."""
    kept = {x["id"]: records.whole(common.work() / x["id"] / "batch.json", "batch") or {} for x in b if x["state"] not in ("merged", "closed", "stopped")}
    jobs = [name for name, job in kept.items() if job.get("chat") and _above(b, job["chat"]) == s["id"]]
    perhaps = [name for name, job in kept.items() if "chat" not in job and job.get("at", "") >= s["began"]]
    busy = s["busy"] or s["waits"] or any(x["parent"] and x["busy"] and _above(b, x["id"]) == s["id"] for x in b.sessions.values())
    return f"{facts.some(jobs)}, still open" if jobs else "its own turn" if busy else f"perhaps {facts.some(perhaps)}, still open (no record says which chat started it)" if perhaps else ""


def _above(b, sid):
    """The chat that a session began in."""
    while (at := b.sessions.get(sid)) and at["parent"]:
        sid = at["parent"]
    return sid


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
