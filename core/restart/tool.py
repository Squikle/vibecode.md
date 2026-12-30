"""What `kit restart` asks of OpenCode, for the whole machine: every project's sessions hang on one server. No guess by time: who works
is `/api/session/active`, a command behind a session is in OpenCode's own table `job`, and a server is known by the id of its start."""
import contextlib
import json
import os
import sqlite3
from pathlib import Path

import common
from engine import opencode as engine
from find.mask import mask

SHELL_MARKS = ("AGENT", "AI_AGENT", "CLAUDE_AGENT_SDK_VERSION", "OPENCODE", "OPENCODE_SESSION_ID", "OPENCODE_TERMINAL")  # of an agent's shell: a server that starts there would hand them on
LONG = 300  # characters of a command: which one it was often stands at its end


def _service(what):
    engine.refuse_from_temp()
    env = {k: v for k, v in os.environ.items() if k.upper() not in SHELL_MARKS}
    # After the limit its whole tree is ended, and a server that is still starting is in it: OpenCode itself waits up to 120 s for one.
    done = common.run([*engine._exe(), "service", what], 30 if what == "status" else 300, env=env)
    return done.returncode, (done.stdout + done.stderr).strip()


@contextlib.contextmanager
def _database():
    try:
        with engine.database() as db:
            yield db
    except sqlite3.Error as e:  # busy for a moment, as just after a start
        common.refuse(f"OpenCode's database: {e}", "try again")


def restart():
    return _service("restart")[1]


def start():
    """Only when none lives: `opencode service start` ends one that does not answer."""
    return "it runs and does not answer, so no other one was started" if engine.lives() else _service("start")[1]


def server():
    """The id of this start of the background server, or None: there is none."""
    code, said = _service("status")
    return engine.registered()[1].get("id") if not code and said.startswith("http") else None


def lives():
    """The id of the one whose process lives, though it may not answer, or None."""
    return (engine.lives() or {}).get("id")


def answers():
    try:
        return engine._api("GET", "/api/session/active") is not None
    except common.Refused:
        return False


def role(sid):
    """The role of a session: the kit's own entry, else the agent of its last answer; None: OpenCode does not know the session."""
    with _database() as db:
        row = db.execute("select agent, metadata from session_v2 where id = ?", (sid,)).fetchone()
        return row and _role(db, sid, row)


def _role(db, sid, row):
    last = db.execute("select json_extract(data, '$.agent') from session_message where session_id = ? and type = 'assistant' order by seq desc limit 1", (sid,)).fetchone()
    return (json.loads(row["metadata"] or "{}").get("kit") or {}).get("role") or (last and last[0]) or row["agent"] or "?"


def cut():
    """[{id, project, role, title, closed, stopped: by the owner, works: what it runs now or "", jobs: [its commands in the background], calls: {OpenCode's id
    of each command: the command}}]: all that a restart cuts. Who waits for a subagent is not cut: OpenCode takes up the subagent and hands its answer over."""
    active, out = engine._api("GET", "/api/session/active") or {}, []
    with _database() as db:
        jobs = {}
        for r in db.execute("select id, session_id, title from job where status = 'running' and kind = 'shell' order by time_created"):
            jobs.setdefault(r["session_id"], {})[r["id"]] = _short("shell", r["title"])
        for r in db.execute("select id, directory, title, agent, metadata, time_archived, time_busy, time_idle, idle_outcome from session_v2 where id in (select value from json_each(?)) order by directory, time_created",
                            (json.dumps([*{*active, *jobs}]),)).fetchall():
            works, call = _runs(db, r["id"]) if r["id"] in active else ("", {})
            behind = jobs.get(r["id"], {})
            out.append({"id": r["id"], "project": _project(r["directory"]), "role": _role(db, r["id"], r), "title": r["title"] or "", "closed": r["time_archived"] is not None,
                        "stopped": r["id"] not in active and r["idle_outcome"] == "interrupted" and (r["time_idle"] or 0) >= (r["time_busy"] or 0) and engine._cut_off(db, r["id"]),
                        "works": works, "jobs": [*behind.values()], "calls": {**call, **behind}})
    return out


def _runs(db, sid):
    rows = db.execute("select call_id, data from session_part where session_id = ? and type = 'tool' and json_extract(data, '$.state.status') = 'running' order by time_created, call_id", (sid,)).fetchall()
    runs, calls = [], {}
    for row in rows:  # several calls may run side by side
        part = json.loads(row["data"])
        given = part["state"].get("input") or {}
        runs.append(_short(part.get("name") or "a tool", given.get("command") or given.get("description") or next(iter(given.values()), "")))
        if part.get("name") == "shell":
            calls[row["call_id"]] = runs[-1]
    return ", ".join(runs) or "an answer", calls


def _short(kind, what):
    line = (mask(str(what)).strip().splitlines() or [""])[0]
    return f"{kind} `{line[:LONG]}{'...' * (len(line) > LONG)}`"


def _project(folder):
    try:
        tree = common.main_tree(folder)
        return (tree.parent if tree.name == common.HIDDEN else tree).name
    except (common.Refused, OSError):  # gone, or no repository
        return Path(folder).name


def went_on(sid, since, works):
    """Nothing hangs: a turn began since the cut (ms), and OpenCode then handed over by itself what it kept for the session. Or, of one
    that was at work, the turn came to a good end before the cut. After 10 tries OpenCode ends a cut turn as `failed` and wakes nobody."""
    with _database() as db:
        row = db.execute("select time_busy busy, time_idle idle, idle_outcome from session_v2 where id = ?", (sid,)).fetchone()
    return not row or (row["busy"] or 0) > since or bool(works) and (row["idle"] or 0) >= (row["busy"] or 0) and row["idle_outcome"] == "succeeded"


def hit(sid, calls, late):
    """Those of its commands that the restart cut: one may have ended between the list and the cut. None: OpenCode, which looks through
    them 2 to 7 s after its start, has not said it yet. `late`: that is not waited for."""
    out = []
    with _database() as db:
        for call, what in calls.items():
            part = db.execute("select data from session_part where session_id = ? and call_id = ? and type = 'tool' order by time_updated desc limit 1", (sid, call)).fetchone()
            if part:
                state = json.loads(part[0])["state"]
                cut = state["status"] == "running" or (state.get("error") or {}).get("type") == "aborted"
            else:
                said = db.execute("select text from (select json_extract(data, '$.text') text from session_message where session_id = :sid and type = 'synthetic' union all "
                                  "select json_extract(payload, '$.text') from session_inbox where session_id = :sid) where instr(text, :id)", {"sid": sid, "id": f'id="{call}" state="'}).fetchone()
                if not said and not late:
                    return None
                cut = not said or f'id="{call}" state="cancelled"' in said[0]
            out += [what] * cut
    return out


def tell(sid, text, key):
    """Wakes the session. The same key twice is one message, so a second run tells nobody again."""
    return engine.send(sid, text, key, later=engine.holds(sid), by="restart")
