"""What the sessions cost, per role, in at most 15 lines.

    python3 -I -X utf8 tools/work/cost.py [--since 3d] [--role <role>] [--session <id> [--tree]] [--top 20]
        [--verify] [--db <path>]

Every number is the window's: steps, tokens and $ come from the requests created after `--since`
(`role_data.window_spend`), so a session born before it counts only its part. A request is an assistant message (a
step) or a compaction (its tokens and $, no step; `N compactions` in the head line). A head line with the window, all
$ and its split, then one line per role with a session in it, the most cached read first: sessions, the median steps
per session, the cached read per session (median, max), the role's cached read per step, the median cache write and
output per session, the role's $ split into cached read, cache write (with the uncached input) and output, and $ per
step (all $, compactions too, over the steps). A request no price covers counts as `N unpriced` in the head line.
Then the `helper` lines: per role whose sessions called it, the sessions that called, the calls that ran (a child
session of agent `helper`) and those refused (the part's `state.status` is `error`), with the first refusal's words.
`--role`: one line per session of that role, the most cached read first, at most `--top`. `--session`: one line per
job (a user message and the requests after it) in the window, the dearest first, at most `--top`; its own requests
only, unless `--tree` adds the window $ of the sessions it spawned (lanes, reviewers, helpers, theirs) to the job
open at each one's birth. `--verify`: one line, two checks that share no code with `window_spend`, exit 1 when
either gap is over its `LIMITS` (`verify`). Reads the opencode database read-only through `role_data` (this project's sessions,
each role by `role_of`, $ by `price_session`); writes nothing.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import contextlib
import json
import pathlib
import re
import statistics
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import role_data  # noqa: E402

MAX_LINES = 15
CHUNK = 500  # ids per `in (...)`: under SQLite's variable limit
ERROR_CHARS = 80
JOB_CHARS = 60  # a `--session` job's text: its user message's start
CALLS = ("subagent", "task")  # the spawn tool's names (`reads.py` TOOLS)
FLAGS = ("--tree", "--verify")  # options with no value
LIMITS = (0.1, 2.0)  # %: `--verify`'s recount, born-inside gaps (the 2nd: requests only `session_v2` holds)


def chunks(ids):
    ids = list(ids)
    for i in range(0, len(ids), CHUNK):
        part = ids[i:i + CHUNK]
        yield part, ",".join("?" * len(part))


def error_words(raw):
    try:
        err = json.loads(raw)
    except (TypeError, ValueError):
        return str(raw or "")
    return str(err.get("message") or err) if isinstance(err, dict) else str(err)


def helper_of(db, ids):
    """Per session: `helper` calls ran (its children of agent `helper`), refused, and the first refusal's
    (time, words). A spawn of another agent (the coordinator's lanes) is no `helper` call."""
    out = {sid: {"calls": 0, "ran": 0, "refused": 0, "first": None} for sid in ids}
    names = ",".join(f"'{n}'" for n in CALLS)
    for part, qs in chunks(ids):
        for sid, n in db.execute(f"select parent_id, count(*) from session_v2 where agent = 'helper'"
                                 f" and parent_id in ({qs}) group by parent_id", part):
            out[sid]["ran"] = n
        for sid, status, err, at in db.execute(
                f"select session_id, json_extract(data, '$.state.status'), json_extract(data, '$.state.error'),"
                f" time_created from session_part where type = 'tool' and session_id in ({qs})"
                f" and json_extract(data, '$.name') in ({names}) and coalesce(json_extract(data, '$.state.input.agent'),"
                f" json_extract(data, '$.state.input.subagent_type')) = 'helper' order by time_created", part):
            h = out[sid]
            h["calls"] += 1
            if status == "error":
                h["refused"] += 1
                h["first"] = h["first"] or (at or 0, error_words(err))
    return out


def day(ms):
    return time.strftime("%Y-%m-%d", time.localtime(ms / 1000))


def m(tokens):
    return f"{tokens / 1e6:.2f}M"


def per_step(rows):
    """The cached read over the steps; a session with 0 steps stays out."""
    steps = sum(r["steps"] for r in rows)
    return f"{sum(r['read'] for r in rows if r['steps']) / steps / 1000:.0f}k/step" if steps else "-k/step"


def split(rows):
    """The rows' $, its cached read, cache write (with the uncached input) and output parts, and $ per step."""
    usd, steps = sum(r["usd"] for r in rows), sum(r["steps"] for r in rows)
    part = lambda *keys: sum(r[f"{k}_usd"] for r in rows for k in keys)  # noqa: E731
    return (f"${usd:.2f}  read ${part('read'):.2f} write ${part('write', 'in'):.2f} out ${part('out'):.2f}  "
            f"${usd / steps if steps else 0:.3f}/step")


def role_line(role, rows, width):
    med = lambda key: statistics.median(r[key] for r in rows)  # noqa: E731
    return (f"{role:<{width}}  {len(rows)} sessions  steps {med('steps'):.0f}  read {m(med('read'))} med "
            f"{m(max(r['read'] for r in rows))} max  {per_step(rows)}  write {m(med('write'))} out {m(med('out'))}  "
            f"{split(rows)}")


def helper_lines(by_role, order):
    out, silent = [], []
    for role in order:
        rows = by_role[role]
        called = [r for r in rows if r["calls"] or r["ran"]]
        if not called:
            silent.append(role)
            continue
        firsts = sorted(r["first"] for r in rows if r["first"])
        words = f': "{firsts[0][1][:ERROR_CHARS]}"' if firsts else ""
        out.append(f"helper {role}: {len(called)} of {len(rows)} sessions called, {sum(r['ran'] for r in rows)} ran, "
                   f"{sum(r['refused'] for r in rows)} refused{words}")
    return out + ([f"no helper call: {', '.join(silent)}"] if silent else [])


def session_line(r):
    return (f"{day(r['created'])}  {r['title'][:40]:<40}  steps {r['steps']}  read {m(r['read'])}  {per_step([r])}  "
            f"helper {r['ran']} ran {r['refused']} refused  {split([r])}")


def jobs_of(db, sid, since, prices):
    """`sid`'s jobs: one per user message in `seq` order; each request after `since` adds its $ and output tokens to
    the open job, an assistant message a step too (a compaction none)."""
    jobs, job = [], None
    for kind, at, data in db.execute("select type, time_created, data from session_message where session_id = ?"
                                     " order by seq", (sid,)):
        if kind == "user":
            try:
                text = json.loads(data).get("text") or ""
            except (TypeError, ValueError, AttributeError):
                text = ""
            job = {"at": at or 0, "text": " ".join(str(text).split()), "steps": 0, "reqs": 0, "usd": 0.0, "out": 0,
                   "kids": 0, "kids_usd": 0.0}
            jobs.append(job)
        elif kind in ("assistant", "compaction") and job and (at or 0) >= since:
            req = role_data.request_of(data, prices)
            job["steps"] += kind == "assistant"
            job["reqs"] += 1
            job["out"] += req[0][1] + req[0][2] if req else 0
            job["usd"] += req[1] if req and req[2] != "unknown" else 0.0
    return jobs


def add_children(db, jobs, sid, since, prices):
    """`--tree`: each session `sid` spawned, and theirs, adds its window $ to the job open at the child's birth."""
    kids, todo = {}, [sid]
    while todo:
        top = todo.pop()
        for kid, born in db.execute("select id, time_created from session_v2 where parent_id = ?", (top,)):
            kids[kid] = kids.get(top, born or 0)  # a grandchild goes to the job its top child went to
            todo.append(kid)
    spent = role_data.window_spend(db, since, set(kids), prices)
    for kid, born in kids.items():
        job = next((j for j in reversed(jobs) if j["at"] <= born), None)
        if job and spent[kid]["steps"] + spent[kid]["compactions"]:
            job["kids"] += 1
            job["kids_usd"] += spent[kid]["usd"]


def job_lines(db, sid, since, head, top, tree=False):
    prices = role_data.load_prices()
    jobs = jobs_of(db, sid, since, prices)
    if tree:
        add_children(db, jobs, sid, since, prices)
    jobs = sorted((j for j in jobs if j["reqs"] or j["kids"]), key=lambda j: -j["usd"] - j["kids_usd"])
    if not jobs:
        return [f"no jobs of {sid} {head.split(' (')[0]}"]
    title = (db.execute("select title from session_v2 where id = ?", (sid,)).fetchone() or [""])[0] or ""
    more = [f"+{len(jobs) - top} jobs more (--top)"] if len(jobs) > top else []
    scope = f"with {sum(j['kids'] for j in jobs)} child sessions" if tree else "own requests; children apart (--tree)"
    kids = lambda j: f"children {j['kids']} ${j['kids_usd']:.2f}  " if tree else ""  # noqa: E731
    return ([f"{head}: session {sid} {title[:40]}, {len(jobs)} jobs, "
             f"${sum(j['usd'] + j['kids_usd'] for j in jobs):.2f}, {scope}"]
            + [f"{time.strftime('%m-%d %H:%M', time.localtime(j['at'] / 1000))}  steps {j['steps']}  "
               f"${j['usd'] + j['kids_usd']:.2f}  out {j['out'] / 1000:.0f}k  {kids(j)}{j['text'][:JOB_CHARS]}"
               for j in jobs[:top]] + more)


def recount(db, since, ids, prices):
    """($, requests) of every message of `ids` holding tokens after `since` (ms), apart from `role_data`'s readers:
    raw rows of any type, its own JSON read, the database's `cost`, else `model-prices.json`'s list rates."""
    usd, n = 0.0, 0
    for part, qs in chunks(ids):
        for (data,) in db.execute(f"select data from session_message where time_created >= ? and session_id in ({qs})"
                                  " and json_extract(data, '$.tokens') is not null", [since, *part]):
            d = json.loads(data)
            t, mdl = d["tokens"], d.get("model") or {}
            c, prov, mid = t.get("cache") or {}, mdl.get("providerID"), mdl.get("id")
            n += 1
            if d.get("cost"):
                usd += d["cost"]
            elif prov not in prices["local"]:
                rate = (prices["models"].get(mid if prov == "anthropic" else prices["aliases"].get(mid, mid)) or [{}])[0]
                got = {"input": t.get("input"), "output": (t.get("output") or 0) + (t.get("reasoning") or 0),
                       "read": c.get("read"), "write": c.get("write")}
                usd += sum((rate.get(k) or 0) * (v or 0) for k, v in got.items()) / 1e6
    return usd, n


def gap(a, b):
    return abs(a - b) / b * 100 if b else 100.0 * bool(a)


def verify(db, since, found, spent, prices, head):
    """The meter's quality metric, two checks: (a) `recount` against `window_spend`'s $; (b) the sessions born inside
    the window: window $ against lifetime $ (`session_v2`'s columns, priced by `role_data.sessions`), each session's
    difference summed unsigned, so one over cannot hide one under. 1 when a gap is over its `LIMITS`."""
    mine, n = recount(db, since, list(found), prices)
    meter = sum(w["usd"] for w in spent.values())
    born = [sid for sid, s in found.items() if (s["created"] or 0) >= since]
    life, win = sum(found[x]["usd"] for x in born), sum(spent[x]["usd"] for x in born)
    off = [abs(found[x]["usd"] - spent[x]["usd"]) for x in born]
    born_gap = gap(life + sum(off), life)
    print(f"verify {head}: {len(found)} sessions; recount ${mine:.2f} of {n} requests against the meter's ${meter:.2f},"
          f" gap {gap(mine, meter):.2f} %; born inside: {len(born)} sessions, lifetime ${life:.2f} against window "
          f"${win:.2f}, gap {born_gap:.2f} %, {sum(o > 0.01 for o in off)} differ by over $0.01")
    return int(gap(mine, meter) > LIMITS[0] or born_gap > LIMITS[1])


def report(rows, head, role=None, top=20):
    if role:
        rows = sorted((r for r in rows if r["role"] == role), key=lambda r: -r["read"])
        if not rows:
            return [f"no {role} sessions {head.split(' (')[0]}"]
        more = [f"+{len(rows) - top} sessions more (--top)"] if len(rows) > top else []
        return [f"{head}: {len(rows)} {role} sessions"] + [session_line(r) for r in rows[:top]] + more
    by_role = {}
    for r in rows:
        by_role.setdefault(r["role"], []).append(r)
    order = sorted(by_role, key=lambda k: -sum(r["read"] for r in by_role[k]))
    helpers = helper_lines(by_role, order)
    room = MAX_LINES - 1 - len(helpers)
    shown, cut = (order, []) if len(order) <= room else (order[:max(room - 1, 0)], order[max(room - 1, 0):])
    width = max(len(k) for k in order)
    unpriced, compactions = sum(r["unpriced"] for r in rows), sum(r["compactions"] for r in rows)
    out = [f"{head}: {len(rows)} sessions, {split(rows)}" + (f", {compactions} compactions" if compactions else "")
           + (f", {unpriced} unpriced" if unpriced else "")]
    out += [role_line(k, by_role[k], width) for k in shown] + helpers
    return out + ([f"+{len(cut)} roles more: {', '.join(cut)}"] if cut else [])


def main(argv, now=None):
    opts = {"--db": None, "--since": "3d", "--role": None, "--top": "20", "--session": None, "--tree": False,
            "--verify": False}
    it = iter(argv)
    for a in it:
        if a not in opts:
            raise SystemExit(__doc__)
        opts[a] = True if a in FLAGS else next(it, None)
    days = re.fullmatch(r"(\d+)d", opts["--since"] or "")
    if not days or not (opts["--top"] or "").isdigit():
        raise SystemExit("cost: --since wants days, like 3d; --top a number")
    now = now or time.time()
    since = int((now - int(days.group(1)) * 86400) * 1000)
    head = f"since {day(since)} ({days.group(1)}d) to {day(now * 1000)}"
    with contextlib.closing(role_data.connect(opts["--db"])) as db:  # left open, it locks the file on some systems
        return run(db, opts, since, head)


def run(db, opts, since, head):
    if opts["--session"]:
        print("\n".join(job_lines(db, opts["--session"], since, head, int(opts["--top"]), opts["--tree"])))
        return 0
    prices = role_data.load_prices()
    found = role_data.sessions(db, since, prices=prices)
    if not found:
        print(f"no sessions since {day(since)}")
        return 0
    spent = role_data.window_spend(db, since, set(found), prices)
    if opts["--verify"]:
        return verify(db, since, found, spent, prices, head)
    helper = helper_of(db, list(found))
    rows = [{"role": s["role"], "title": s["title"], "created": s["created"], "read": spent[sid]["tok"][3],
             "write": spent[sid]["tok"][4], "out": spent[sid]["tok"][1] + spent[sid]["tok"][2], **spent[sid],
             **helper[sid]} for sid, s in found.items()]
    print("\n".join(report(rows, head, opts["--role"], int(opts["--top"]))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
