"""`kit warm`: which chats are kept warm, why, and what it has cost. The guard `ctx.js` asks `--check` and `--resume`."""
import time

import common
from tick import facts, run
from warm import look

USAGE = "kit warm [--why <id> | --role <role> | --times]"


def main(argv: list[str]) -> int:
    match argv[1:]:
        case []:
            return show()
        case ["--why", name]:
            return why(name)
        case ["--role", name]:
            return chats(_look(), name)
        case ["--times"]:
            return times()
        case ["--check", sid]:
            return answer(look.refusal(sid))
        case ["--resume", sid]:
            return answer(look.hint(sid))
    common.refuse(f"cannot read {' '.join(argv)!r}", USAGE, 2)


def answer(text):
    """Exit code 1: the guard refuses with this text."""
    print(text)
    return int(text.startswith(("FULL: ", "COLD: ")))


def _look():
    record = {"acts": {}, "stopped": {}, **(common.read(common.work() / "kit/state.json") or {})}
    b = facts.look(record, time.time())
    if b.away:
        common.refuse(b.away, "kit status", 2)
    return facts.fill(b)


def show():
    b = _look()
    seen = look.last(b.engine, b.sessions)
    for x in b:
        if x["state"] == "checking":
            _job(b, x, seen)
    return chats(b, None, seen)


def why(name):
    b = _look()
    x = next((x for x in b if x["id"] == name), None) or common.refuse(f"no batch {name}", "kit batch lists them")
    _job(b, x, look.last(b.engine, [b.engine.session_id("builder", name)]))
    return 0


def _job(b, x, seen):
    sid = b.engine.session_id("builder", x["id"])
    word, reason = look.job(b, x, seen)
    if word in ("due", "warm") and (off := clock(b)):
        word, reason = "left", off
    print(f"{'KEPT' if word in ('due', 'warm') else word.upper()} {x['id']}, its builder: {reason}")
    one = seen.get(sid)
    if one and one["context"]:
        row = look.price(one["model"], one["context"])
        count, usd, kept = look.spent(b.engine, sid)
        had = f"{count} pings so far: {look.money(usd)}, {kept:.0%} read from what was kept" if count else "no ping yet"
        cold = f"; a cold start: {look.money(one['context'] * row['write'] / 1e6)}, as much as {look.worth(row, one['context'])} pings at most" if row else ""
        print(f"  {one['context'] // 1000}k tokens, stands still for {look.minutes(b.now - one['at'])}; {had}{cold}")


def clock(b):
    """Why nobody sends a ping now, or None."""
    last = (common.read(common.work() / "kit/state.json") or {}).get("last_ok")
    if run.mode("chats") != "live":
        return "the rule `chats` is off, so the clock sends none; to turn on that rule alone, on the owner's word: `kit tick mode chats live`"
    return None if last and b.now - facts.seconds(last) < facts.GAP_S else "the clock does not run, so none goes out: `kit status`"


def chats(b, role, seen=None):
    """The chats of the roles that are still warm, the newest first; with `role` also the cold ones of the last day."""
    seen = look.last(b.engine, b.sessions) if seen is None else seen
    top, rows = look.most(), 0
    for s in sorted((s for s in b.sessions.values() if s["id"] in seen and look.is_role(b, s)), key=lambda s: -seen[s["id"]]["at"]):
        one = seen[s["id"]]
        idle, size = b.now - one["at"], one["context"]
        if role and s["role"] != role or not role and idle >= look.WARM_S:
            continue
        rows += 1
        state = "at work" if s["busy"] else f"{'warm' if idle < look.WARM_S else 'COLD'}, stands still for {look.minutes(idle)}"
        long = "just compacted" if size is None else f"{size // 1000}k tokens{f', past the {top // 1000}k of `context`' if size > top else ''}"
        print(f"{s['role']} \"{s['title']}\" {s['id']}: {state}, {long}")
    if not rows:
        print(f"WARM no chat{f' of {role} in the last day' if role else ' of a role in the last hour'}")
    return 0


def times():
    found = look.times(common.engine())
    print("After a pause of | turns | of them cold (7 days, this project)")
    for (who, low, high), (cold, turns) in sorted(found.items(), key=lambda x: (x[0][0] or "", x[0][1])):
        print(f"{who} {low} to {high} min | {turns} | {cold} ({cold / turns:.0%})" if high < 10 ** 6 else f"{who} over {low} min | {turns} | {cold} ({cold / turns:.0%})")
    return 0
