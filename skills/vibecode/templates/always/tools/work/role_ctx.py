"""A session's context against its role's ceiling and retire (docs/workflow/coordinator.md, "Sessions and context").
The context is its newest request's input + cache read + cache write, from `session_message` in OpenCode's database;
the ceiling is the role's `budget.ctx` in `tools/work/roles.json`, the retire its `budget.retire` (else RETIRE_X times
the ceiling). A role still on the kit's own pair of numbers (KIT_PAIRS) takes those of its model instead (SIZES). The spawn gate's ctx-cap rule (`r_ctx_cap`, in `role_gate.RULES`), the heartbeat's child rows
(`coord-beat.py`), `roles.py ctx` (a session's own check, which `.opencode/plugins/ctx-guard.js` runs) and the
watchdog's `retire-` and `compaction-off` lines (`watch`) read it."""
import json
import os
import re
import sqlite3
import subprocess
import sys

import role_data

NEEDS = re.compile(r'(?m)^[ \t]*(Needs its context:[ \t]*"(?![ \t]*<[^"\r\n]*>[ \t]*")'
                   r'[^"\r\n]*\S[^"\r\n]*")[ \t]*\r?$')
# the job's reason to keep a session over its ceiling, quoted in the prompt; the bare `<why>` placeholder is none
YES = re.compile(r'(?m)^[ \t]*(Owner yes:[ \t]*"[^"\r\n]*\S[^"\r\n]*")[ \t]*\r?$')  # the owner's quoted yes to a spawn
LOOK_BACK = 5  # the newest assistant messages read for one with tokens (a running turn has none yet)
RESUME_DAYS = 7  # resume-cap and model-tier count a resumed session's spend over these days
DOC = 'docs/workflow/coordinator.md, "Sessions and context"'
RETIRE_X = 1.4  # a role with no `budget.retire` retires at this many times its `budget.ctx` (100k: 140k)
COMPACT_OFF = 250000  # an uncompacted context past this is a sign of no compaction, but where SIZES says more
# The one place of each model's size: (its id, where it compacts, its `budget.ctx`, its `budget.retire`). Chosen by cost
# against how often a chat is shortened, replayed over a week of real chats; GPT-6, Gemini 3 and Grok
# stay 10% under the size at which the whole request costs double, Haiku under its price step at 100k; Gemini 4 has none. Haiku's retire is past its size: a helper
# in the middle of a large read is shortened and goes on, not stopped.
# No row (an older or a local model): the numbers in roles.json hold.
SIZES = ((r"(opus|sonnet|fable)(?!-?4)", 350000, 250000, 340000), (r"haiku", 95000, 95000, 175000),
         (r"gpt-6", 245000, 175000, 235000), (r"gemini-4", 250000, 175000, 240000),
         (r"gemini-3", 190000, 135000, 180000), (r"grok-4", 170000, 120000, 160000))
# What the kit shipped as `budget.ctx` and `budget.retire`: nobody chose these for a project. Any other number is its own.
KIT_PAIRS = ((100000, None), (125000, None), (100000, 140000), (125000, 175000))
COMPACT_CALL = "opencode api post /api/session/{sid}/compact --data '{{}}'"  # compacts a session from the shell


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


def size_of(model):
    """The SIZES row of a `provider/model`, None with none."""
    name = (model or "").split("#")[0].rpartition("/")[2].lower()
    return next((row for row in SIZES if re.search(row[0], name)), None)


def on_kit_pair(r):
    b = (r or {}).get("budget") or {}
    return (b.get("ctx"), b.get("retire")) in KIT_PAIRS


def ceiling(reg, role):
    """The role's `budget.ctx`, or its model's (SIZES) on a KIT_PAIRS one; None for a role the registry lacks or one
    with none set."""
    r = (reg.get("roles") or {}).get(role or "") or {}
    row = size_of(r.get("model")) if on_kit_pair(r) else None
    return row[2] if row else (r.get("budget") or {}).get("ctx")


def compact_off(cap):
    """The context past which a session ran uncompacted: COMPACT_OFF, a tenth past where SIZES compacts a model with
    this ceiling, or the ceiling `cap` when a project set it higher (its config compacts there: no sign)."""
    return max([COMPACT_OFF, cap or 0] + [round(row[1] * 1.1) for row in SIZES if row[2] == cap])


def retire_of(reg, role):
    """The role's `budget.retire`, or its model's (SIZES) on a KIT_PAIRS one, else RETIRE_X times its `budget.ctx` (a
    registry from before the key); None with neither."""
    r = (reg.get("roles") or {}).get(role or "") or {}
    row, b = size_of(r.get("model")) if on_kit_pair(r) else None, r.get("budget") or {}
    return row[3] if row else b.get("retire") or (round(b["ctx"] * RETIRE_X) if b.get("ctx") else None)


def needs_line(prompt):
    m = NEEDS.search(prompt or "")
    return m.group(1) if m else None


def yes_line(prompt):
    m = YES.search(prompt or "")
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
    rides on a context past the size its role works well in. A line `Needs its context: "<why>"` passes it up to the
    role's retire; past the retire only the owner's quoted yes does: a reason the caller writes itself kept two
    sessions taking job after job to ~280k."""
    if not c["session"]:
        return None
    role = facts.role(c["session"])
    cap = ceiling(reg, role)
    ctx = facts.context(c["session"]) if cap else None
    if not ctx:
        return None
    retire = retire_of(reg, role)
    seen.update(session=c["session"], role=role, ctx=[ctx, cap], needs=needs_line(c["prompt"]), retire=retire)
    if ctx <= cap:
        return None
    if ctx > retire:
        seen["yes"] = yes_line(c["prompt"])
        if seen["yes"]:
            return None
        return (f"{role} session {c['session']} is at {k(ctx)} context, past its {k(retire)} retire",
                "a fresh session with a pointer brief; past the retire no `Needs its context:` line passes it, only "
                'the owner\'s quoted yes on a line `Owner yes: "<their words>"` (docs/workflow/coordinator.md)')
    if seen["needs"]:
        return None
    return (f"{role} session {c['session']} is at {k(ctx)} context, over its {k(cap)} ceiling",
            f"under its {k(retire)} retire, compact it and resume it (`{COMPACT_CALL.format(sid=c['session'])}`): "
            "its summary keeps the work; else a fresh session with a pointer brief; a job that needs this context: "
            'a line `Needs its context: "<why>"` (docs/workflow/coordinator.md)')


def j_ctx(agent, kind, f):
    """ctx-cap's judge: a logged refusal is right over the ceiling with no reason, or past the retire with no yes."""
    if "ctx" not in f:
        return None
    (ctx, cap), retire = f["ctx"], f.get("retire")
    if ctx <= cap:
        return False
    return not f.get("yes") if retire and ctx > retire else not f.get("needs")


def retire_line(role, sid, ctx, retire, top, cap=None):
    """`roles.py ctx`'s line for a session past its retire: what it does now, and what the owner does about it."""
    line = (f"ctx: RETIRE: {role} session {sid} is at {k(ctx)} context, past its {k(retire)} retire (`budget.retire`, "
            "tools/work/roles.json): take no new job; commit what you wrote, write where you stopped and what is left, "
            "answer, and end: the next job goes to a fresh session with a pointer brief")
    if top:
        line += "; a top-level session: tell the owner to compact it (`/compact`) or to open a fresh one"
    if top or ctx > compact_off(cap):
        line += (f"; no compaction ran by {k(ctx)}: OpenCode compacts at 70% of a model's `limit.input`, which the "
                 "kit's `opencode.snippet.jsonc` sets per model: tell the owner to merge it into their global "
                 "opencode.jsonc (the kit's `deploy.py --global` prints it)")
    return line


def self_check(reg, db, sid):
    """(code, line) of `roles.py ctx`: 1 with `retire_line` past the session's retire, else 0 with its numbers."""
    row = db.execute("select parent_id, agent, title from session_v2 where id = ?", (sid,)).fetchone()
    if not row:
        return 0, f"ctx: no session {sid} in the database"
    role = role_data.role_of(row[1], role_data.first_user(db, sid), row[2], row[0])
    ctx, cap, retire = last_context(db, sid), ceiling(reg, role), retire_of(reg, role)
    if not retire:
        return 0, f"ctx: {role} session {sid}: its role has no ceiling"
    if not ctx:
        return 0, f"ctx: {role} session {sid}: no context yet, or a compaction since; retire {k(retire)}"
    if ctx > retire:
        return 1, retire_line(role, sid, ctx, retire, not row[0], cap)
    return 0, f"ctx: {role} session {sid} at {k(ctx)}; ceiling {k(cap)}, retire {k(retire)}"


def cli(reg, args, db_path, env=None):
    """`roles.py ctx [--session <id>]`: (code, line); the session is `$OPENCODE_SESSION_ID` unless named. No database
    or a database error: 0, unknown (the check never stops the work)."""
    env = os.environ if env is None else env
    if args and (args[0] != "--session" or len(args) != 2):
        return 2, "usage: roles.py ctx [--session <ses_id>]  (else $OPENCODE_SESSION_ID)"
    sid = args[1] if args else env.get("OPENCODE_SESSION_ID", "")
    if not sid:
        return 2, "ctx: no session: pass --session <ses_id> (OPENCODE_SESSION_ID is unset)"
    try:
        return self_check(reg, role_data.connect(db_path), sid)
    except SystemExit as e:
        return 0, f"ctx: unknown ({e})"
    except sqlite3.Error as e:
        return 0, f"ctx: unknown (database: {e})"


def contexts(db_path, ids, reg_path):
    """{id: (tokens or None, ceiling or None, retire or None, role)} of each session in `ids`, its role by
    `role_data.role_of`; {} when the database (opened read-only) or the registry can't say."""
    try:
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        con = role_data.connect(db_path, timeout=2)
        try:
            rows = con.execute(f"select id, agent, title, parent_id from session_v2 where id in "
                               f"({','.join('?' * len(ids))})", ids).fetchall()
            roles = {i: role_data.role_of(a, role_data.first_user(con, i), t, p) for i, a, t, p in rows}
            return {i: (last_context(con, i), ceiling(reg, r), retire_of(reg, r), r) for i, r in roles.items()}
        finally:
            con.close()
    except (OSError, ValueError, sqlite3.Error, SystemExit):  # SystemExit: no database (role_data.connect)
        return {}


def cell(ctx):
    """`156k HEAVY` over the ceiling, ` 90k` under it, blank with no context."""
    tok, cap = ctx[0], ctx[1]
    return f"{k(tok):>4}{' HEAVY' if cap and tok > cap else ''}" if tok else ""


def watch(got, top=None):
    """The watchdog's lines from `contexts` of the coordinator (`top`) and its children: each session past its retire
    (no follow-up passes the gate: its next job goes to a fresh one; the coordinator's own fix is the owner's), and
    `compaction-off` once one ran uncompacted past `compact_off` of its ceiling (nothing else tells the owner their
    config never compacts)."""
    out = [f"WATCH[retire-{i[-8:]}]: {role} {i} is at {k(tok)} context, past its {k(retire)} retire: " + (
           "write the checkpoint and tell the owner to compact this session (`/compact`) or open a fresh one"
           if i == top else f"queue nothing to it; its next job goes to a fresh {role} with a pointer brief")
           for i, (tok, _cap, retire, role) in got.items() if tok and retire and tok > retire]
    peak = max((v[0] for v in got.values() if v[0] and v[0] > compact_off(v[1])), default=0)
    if peak:
        out.append(f"WATCH[compaction-off]: a session ran to {k(peak)} context uncompacted: OpenCode compacts at 70% "
                   "of a model's `limit.input`, unset here; tell the owner to merge the kit's `opencode.snippet.jsonc` "
                   "into their global opencode.jsonc (the kit's `deploy.py --global` prints it)")
    return out
