"""What the sessions cost, per role, in at most 15 lines.

    python3 -I -X utf8 tools/work/cost.py [--since 3d] [--role <role>] [--top 20] [--db <path>]

A head line with the window, then one line per role with a session in it, the most cached read first: sessions, the
median steps per session, the cached read per session (median, max), the role's cached read per step, the median
cache write and output per session, the role's list $. Then the `helper` lines: per role whose sessions called it,
the sessions that called, the calls that ran (a child session of agent `helper`) and those refused (the part's
`state.status` is `error`), with the first refusal's words. `--role`: one line per session of that role, the most
cached read first, at most `--top`. Reads the opencode database read-only through `role_data` (this project's sessions,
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
CALLS = ("subagent", "task")  # the spawn tool's names


def chunks(ids):
    ids = list(ids)
    for i in range(0, len(ids), CHUNK):
        part = ids[i:i + CHUNK]
        yield part, ",".join("?" * len(part))


def steps_of(db, ids):
    """Assistant messages per session: one is one step."""
    out = dict.fromkeys(ids, 0)
    for part, qs in chunks(ids):
        for sid, n in db.execute(f"select session_id, count(*) from session_message where type = 'assistant'"
                                 f" and session_id in ({qs}) group by session_id", part):
            out[sid] = n
    return out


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


def role_line(role, rows, width):
    med = lambda key: statistics.median(r[key] for r in rows)  # noqa: E731
    return (f"{role:<{width}}  {len(rows)} sessions  steps {med('steps'):.0f}  read {m(med('read'))} med "
            f"{m(max(r['read'] for r in rows))} max  {per_step(rows)}  write {m(med('write'))} out {m(med('out'))}  "
            f"${sum(r['usd'] for r in rows):.2f}")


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
            f"helper {r['ran']} ran {r['refused']} refused")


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
    out = [f"{head}: {len(rows)} sessions, ${sum(r['usd'] for r in rows):.2f} at list prices"]
    out += [role_line(k, by_role[k], width) for k in shown] + helpers
    return out + ([f"+{len(cut)} roles more: {', '.join(cut)}"] if cut else [])


def main(argv, now=None):
    opts = {"--db": None, "--since": "3d", "--role": None, "--top": "20"}
    it = iter(argv)
    for a in it:
        if a not in opts:
            raise SystemExit(__doc__)
        opts[a] = next(it, None)
    days = re.fullmatch(r"(\d+)d", opts["--since"] or "")
    if not days or not (opts["--top"] or "").isdigit():
        raise SystemExit("cost: --since wants days, like 3d; --top a number")
    now = now or time.time()
    since = int((now - int(days.group(1)) * 86400) * 1000)
    with contextlib.closing(role_data.connect(opts["--db"])) as db:  # left open, it keeps Windows from deleting the file
        found = role_data.sessions(db, since)
        ids = list(found)
        steps, helper = steps_of(db, ids), helper_of(db, ids)
    if not found:
        print(f"no sessions since {day(since)}")
        return 0
    rows = [{"role": s["role"], "title": s["title"], "created": s["created"], "steps": steps[sid], "read": s["tok"][3],
             "write": s["tok"][4], "out": s["tok"][1] + s["tok"][2], "usd": s["usd"], **helper[sid]} for sid, s in found.items()]
    head = f"since {day(since)} ({days.group(1)}d) to {day(now * 1000)}"
    print("\n".join(report(rows, head, opts["--role"], int(opts["--top"]))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
