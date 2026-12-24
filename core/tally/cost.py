"""What the chats cost: by role, model or week, one role's chats, one chat's jobs, the tokens since a moment."""
import collections
import json
import statistics
import time

import common
from tally.prices import Prices
from tally.read import CHILD, Sum, chats, database, moment, money, notes, requests, short, spend, table, total, unseen, when


def cost(a, now):
    since, until = moment(a.since, now), moment(a.until, now) if a.until else 2 ** 62
    prices = Prices()
    with database() as db:
        there = chats(db, since, until)
        if a.session:
            return _jobs(db, a, prices, since, until)
        only = (lambda r: True) if a.model in (None, "") else lambda r: a.model in r.model or a.model in (prices.real(r.model, r.at) or "")
        if a.weeks:
            return _weeks(db, there, prices, since, until, only)
        if a.model == "":
            by = spend(db, there, prices, since, until, key=lambda r: r.model)
            return _out([table(("Model", "Steps", "$", "Read from cache", "Written to cache", "Out"),
                               [(m, s.steps, money(s), short(s["read"]), short(s["write"]), short(s["out"])) for m, s in _dearest(by)])], total(by.values()), prices)
        by = spend(db, there, prices, since, until, only=only)
        mine = {sid: c for sid, c in there.items() if a.role in (None, c["role"]) and (sid in by or not a.model)}
        if not mine:
            print(f"no chat{f' of {a.role}' * bool(a.role)} from {when(since)} on")
            return 0
        if a.role:
            rows = _dearest({sid: by[sid] for sid in mine})
            lines = [table(("Began", "Chat", "$", "Steps", "Read a step", "Read from cache", "Written to cache", "Out"),
                           [(when(mine[s]["created"]), f"{mine[s]['title'][:50]} {s}", money(x), x.steps, _step(x), short(x["read"]),
                             short(x["write"]), short(x["out"])) for s, x in rows[:a.top]])]
            lines += [f"{len(rows) - a.top} more (--top)"] * (len(rows) > a.top)
        else:
            lines = [_roles(mine, by), *_helped(db, there, since, until)]
        every = total(by[sid] for sid in mine)
        head = f"{when(since)} to {a.until or 'now'}: {len(mine)} chats, {every.steps:,} steps, {every.shrinks} compactions, {money(every)}; known: " \
               f"read ${every.parts[2]:,.2f}, written ${every.parts[3] + every.parts[0]:,.2f}, out ${every.parts[1]:,.2f}"
        return _out([head, "", *lines], every, prices, "" if a.model else unseen(db, {sid: by[sid] for sid in mine}, since, until))


def middle(role, last=10, days=60):
    """(dollars, how many chats): the middle of what this role's last chats cost here, or None when no chat of it has a known price."""
    prices, sums = Prices(ask=False), []
    with database() as db:
        mine = sorted((c for c in chats(db, moment(f"{days}d", time.time())).values() if c["role"] == role), key=lambda c: c["created"])
        for one in mine[-last:]:
            sums.append(Sum())
            for r in requests(db, sid=one["id"]):
                sums[-1].add(r, prices)
    known = [x.usd for x in sums if x.steps and not x.unpriced]
    return (statistics.median(known), len(known)) if known else None


def _out(lines, every, prices, gap=""):
    print("\n".join([*lines, *notes(every, prices, gap)]))
    return 0


def _dearest(by):
    return sorted(by.items(), key=lambda x: (-x[1].usd, -x[1]["read"]))


def _step(one):
    return short((one["in"] + one["read"] + one["write"]) / (one.steps + one.shrinks)) if one.steps else "-"


def _roles(there, by):
    group = collections.defaultdict(list)
    for sid, c in there.items():
        group[c["role"]].append(by[sid])
    sums, rows = {role: total(some) for role, some in group.items()}, []
    whole = sum(x.usd for x in sums.values())
    for role, one in _dearest(sums):
        mid = {kind: short(statistics.median(x[kind] for x in group[role])) for kind in ("read", "write", "out")}
        rows.append((role, len(group[role]), money(one), f"{one.usd / whole:.0%}" if whole else "-",
                     money(one, 3, one.steps), one.steps,
                     f"{statistics.median(x.steps for x in group[role]):.0f}", _step(one),
                     f"{mid['read']} / {short(max(x['read'] for x in group[role]))}", mid["write"], mid["out"]))
    return table(("Role", "Chats", "$", "Of the known $", "$ a step", "Steps", "a chat", "Read a step", "Read from cache, middle / most", "Written", "Out"), rows)


def _helped(db, there, since, until):
    """Who used the cheap reader, and whom it was refused."""
    ran, no, first = collections.Counter(), collections.Counter(), {}
    for c in there.values():
        if c["role"] == "helper" and c["parent"] in there:
            ran[c["parent"]] += 1
    for sid in there:
        for r in db.execute("select json_extract(data, '$.state.error') error from session_part where session_id = ? and type = 'tool' and "
                            "time_created >= ? and time_created < ? and json_extract(data, '$.state.status') = 'error' and json_extract(data, "
                            "'$.name') in (?, ?) and coalesce(json_extract(data, '$.state.input.agent'), json_extract(data, "
                            "'$.state.input.subagent_type')) = 'helper' order by time_created", (sid, since, until, *CHILD)):
            no[sid] += 1
            first.setdefault(sid, _words(r["error"]))
    roles = collections.defaultdict(list)
    for sid, c in there.items():
        roles[c["role"]].append(sid)
    out, none = [], []
    for role, some in roles.items():
        if not (used := [sid for sid in some if ran[sid] or no[sid]]):
            none.append(role)
            continue
        out.append(f"helper, asked by {role}: {len(used)} of {len(some)} chats, {sum(ran[s] for s in some)} ran, {sum(no[s] for s in some)} refused"
                   + next((f': "{first[s][:80]}"' for s in some if s in first), ""))
    return out + [f"helper, never asked by: {', '.join(sorted(none))}"] * bool(none)


def _words(raw):
    try:
        said = json.loads(raw)
    except (TypeError, ValueError):
        return str(raw)
    return str(said.get("message") or said) if isinstance(said, dict) else str(said)


def _weeks(db, there, prices, since, until, only):
    week = lambda r: time.strftime("%G-W%V", time.localtime(r.at / 1000))  # noqa: E731
    by = spend(db, there, prices, since, until, key=lambda r: (there[r.sid]["role"], week(r)), only=only)
    names = sorted({w for _, w in by})
    roles = _dearest({role: total(x for (r, _), x in by.items() if r == role) for role in {r for r, _ in by}})
    return _out([table(("Role", *names), [(role, *(money(by[role, w], 0) if (role, w) in by else "-" for w in names)) for role, _ in roles])],
                total(by.values()), prices)


def _jobs(db, a, prices, since, until):
    """Each message of a chat, with what the requests after it cost; `--tree`: and the children that it started, and theirs."""
    row = db.execute("select title from session_v2 where id = ?", (a.session,)).fetchone() or common.refuse(
        f"no chat {a.session}", "its id stands in kit tally cost --role <role>", 2)
    jobs = [{"at": r["time_created"], "text": " ".join(str(r["text"] or "").split()), "own": Sum(), "kids": []} for r in db.execute(
        "select time_created, json_extract(data, '$.text') text from session_message where session_id = ? and type = 'user' order by seq", (a.session,))]
    jobs = jobs or [{"at": 0, "text": "", "own": Sum(), "kids": []}]
    of = lambda at: next((j for j in reversed(jobs) if j["at"] <= at), jobs[0])  # noqa: E731
    for r in requests(db, since, until, a.session):
        of(r.at)["own"].add(r, prices)
    if a.tree:
        kids, todo = {}, [a.session]
        while todo:
            up = todo.pop()
            for r in db.execute("select id, time_created from session_v2 where parent_id = ?", (up,)):
                kids[r["id"]] = kids.get(up, r["time_created"])  # a grandchild counts where its parent does
                todo.append(r["id"])
        for sid, one in spend(db, kids, prices, since, until).items():
            of(kids[sid])["kids"].append(one)
    rows = sorted(((total([j["own"], *j["kids"]]), j) for j in jobs), key=lambda x: -x[0].usd)
    rows = [(every, j) for every, j in rows if every.steps + every.shrinks]
    every = total(x for x, _ in rows)
    head = f"{row['title']}, from {when(since)} on: {len(rows)} jobs, {money(every)}" + (
        f", with {sum(len(j['kids']) for _, j in rows)} children" if a.tree else "; what its children cost: --tree")
    lines = [table(("At", "$", "Steps", "Out", "Children", "Asked"), [
        (when(j["at"]), money(x), j["own"].steps, short(j["own"]["out"]), f"{len(j['kids'])}, {money(total(j['kids']))}" if j["kids"] else "-",
         j["text"][:60]) for x, j in rows[:a.top]])]
    return _out([head, "", *lines, *[f"{len(rows) - a.top} more (--top)"] * (len(rows) > a.top)], every, prices)


def since(a, now):
    """The tokens of each chat since a moment, by default since the limit began that runs now."""
    prices = Prices()
    with database() as db:
        at, why = (moment(a.moment, now), "") if a.moment else _limit(db, now)
        there = {sid: c for sid, c in chats(db, at).items() if not a.chats or any(x in (sid, c["role"]) or x in c["title"] for x in a.chats)}
        by, last = collections.defaultdict(Sum), {}
        for r in requests(db, at):
            if r.sid in there:
                by[r.sid].add(r, prices)
                if r.tokens and r.step and (r.sid not in last or r.at >= last[r.sid].at):
                    last[r.sid] = r
        most = common.owner("context") or common.CONTEXT
        size = {sid: r.tokens[0] + r.tokens[2] + r.tokens[3] for sid, r in last.items()}
        rows = sorted(by.items(), key=lambda x: -sum(x[1].tokens))
        cells = [(f"{there[s]['role']}: {there[s]['title'][:40]}", x.steps, *(f"{n:,}" for n in x.tokens), money(x),
                  short(size.get(s)) + " TOO LONG" * (size.get(s, 0) > most), last[s].model if s in last else "-") for s, x in rows[:a.top]]
        every = total(by.values())
        gap = unseen(db, by, at)
        cells.append((f"ALL {len(rows)}", every.steps, *(f"{n:,}" for n in every.tokens), money(every), "", ""))
    return _out([f"since {when(at)}{why}", "", table(("Chat", "Steps", "In", "Out", "Read from cache", "Written to cache", "$", "Context now", "Model"), cells)]
                + [f"{len(rows) - a.top} more (--top)"] * (len(rows) > a.top), every, prices, gap)


LIMITS = {"five_hour": 5 * 3600, "seven_day": 7 * 86400}


def _limit(db, now):
    """(start, words) of the shortest limit that runs, as the provider last named its end with an answer."""
    for (raw,) in db.execute("select json_extract(data, '$.native.rateLimit.unifiedWindows') from session_message where type = 'assistant' and "
                             "time_created > ? and json_extract(data, '$.native.rateLimit.unifiedWindows') is not null order by time_created desc "
                             "limit 1", ((now - 86400) * 1000,)):
        said = json.loads(raw)
        for name, long in LIMITS.items():
            if (end := (said.get(name) or {}).get("resetsAt") or 0) > now:
                used = said[name].get("utilization")
                return int((end - long) * 1000), f", when the {name.replace('_', '-')} limit began" + (f"; {used:.0%} of it is used" if used is not None else "")
    common.refuse("no answer of the last day names a limit that runs", "kit tally since 5h", 2)
