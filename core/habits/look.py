"""`kit habits`: the findings of all chats, those told already left out until they grow."""
import collections
import time

import common
from habits import again, calls, errors, owner, refusals, waste
from tally import read

CHATS = 3  # a habit of a role stands in so many chats; of the coordinator, who has one long one, in one
ALIKE = 5  # an error counts from so many chats on: then its cause is no single agent
JOB = 10  # a chat with fewer calls is no job
CALLS_KIT = ("builder", "reviewer", "coordinator")  # their work cannot be done without it
NO_ROLE = ("none", "general", "build")
GROWN, KEPT_D = 2, 90
CHORE, CHORES, LOOKED = "routine:", 3, "routines"  # done by hand again and again: the dearest, looked for once a day, for that reads all calls once more
DAY = 86_400_000


def findings(since, now, chores=True):
    """[{"key", "who", "chats", "times", "what", "example", "chat", "do"}], faults of the kit first, then the widest. It marks nothing as told.
    `chores`: also the dearest that `again` finds."""
    habit, wrong, silent, bare = (collections.defaultdict(list) for _ in range(4))
    plain = []
    with read.database() as db:
        there = calls.chats(db, since)
        for sid, c in there.items():
            some = calls.of(db, sid, since)
            for rule, (n, example) in waste.hits(c["role"], some).items():
                habit[rule, c["role"]].append((n, example, sid))
            for key, *what in errors.of(some):
                wrong[key].append((sid, c["role"], *what))
            if len(some) >= JOB and c["role"] in CALLS_KIT:
                silent[c["role"]].append((sid, any(waste.KIT.search(x.text) for x in some if x.tool == "shell")))
            if c["parent"] and c["role"] in NO_ROLE:
                plain.append((1, c["title"], sid))
            if not c["parent"] and not c["ours"]:
                bare[c["role"]] += [(sid, text) for text in [*calls.said(db, sid, since), *_asked(some)] if owner.by_number(text)]
    out = []

    def add(key, who, what, do, some):  # `some`: [(times, example, chat)]
        n, example, sid = max(some, key=lambda x: x[0])
        out.append({"key": key, "who": who, "what": what, "do": do, "chats": len({x[2] for x in some}), "times": sum(x[0] for x in some),
                    "example": calls.short(example), "chat": sid})
    for rule, one in waste.RULES.items():
        some = {who: x for (name, who), x in habit.items() if name == rule and len(x) >= (1 if who == "coordinator" else CHATS)
                and sum(y[0] for y in x) >= one.total}
        if some:
            add(rule, _who({who: len(x) for who, x in some.items()}), one.what, one.do, sum(some.values(), []))
    for key, some in wrong.items():
        if len({x[0] for x in some}) >= ALIKE:
            who = _who(collections.Counter(who for _, who in {(x[0], x[1]) for x in some}))
            sid, _, name, do, line, _ = some[-1]
            add(key, who, f"error: {name or calls.short(line, 70)}", do or f"find out why: `kit habits chat {sid}` names where it stood",
                [(1, x[4] if name else x[5], x[0]) for x in reversed(some)])
    for who, some in silent.items():
        if len(some) >= CHATS and not any(kit for _, kit in some):
            add(f"silent:{who}", who, "not one call of `kit`", "is it broken, or is the line gone from its text? `kit roles check`", [(1, "", sid) for sid, _ in some])
    if len(plain) >= CHATS:
        add("no-role", "a caller", "agents started without a role", "name one: without it no text says what it may do, and nothing is counted for it", plain)
    for who, some in bare.items():
        if len(some) >= CHATS:
            add(f"by-number:{who}", who, "texts to the owner that name a thing only by its number or short name", "say it in words, the number behind it",
                [(1, text, sid) for sid, text in some])
    for one in refusals.rules(since)[0]:
        if one["over"]:
            out.append({"key": f"refusal:{one['rule']}", "who": "the kit", "what": f"refusals, {one['soon']} of them passed within {refusals.SOON} minutes",
                        "times": one["times"], "chats": len(one["chats"]), "example": one["rule"], "chat": None,
                        "do": "a fault of the kit: the rule shuts nothing or its text names the wrong way out. Report it, do not work around it"})
    for one in again.again("agents", (now * 1000 - since) / DAY, now)[:CHORES] if chores else []:
        out.append({"key": CHORE + one["what"], "who": one["who"], "what": one["what"], "times": one["times"], "chats": one["chats"], "example": one["example"],
                    "chat": None, "do": one["do"]})
    return sorted(out, key=lambda x: (x["who"] != "the kit", -x["chats"], -x["times"], x["key"]))


def _who(chats):
    """The roles, the one with the most chats first."""
    who = [name for name, _ in sorted(chats.items(), key=lambda x: (-x[1], x[0]))]
    return ", ".join(who[:3]) + (f" and {len(who) - 3} more" if len(who) > 3 else "")


def _asked(some):
    return [" / ".join([str(q.get("question") or ""), *(str(o.get("label") or "") for o in q.get("options") or [])])
            for c in some if c.tool == "question" for q in c.given.get("questions") or []]


def _state():
    return common.work() / "kit" / "habits.json"


def fresh(some, days, told):
    """Those not told yet, and those that come twice as often as when they were told. The rate counts, so any `--since` compares."""
    return [x for x in some if x["key"] not in told or x["times"] / days >= GROWN * told[x["key"]]["times"] / told[x["key"]]["days"]]


def _line(x, before):
    grew = f" (told on {time.strftime('%m-%d', time.localtime(before['at']))} with {before['times']} in {before['days']:.3g} days)" if before else ""
    example = f", e.g. \"{x['example']}\"" if x["example"] else ""
    return f"- {x['who']}: {x['times']} x {x['what']}, in {x['chats']} chats{grew}{example}{' in ' + x['chat'] if x['chat'] else ''}. Do: {x['do']}"


def look(since, now, everything=False, top=9):
    """Prints them, and remembers which: at most `top`, and one line more."""
    days = max((now * 1000 - since) / DAY, 0.01)
    with common.lock("habits", 60):
        told = {k: v for k, v in (common.read(_state()) or {}).items() if now - v["at"] < KEPT_D * 86400}
        chores = everything or now - told.get(LOOKED, {"at": 0})["at"] >= 86400
        some = findings(since, now, chores)
        new = some if everything else fresh(some, days, told)
        for x in new if everything else new[:top]:
            before = told.get(x["key"])
            print(_line(x, None if everything else before))
            if not everything:
                told[x["key"]] = {"at": int(now), "times": x["times"], "days": days}
        if not everything:
            if chores and not any(x["key"].startswith(CHORE) for x in new[top:]):  # else the rest of them comes with the next call
                told[LOOKED] = {"at": int(now)}
            common.write(_state(), told)
    known = len(some) - len(new)
    rest = [f"{len(new) - top} more: `kit habits` again"] * (not everything and len(new) > top) + [f"{known} told before and not grown: `kit habits --all`"] * bool(known)
    print("; ".join(rest) or ("" if new else "none"), end="\n" if rest or not new else "")
    return 0
