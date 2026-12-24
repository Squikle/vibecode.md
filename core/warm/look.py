"""How old and how long a chat is, what it costs to go on with it, and whether a ping is worth its price. Only looks.

A provider keeps what a chat has sent for an hour after its last request: until then the next message reads it at a tenth of the
price or less, after that it pays for all of it again."""
import re
import time

import common
from roles import roles
from tick import facts

WARM_S = 60 * 60  # `kit warm --times` over a week: of 66 turns after 45 to 60 minutes one was cold, of 75 after more than an hour all
PING_S, LATE_S = 45 * 60, 55 * 60  # a ping goes out between the two; later it could come when the hour is over
MOST = 19  # pings for one wait, a cap for prices nobody foresaw: with those of `roles/models.json` (a written token 1.25 of the plain price, a read one 0.05) the sum ends sooner
NEW, OUT = 1000, 750  # tokens a ping writes and answers beside what it reads: the mean of 79 pings of a week
AGAIN = 3 / 74  # so many pings of that week found nothing kept any more and paid for the whole chat
MEASURED = "claude-agent/"  # the provider that hour was measured with; the same model of another one may be kept for 5 minutes only
AWAKE_S = 10 * 60  # a chat of the owner's own that ended its turn so lately is still in use
SMALL = 50_000  # a cold chat of fewer tokens costs hardly more than a new one that reads its files
ROWS = 5  # the newest requests to look at for one with a number: one that runs or failed has none
PING = "Keep-warm ping"
YES = re.compile(r'^[ \t>*`-]*Owner yes:[ \t*`]*"([^"\r\n]*\S[^"\r\n]*)"', re.M)


def last(engine, sids):
    """{id: {"context": tokens, or None after a compaction, "at": when, "model", "cold": it paid for more than half anew}} by the
    newest request that has a number. A chat without one is left out: nobody knows how long it is."""
    out = {}
    if not hasattr(engine, "database"):
        return out
    with engine.database() as db:
        for sid in sids:
            for r in db.execute("select type, coalesce(json_extract(data, '$.time.completed'), time_created) at, json_extract(data, '$.model.providerID') "
                                "|| '/' || json_extract(data, '$.model.id') model, coalesce(json_extract(data, '$.tokens.input'), 0) + "
                                "coalesce(json_extract(data, '$.tokens.cache.read'), 0) + coalesce(json_extract(data, '$.tokens.cache.write'), 0) size, "
                                "coalesce(json_extract(data, '$.tokens.cache.read'), 0) kept "
                                "from session_message where session_id = ? and type in ('assistant', 'compaction') order by seq desc limit ?", (sid, ROWS)):
                if r["type"] == "compaction" or r["size"]:
                    out[sid] = {"context": r["size"] if r["type"] == "assistant" else None, "at": r["at"] / 1000, "model": r["model"] or "-",
                                "cold": r["kept"] < r["size"] / 2}
                    break
    return out


def most():
    """The owner's limit for one chat."""
    return common.owner("context") or common.CONTEXT


def price(model, size):
    """{"in", "out", "read", "write"} in $ for a million tokens of a request of `size`, or None."""
    tail = lambda name: name.rpartition("/")[2]
    rows = [*roles.models(common.home()).values(), *common.read(common.HERE / "roles/models.json")["older"]]
    said = next((x["price"] for same in (str, tail) for x in rows if x.get("price") and same(x["id"]) == same(model)), None)
    steps = said if isinstance(said, list) else [said] if said else []
    row = next((x for x in reversed(steps) if size > x.get("over", -1)), {})
    return row if all(row.get(kind) for kind in ("in", "out", "read", "write")) else None


def worth(row, size):
    """How many pings of a chat of `size` tokens cost no more than its cold start. In a small one the answer costs more than the reading.
    Some pings pay for the whole chat themselves (`AGAIN`): that share of a cold start is in the price of each."""
    saved = size * (row["write"] - row["read"])
    return min(MOST, int(saved / (size * row["read"] + NEW * row["write"] + OUT * row["out"] + AGAIN * saved) + 1e-6))


def pings(b, x):
    """The acts of the pings of this wait. A new commit begins a new one."""
    return [act for key, act in b.acts.items() if key.startswith(f"chats:{x['id']}:{x['mark']}:ping-")]


def limited(now):
    """Why the usage limit allows no ping, or None. Where there should be a number and is none, it allows none."""
    try:
        from tick import limit
    except ImportError:  # the part that knows it is not there yet
        return "nobody here knows how much of the usage limit is gone"
    if limit.pacer() and not limit.known(now):
        return "how much of the usage limit is gone is not known just now"
    return limit.stops(now)


def job(b, x, seen):
    """(`due`, `warm`, `cold` or `left`, why) of the builder of batch `x`: the first line that holds. In doubt no ping."""
    sid = b.engine.session_id("builder", x["id"])
    s, one, had = b.sessions.get(sid), seen.get(sid), pings(b, x)
    if common.owner("warm") == "off":
        return "left", "the owner switched it off"
    if x["state"] != "checking":
        return "left", f"no work is coming: it is {x['state']}"
    if not s or s["closed"]:
        return "left", "its chat is closed, or a day old"
    if s["busy"] or s["waits"]:
        return "left", "it is at work"
    if s["stopped"] or s["failed"]:
        return "left", "the owner stopped it" if s["stopped"] else f"it broke off: {s['failed']}"
    if not one or not one["context"]:
        return "left", "how long its chat is, is not known"
    if not one["model"].startswith(MEASURED):
        return "left", f"for how long {one['model']} keeps a chat was not measured"
    row, idle = price(one["model"], one["context"]), b.now - one["at"]
    if idle >= WARM_S:
        return "cold", "the next message reads all of it anew, and so would a ping"
    if not row:
        return "left", f"no price of {one['model']} is known"
    if any(not act["done"] and act["tries"] >= 2 for act in had):  # the tick tries an act no third time
        return "left", "two pings failed"
    if len(had) >= worth(row, one["context"]):
        return "left", f"{len(had)} pings went out, one more would cost more than its cold start"
    if any(act["done"] for act in had) and one.get("cold"):  # one that failed never went out
        return "left", "its last ping paid for the whole chat anew, so the cache is not kept for an hour here"
    if idle >= LATE_S:
        return "left", "a ping could come when its hour is over"
    if why := limited(b.now):
        return "left", why
    since = max([one["at"], *(facts.seconds(act["at"]) for act in had if act["done"])])
    if b.now - since < PING_S:
        return "warm", f"the next ping is due at {facts.clock(facts.iso(since + PING_S), b.now)}"
    return "due", "a ping goes out at the next tick"


def full(b, seen):
    """[(a role's chat, its tokens)] of those over the owner's limit."""
    top = most()
    return [(s, seen[s["id"]]["context"]) for s in b.sessions.values() if is_role(b, s) and (seen.get(s["id"]) or {}).get("context") and seen[s["id"]]["context"] > top]


def is_role(b, s):
    return not s["closed"] and "model" in b.roles.get(s["role"], {})


# What the guard asks

def refusal(sid):
    """What a search or a start in this chat is answered: the limit's sentence; "FREE" by the owner's word; "" where nothing is known
    or the chat is small again."""
    act = (((common.read(common.work() / "kit/state.json") or {}).get("acts")) or {}).get(told_key(sid)) or {}
    engine = common.engine()
    size, top = (last(engine, [sid]).get(sid) or {}).get("context"), most()
    if not act.get("done") or not size or size <= top:
        return ""
    if allowed(engine, sid, act["at"]):
        return "FREE"
    return f"FULL: this chat is at {size // 1000}k tokens, over the owner's `context` of {top // 1000}k, so it takes no new work: no start, no search, no web page. " \
           f"{NORMAL} {ends(sid)}{way(sid)}"


NORMAL = "That is normal after long work and no fault: a fresh chat costs less at each step. Do not offer a higher `context` as the way out."


def ends(sid):
    """What a chat over the limit still does. The chat of a job hands it in: no other one can take the job over."""
    if sid.startswith("ses_kit"):
        return "Finish this job and hand it in as your brief says, that is not new work. A search it still needs goes through the shell."
    return "Finish what you have begun, or commit it as it stands (reading, editing, tests and commits go on); write down what is open, say what is left, end."


WAY = 'Only the owner can let it go on: ask them, and quote what they answer in your text as a line `Owner yes: "<their words>"`, then try again.'


def way(sid):
    """Not for the chat of a job: a builder that asks and ends its turn stands still, and its job is stopped for it."""
    return "" if sid.startswith("ses_kit") else f" {WAY}"


def told_key(sid):
    return f"chats:{sid}:long:page"  # `:page`: the tick forgets it once the rule names it no more


def allowed(engine, sid, since):
    """Somebody in this chat quotes what the owner said after `since`, or the owner wrote the line."""
    for m in engine.messages(sid, since):
        for words in YES.findall(m["text"]):
            if m["who"] == "owner" or (said := engine.owner_said(words)) and said["at"] >= since:
                return True
    return False


def hint(sid):
    """What going on with a cold chat costs, and what a new one does; "" where that is no question. A builder's fix goes to the
    chat that built it, whatever it costs."""
    engine, now = common.engine(), time.time()
    who, one = engine.who(sid), last(engine, [sid]).get(sid)
    if not who or not one or sid.startswith("ses_kit") or not one["model"].startswith(MEASURED) or not (one["context"] or 0) > SMALL or now - one["at"] < WARM_S:
        return ""
    entry, row = roles.table(common.home()).get(who["agent"], {}), price(one["model"], one["context"])
    rules = entry.get("brief_tokens")
    cost = f", about {money(one['context'] * row['write'] / 1e6)}" if row else ""
    new = f"its rules, about {money(rules * row['write'] / 1e6)}" if row and rules else "its rules"
    return f"COLD: this chat stood still for {minutes(now - one['at'])}, so its next message pays for all of its {one['context'] // 1000}k tokens anew{cost}. " \
           f"A new one pays for {new}, and for what you name it to read. Leave `sessionID` out and name the files; or, if what this one knows is " \
           "needed, send the same call again: it goes through."


# What it has cost

def spent(engine, sid):
    """(how many pings this chat had, their $ or None, how much of what they sent was still kept, 0 to 1)."""
    count, usd, sent, kept, mine = 0, 0.0, 0, 0, False
    if not hasattr(engine, "database"):
        return count, usd, kept
    with engine.database() as db:
        for r in db.execute("select type, json_extract(data, '$.text') text, json_extract(data, '$.model.providerID') || '/' || json_extract(data, '$.model.id') model, "
                            "json_extract(data, '$.tokens.input') i, json_extract(data, '$.tokens.output') o, json_extract(data, '$.tokens.cache.read') r, "
                            "json_extract(data, '$.tokens.cache.write') w from session_message where session_id = ? and type in ('user', 'synthetic', 'assistant') "
                            "order by seq", (sid,)):
            if r["type"] != "assistant":
                mine = (r["text"] or "").startswith(PING)
                count += mine
            elif mine:
                i, o, read, w = (r[key] or 0 for key in "iorw")
                sent, kept = sent + i + read + w, kept + read
                row = price(r["model"] or "-", i + read + w)
                usd = usd + (i * row["in"] + o * row["out"] + read * row["read"] + w * row["write"]) / 1e6 if row and usd is not None else None
    return count, usd, kept / sent if sent else 0


def times(engine, days=7):
    """{(provider, minutes from, to): [cold turns, turns]} of this project: was a chat still kept after so long a pause? A turn is
    cold when it wrote more than half of what it sent. Chats under 30,000 tokens say little."""
    edges, out = (0, 5, 30, 45, 55, 60, 70, 10 ** 6), {}
    with engine.database() as db:
        for chat in engine.chats(db)[0]:
            before = None
            for r in db.execute("select time_created at, json_extract(data, '$.time.completed') ended, json_extract(data, '$.model.providerID') who, json_extract(data, "
                                "'$.model.id') model, coalesce(json_extract(data, '$.tokens.input'), 0) i, coalesce(json_extract(data, '$.tokens.cache.read'), 0) r, "
                                "coalesce(json_extract(data, '$.tokens.cache.write'), 0) w from session_message where session_id = ? and type = 'assistant' and "
                                "time_created >= ? order by seq", (chat["id"], (time.time() - days * 86400) * 1000)):
                if not (size := r["i"] + r["r"] + r["w"]):
                    continue
                if before and before[1] == r["model"] and size > 30_000:
                    pause = max(0, r["at"] - before[0]) / 60_000
                    low = max(x for x in edges if x <= pause)
                    row = out.setdefault((r["who"], low, edges[edges.index(low) + 1]), [0, 0])
                    row[0] += r["w"] > size / 2
                    row[1] += 1
                before = r["ended"] or r["at"], r["model"]
    return out


def money(usd):
    return "$ unknown" if usd is None else f"${usd:.2f}" if usd >= 0.1 else f"${usd:.3f}"


def minutes(seconds):
    return f"{int(seconds // 60)} minutes" if seconds < 2 * 3600 else f"{int(seconds // 3600)} hours"
