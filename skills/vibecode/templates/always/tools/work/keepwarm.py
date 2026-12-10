"""Keep-warm, decided: for each session `ping` (warm, has work coming, and its pings until the resume cost less than
one cold resume), `cold` (the cache is gone; a ping now only adds its own cost) or `don't ping` (with the reason); then
the whole set of keep-warm automations to create at once. The coordinator deletes and creates them with OpenCode's
`automation` tool (`docs/workflow/coordinator-more.md`, keep-alive); this script only decides. Read-only, stdlib
only; it reads `session_v2` and of `session_message` a turn's times, tokens and provider, never its text (`--role`
reads a session's first message to tell its role, `role_data.role_of`, and prints none of it).

`python3 -I -X utf8 tools/work/keepwarm.py [<id>...] [--children <id>] [--need <id>=<hours>|unknown[@<p>]]...
[--why <id>=<queue item or running work>]... [--provider <id>] [--now <ms>] [--db <path>]`
`python3 -I -X utf8 tools/work/keepwarm.py --role <role>`: before a product lead's or an architect's spawn, this
project's live sessions of that role (id, agent, title, minutes idle, context), newest first, or `none`.

- `--need`: the session's predicted resume, in hours from now, and `p`, the chance it is resumed at all (default 1).
- `--why`: what will bring it work (its queue, a gate it waits on, a merge it is stacked on); none: `don't ping`.
- `--provider`: the provider whose cache the times below hold for (default `anthropic`); another one's session is
  `don't ping`. Measure yours with `tools/work/cache-ttl.py` before trusting the times.
- Break-even: a ping is a cache read of the context, a cold resume a 1-hour cache write
  instead of a read; so one expected resume is worth at most `19 * p` pings. Counted from now: pings already sent are
  sunk. Pings needed: one at once when the set's first fire lands past `ping by` (the last turn plus 55 min), and every
  fire of the set up to the resume plus one interval (the automation's `expires`).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import json
import pathlib
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import role_data  # noqa: E402

PING_BY_MIN = 55      # measured (cache-ttl.py, one subscription): 30 to 55 min idle gave 92 to 99 % cache hits
CACHE_TTL_MIN = 60    # same measurement: 60 to 70 min idle, 0 of 30 turns hit the cache
EVERY_MIN = 45        # every 45 min, the whole set created at once (one phase, one wake-up)
READ_X = 0.1          # a cache read, x the input price (Anthropic API, from memory; the subscription's count UNVERIFIED)
WRITE_1H_X = 2.0      # a 1-hour cache write, x the input price (same source, same caveat)
BREAK_EVEN = round((WRITE_1H_X - READ_X) / READ_X, 6)  # 19 pings per expected resume
WARM_PROVIDER = "anthropic"  # the provider those times were measured on; `--provider` for another
NAME = "keep-warm"     # each automation's name starts with it, so the coordinator finds the set to delete
PROMPT = "Keep-warm ping ({why}): no action, no tool calls; reply ok only. Mid-task: ignore this and carry on."
TURNS = 20            # newest `assistant` rows read per session, to find the newest one with `tokens`
ORDER = ("ping", "cold", "don't ping")
MIN_MS = 60_000


def sessions(db, ids, children):
    """(id, agent, title) for the ids, then the non-archived children of `children`, each once, in that order."""
    rows = {r[0]: r for r in db.execute(
        f"select id, agent, title from session_v2 where id in ({','.join('?' * len(ids))})", ids)} if ids else {}
    out = [rows.get(i, (i, "-", "")) for i in ids]
    if children:  # an older database has no `time_archived`: every child counts as live (as `by_role`)
        live = " and coalesce(time_archived, 0) = 0" if "time_archived" in {
            r[1] for r in db.execute("pragma table_info(session_v2)")} else ""
        out += db.execute(f"select id, agent, title from session_v2 where parent_id = ?{live} order by id",
                          (children,)).fetchall()
    seen = set()
    return [r for r in out if not (r[0] in seen or seen.add(r[0]))]


def last_turns(db, sid):
    """The session's newest `assistant` turns, newest first: one lookup on `session_message_session_type_seq_idx`."""
    rows = db.execute("select data from session_message where session_id = ? and type = 'assistant'"
                      " order by seq desc limit ?", (sid, TURNS)).fetchall()
    return [json.loads(r[0]) for r in rows]


def context_k(turns):
    tok = next((t["tokens"] for t in turns if t.get("tokens")), None)
    if tok is None:
        return None
    cache = tok.get("cache") or {}
    return round((tok.get("input", 0) + cache.get("read", 0) + cache.get("write", 0)) / 1000)


def hhmm(ms):
    return time.strftime("%H:%M", time.localtime(ms / 1000))


def decide(turns, need, why, now, warm=WARM_PROVIDER):
    """(verdict, idle ms or None, tail, the ping's plan or None): the first rule that matches."""
    last = turns[0] if turns else {}
    when = (last.get("time") or {}).get("completed") or (last.get("time") or {}).get("created")
    if not when:
        return "don't ping", None, "no turn", None
    idle, provider = now - when, (last.get("model") or {}).get("providerID") or "-"
    if provider != warm:
        return "don't ping", idle, f"provider {provider}", None
    if idle >= CACHE_TTL_MIN * MIN_MS:
        return "cold", idle, "never ping", None
    if not why:
        return "don't ping", idle, "nothing queued", None
    hours, p = need or (None, 1.0)
    if hours is None:
        return "don't ping", idle, "resume time unknown", None
    by, first, resume = when + PING_BY_MIN * MIN_MS, now + EVERY_MIN * MIN_MS, now + round(hours * 60 * MIN_MS)
    if resume <= by:
        return "don't ping", idle, "warm at the resume", None
    now_ping = by < first
    pings = int(hours * 60 // EVERY_MIN) + 1 + now_ping
    limit = round(BREAK_EVEN * p, 2)
    if pings > limit:
        return "don't ping", idle, f"{pings} pings > {limit:g}", None
    plan = {"now": now_ping, "expires": resume + EVERY_MIN * MIN_MS, "why": why}
    tail = f"{pings} pings <= {limit:g}, " + ("ping now" if now_ping else f"ping by {hhmm(by)}")
    return "ping", idle, f"{tail}, expires {hhmm(plan['expires'])}", plan


def keyed(values, flag):
    out = {}
    for v in values:
        sid, eq, rest = v.partition("=")
        if not eq or not sid:
            raise SystemExit(f"{flag} {v}: expected <id>=<value>")
        out[sid] = rest
    return out


def parse_need(values):
    """{id: (hours or None for unknown, p)} from `<id>=<hours>|unknown[@<p>]`."""
    need = {}
    for sid, v in keyed(values, "--need").items():
        hours, _, p = v.partition("@")
        try:
            need[sid] = (None if hours in ("", "unknown") else float(hours), float(p) if p else 1.0)
        except ValueError:
            raise SystemExit(f"--need {sid}={v}: hours and p must be numbers")
    return need


def the_set(rows, now):
    """The lines to delete every keep-warm automation and create the set at once, and the pings to send now."""
    pings = [(sid, plan) for verdict, _, sid, *_, plan in rows if plan]
    if not pings:
        return [f"set: none; delete every automation named {NAME} *"]
    first = now + EVERY_MIN * MIN_MS
    out = [f"set: delete every automation named {NAME} *, then create these {len(pings)} at once"
           f" (first fire {hhmm(first)}):"]
    for sid, plan in pings:
        exp = time.strftime("%Y-%m-%dT%H:%M", time.localtime(plan["expires"] / 1000))
        prompt = json.dumps(PROMPT.format(why=plan["why"]), ensure_ascii=False)
        out.append(f'  automation name "{NAME} {sid}" to {sid} every {EVERY_MIN} minutes expires {exp}'
                   f" prompt {prompt}")
    now_ids = [sid for sid, plan in pings if plan["now"]]
    if now_ids:
        out.append("send now: " + ", ".join(now_ids))
    return out


def report(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--children", help="a parent session: its children that are not archived")
    ap.add_argument("--need", action="append", default=[], help="<id>=<hours>|unknown[@<p>]: the predicted resume")
    ap.add_argument("--why", action="append", default=[], help="<id>=<text>: the queue item or running work")
    ap.add_argument("--provider", default=WARM_PROVIDER, help="the provider the cache times hold for")
    ap.add_argument("--role", help="list every session of this project and role that is not archived, newest first, "
                    "and decide nothing (the spawn check of a product lead or an architect)")
    ap.add_argument("--now", type=int, help="the clock in ms (tests)")
    ap.add_argument("--db", help="the opencode database (default: the user's)")
    a = ap.parse_args(argv)
    need, why = parse_need(a.need), keyed(a.why, "--why")
    now = a.now if a.now is not None else int(time.time() * 1000)
    if a.role is not None:
        role = role_data.ALIASES.get(a.role.lower(), a.role.lower())
        if role not in role_data.ROLES:
            ap.error(f"--role {a.role}: one of {', '.join(sorted(role_data.ROLES))}")
        if a.ids or a.children or a.need or a.why:
            ap.error("--role lists alone: no ids, --children, --need or --why beside it")
        return by_role(a.db, role, now)
    db = role_data.connect(a.db)
    try:
        rows = []
        for sid, agent, title in sessions(db, a.ids, a.children):
            turns = last_turns(db, sid)
            verdict, idle, tail, plan = decide(turns, need.get(sid), why.get(sid, "").strip(), now, a.provider)
            rows.append((verdict, idle, sid, agent or "-", (title or "")[:40], context_k(turns), tail, plan))
    finally:
        db.close()
    rows.sort(key=lambda r: (ORDER.index(r[0]), r[1] is None, r[1] or 0, r[2]))
    out = [f"{v:<10}  {sid}  {agent}  {title}  idle {dash(idle, MIN_MS)}  ctx {dash(ctx)}  {tail}"
           for v, idle, sid, agent, title, ctx, tail, _ in rows]
    out += the_set(rows, now)
    out.append(", ".join(f"{v} {sum(r[0] == v for r in rows)}" for v in ORDER))
    return "\n".join(out) + "\n"


def by_role(path, role, now):
    """Each session of this project and `role` (`role_data.sessions`, its role by `role_of`) not archived: id, agent,
    title, minutes idle, context; the newest turn first, a session with no turn last; `none` when there is none."""
    db = role_data.connect(path)
    try:
        have = {r[1] for r in db.execute("pragma table_info(session_v2)")}
        gone = {r[0] for r in db.execute("select id from session_v2 where coalesce(time_archived, 0) != 0")} \
            if "time_archived" in have else set()
        rows = []
        for sid, s in role_data.sessions(db, 0).items():
            if s["role"] == role and sid not in gone:
                turns = last_turns(db, sid)
                when = (turns[0].get("time") or {}) if turns else {}
                when = when.get("completed") or when.get("created")
                rows.append((now - when if when else None, sid, s["agent"] or "-", s["title"][:40], context_k(turns)))
    finally:
        db.close()
    rows.sort(key=lambda r: (r[0] is None, r[0] or 0, r[1]))
    return "".join(f"{sid}  {agent}  {title}  idle {dash(idle, MIN_MS)}  ctx {dash(ctx)}{'' if ctx is None else 'k'}\n"
                   for idle, sid, agent, title, ctx in rows) or "none\n"


def dash(v, unit=1):
    return "-" if v is None else v // unit


if __name__ == "__main__":
    sys.stdout.write(report())
