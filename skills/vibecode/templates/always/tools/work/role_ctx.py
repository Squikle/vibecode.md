"""A session's context against its role's ceiling (docs/workflow/coordinator.md, "Sessions and context"). The context
is its newest request's input + cache read + cache write, from `session_message` in OpenCode's database; the ceiling
is the role's `budget.ctx` in `tools/work/roles.json`. The spawn gate's ctx-cap rule (`r_ctx_cap`, in `role_gate.RULES`)
and the heartbeat's child rows (`coord-beat.py`) read it."""
import json
import re
import sqlite3

import role_data

NEEDS = re.compile(r'(?m)^[ \t]*(Needs its context:[ \t]*"(?![ \t]*<[^"\r\n]*>[ \t]*")'
                   r'[^"\r\n]*\S[^"\r\n]*")[ \t]*\r?$')
# the job's reason to keep a session over its ceiling, quoted in the prompt; the bare `<why>` placeholder is none
LOOK_BACK = 5  # the newest assistant messages read for one with tokens (a running turn has none yet)
RESUME_DAYS = 7  # resume-cap and model-tier count a resumed session's spend over these days
DOC = 'docs/workflow/coordinator.md, "Sessions and context"'


def last_context(db, sid):
    """Tokens of `sid`'s newest assistant request that has any, None when it has none or a compaction came after it
    (the turns before a compaction are no longer sent; its size after is not recorded)."""
    rows = db.execute("select type, data from session_message where session_id = ? and type in ('assistant', "
                      "'compaction') order by seq desc limit ?", (sid, LOOK_BACK)).fetchall()
    for kind, data in rows:
        if kind == "compaction":
            return None
        try:
            t = json.loads(data).get("tokens") or {}
            c = t.get("cache") or {}
            n = (t.get("input") or 0) + (c.get("read") or 0) + (c.get("write") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
        if n:
            return n
    return None


def ceiling(reg, role):
    """The role's `budget.ctx`, None for a role the registry lacks or one with none set."""
    return ((reg.get("roles") or {}).get(role or "") or {}).get("budget", {}).get("ctx")


def needs_line(prompt):
    m = NEEDS.search(prompt or "")
    return m.group(1) if m else None


def k(tokens):
    return f"{round(tokens / 1000)}k"


def r_resume_cap(reg, c, facts, seen):
    """A resume of a role with `budget.cap_resume` whose session spent more than the role's `budget.run` in
    RESUME_DAYS days: the context it re-sends costs more than a fresh start."""
    if not c["session"]:
        return None
    role = facts.role(c["session"])
    r = reg["roles"].get(role or "")
    if not r or not r["budget"].get("cap_resume"):
        return None
    usd, cap = facts.spent(c["session"], RESUME_DAYS), r["budget"]["run"]
    seen.update(session=c["session"], role=role, spent=[round(usd, 4), cap])
    if usd <= cap:
        return None
    return (f"{role} session {c['session']} spent ${usd:.1f} in {RESUME_DAYS} days, over its ${cap:g} a run",
            f"start a fresh {role} session with a pointer brief ({DOC})")


def r_ctx_cap(reg, c, facts, seen):
    """A follow-up by `sessionID` to a session whose last turn's context is over its role's `budget.ctx`: the job
    rides on a context past the size its role works well in. A line `Needs its context: "<why>"` passes it."""
    if not c["session"]:
        return None
    role = facts.role(c["session"])
    cap = ceiling(reg, role)
    ctx = facts.context(c["session"]) if cap else None
    if not ctx:
        return None
    seen.update(session=c["session"], role=role, ctx=[ctx, cap], needs=needs_line(c["prompt"]))
    if ctx <= cap or seen["needs"]:
        return None
    return (f"{role} session {c['session']} is at {k(ctx)} context, over its {k(cap)} ceiling",
            f"a fresh session with a pointer brief; a job that needs this context: a line "
            f'`Needs its context: "<why>"` (docs/workflow/coordinator.md)')


def contexts(db_path, ids, reg_path):
    """{id: (tokens or None, ceiling or None)} of each session in `ids`, its role by `role_data.role_of`; {} when the
    database (opened read-only) or the registry can't say."""
    try:
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        con = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True, timeout=2)
        try:
            rows = con.execute(f"select id, agent, title, parent_id from session_v2 where id in "
                               f"({','.join('?' * len(ids))})", ids).fetchall()
            return {i: (last_context(con, i), ceiling(reg, role_data.role_of(a, role_data.first_user(con, i), t, p)))
                    for i, a, t, p in rows}
        finally:
            con.close()
    except (OSError, ValueError, sqlite3.Error):
        return {}


def cell(ctx):
    """`156k HEAVY` over the ceiling, ` 90k` under it, blank with no context."""
    tok, cap = ctx
    return f"{k(tok):>4}{' HEAVY' if cap and tok > cap else ''}" if tok else ""
