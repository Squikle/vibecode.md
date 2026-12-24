"""The last days side by side: money, merges, hours at work, tools, gates, reviews. Numbers only: why one moved is for its reader."""
import collections
import json
import re
import statistics
import time

import common
from branch import records
from tally import reviews
from tally.merges import log, merges
from tally.prices import Prices
from tally.read import CHILD, a_merge, chats, database, money, notes, placed, requests, short, spend, table, total, unseen, when

PAUSE_S = 90  # longer without a step, or in one call: the agent waits, for a child, a test run or the owner
SEARCH = re.compile(r"\bgit grep\b|\brg\b|\bgrep\b|findstr|\bkit(?:\.py)? grep\b")  # exit 1: no hit, no failure


def days(now, count=4):
    t = time.localtime(now)
    edges = [int(time.mktime((t.tm_year, t.tm_mon, t.tm_mday - count + 1 + n, 0, 0, 0, 0, 0, -1)) * 1000) for n in range(count + 1)]
    at = lambda ms: next((i for i in range(count) if edges[i] <= ms < edges[i + 1]), None)  # noqa: E731
    prices = Prices()
    with database() as db:
        there = chats(db, edges[0])
        by = spend(db, there, prices, edges[0], edges[-1], key=lambda r: (at(r.at), r.sid))
        most = [0] * count
        for r in requests(db, edges[0], edges[-1]):
            if r.sid in there and r.tokens:
                most[at(r.at)] = max(most[at(r.at)], r.tokens[0] + r.tokens[2] + r.tokens[3])
        hours, calls = _work(db, there, edges, at)
        whose = placed(db, there, edges[-1])
        part = spend(db, there, prices, edges[0], edges[-1], key=lambda r: (at(r.at), whose(r)))
        whole = {sid: total(one for (_, who), one in by.items() if who == sid) for sid in there}
        gap = unseen(db, whole, edges[0], edges[-1])
    sums = [total(x for (i, _), x in by.items() if i == day) for day in range(count)]
    done, lines = _merged(edges, at)
    a_job = [a_merge({x: part[day, x] for x in ("own", "other", "unclear")}, done[day], 0)[2] for day in range(count)]
    print(table(("", *(time.strftime("%a %Y-%m-%d", time.localtime(x / 1000)) for x in edges[:-1])),
                [*_money(there, by, sums, most), *_output(sums, done, a_job, lines, hours), *_calls(calls), *_gates(at, count), *_reviews(edges, at, count)]))
    print(f"\n{when(now * 1000)}: the last day still runs. `-`: nothing to count. An hour at work leaves out each pause over {PAUSE_S} s.")
    print("\n".join(notes(total(sums), prices, gap)))
    return 0


def _part(n, of):
    return f"{n / of:.0%}" if of else "-"


def _top(some, say, n=3):
    return ", ".join(say(k, v) for k, v in some.most_common(n) if v) or "-"


def _money(there, by, sums, most):
    roles, dear = [collections.Counter() for _ in sums], [("-", None)] * len(sums)
    for (day, sid), one in by.items():
        roles[day][there[sid]["role"]] += one.usd
        dear[day] = max(dear[day], (there[sid]["role"], one), key=lambda x: x[1].usd if x[1] else -1)
    return [("$", *map(money, sums)),
            ("$ a step", *(money(x, 3, x.steps) for x in sums)),
            ("read a step", *(short((x["in"] + x["read"] + x["write"]) / (x.steps + x.shrinks)) if x.steps else "-" for x in sums)),
            ("largest step", *(short(n) if n else "-" for n in most)),
            ("compactions", *(x.shrinks for x in sums)),
            ("dearest chat", *(f"{role} {money(one, 0)}" if one else "-" for role, one in dear)),
            ("roles, of the known $", *(_top(c, lambda k, v, c=c: f"{k} {_part(v, sum(c.values()))}") for c in roles))]


def _merged(edges, at):
    done, lines, day = [0] * (len(edges) - 1), [0] * (len(edges) - 1), None
    for m in merges():
        if (i := at(m["at"] * 1000)) is not None:
            done[i] += 1
    for row in log("--first-parent", "-m", "--numstat", "--format=@%ct", f"--since={edges[0] // 1000 - 86400}"):
        cells = row.split("\t")
        if row.startswith("@"):
            day = at(int(row[1:]) * 1000)
        elif day is not None and len(cells) == 3 and cells[0] != "-" and not cells[2].endswith(".md"):
            lines[day] += int(cells[0]) + int(cells[1])
    return done, lines


def _output(sums, done, a_job, lines, hours):
    all_h = [sum(h.values()) for h in hours]
    return [("merges", *done), ("$ a merge", *a_job),
            ("lines changed, no .md", *(f"{n:,}" for n in lines)),
            ("hours at work, all agents", *(f"{h:.1f}" for h in all_h)),
            ("hours by role", *(_top(h, lambda k, v: f"{k} {v:.1f}") for h in hours)),
            ("$ an hour at work", *(money(x, 2, h) for x, h in zip(sums, all_h))),
            ("merges an hour at work", *(f"{n / h:.2f}" if h else "-" for n, h in zip(done, all_h)))]


def _work(db, there, edges, at):
    """({role: hours at work}, counts of the tool calls) of each day."""
    hours, calls = ([collections.Counter() for _ in edges[1:]] for _ in range(2))
    for sid, chat in there.items():
        end = None
        for r in db.execute("select time_created a, time_updated b, type, case when type = 'tool' then json_extract(data, '$.name', '$.state.status', "
                            "'$.state.metadata.exit', '$.state.input.command', '$.state.input.sessionID', '$.state.input.offset', "
                            "'$.state.input.limit') end said, case when type = 'tool' then json_extract(data, '$.state.error') end error "
                            "from session_part where session_id = ? and time_created >= ? order by time_created", (sid, edges[0])):
            began = end if end is not None and r["a"] - end <= PAUSE_S * 1000 else r["a"]
            for i, (low, high) in enumerate(zip(edges, edges[1:])):
                if r["b"] - r["a"] <= PAUSE_S * 1000 and (ms := min(r["b"], high) - max(began, low)) > 0:
                    hours[i][chat["role"]] += ms / 3_600_000
            end = max(end or 0, r["b"])
            if r["said"] and (day := at(r["a"])) is not None:
                _call(calls[day], json.loads(r["said"]), r["error"])
    return hours, calls


def _call(n, said, error):
    name, state, code, command, child, offset, limit = said
    n["all"] += 1
    n["failed"] += state == "error" or code not in (None, 0) and not (code == 1 and SEARCH.search(command or ""))
    n["denied"] += state == "error" and bool(re.search(r"permission.(?:denied|rejected)|denied by", str(error), re.I))
    n["read"] += name == "read"
    n["whole"] += name == "read" and offset is None and limit is None
    if name in CHILD:
        n["child"] += state != "error"
        n["again"] += state != "error" and bool(child)
        n["no child"] += state == "error"


def _calls(calls):
    return [("tool calls", *(f"{n['all']:,}" for n in calls)), ("of them failed", *(f"{n['failed']}, {_part(n['failed'], n['all'])}" for n in calls)),
            ("no permission", *(n["denied"] for n in calls)), ("files read whole", *(_part(n["whole"], n["read"]) for n in calls)),
            ("children: new, sent on, failed", *(f"{n['child'] - n['again']}, {n['again']}, {n['no child']}" for n in calls))]


def _gates(at, count):
    said, took, seen = [collections.Counter() for _ in range(count)], [[] for _ in range(count)], set()
    here = common.work() / "ci"
    for path in (*here.glob("*.json"), *here.glob("*/result.json")):
        try:
            one = common.read(path)
            if one and one.get("verdict") and (one["sha"], one["at"]) not in seen and (day := at(one["at"] * 1000)) is not None:
                seen.add((one["sha"], one["at"]))
                said[day][one["verdict"]] += 1
                took[day] += [one["seconds"] / 60] if one.get("seconds") else []
        except records.UNREADABLE:
            continue  # another file of the gate, or half a one
    return [("gate runs", *(sum(c.values()) for c in said)), ("they said", *(_top(c, lambda k, v: f"{k} {v}", 4) for c in said)),
            ("minutes of a run, middle", *(f"{statistics.median(x):.0f}" if x else "-" for x in took))]


def _reviews(edges, at, count):
    some = [[] for _ in range(count)]
    for r in reviews.reviews(edges[0]):
        if (day := at(r["at"])) is not None:
            some[day].append(r)
    said = [[r for r in day if r["yes"] is not None] for day in some]
    tags = [collections.Counter(tag for r in day for weight, tag in r["tags"] if weight in reviews.SEVERE) for day in some]
    return [("reviews", *(len(day) for day in some)), ("ask for changes", *(_part(sum(not r["yes"] for r in day), len(day)) for day in said)),
            ("causes of what must change", *(_top(c, lambda k, v: f"{k} {v}") for c in tags))]
