"""pi's sessions for the role tools, beside the opencode database (`role_data`). Read-only, stdlib only.

pi has no session database: `.pi/extensions/subagent.ts` writes each child it starts to
`<main tree>/.work/pi-children/<id>.json` ({id, parent, role, title, started, updated, busy, outcome}), and
`.pi/extensions/inbox.ts` touches `.work/pi-inbox/.seat` (the live coordinator's session id) every 30 s. A session's
tokens and $ are in its pi session file, `<agent dir>/sessions/<cwd>/<stamp>_<id>.jsonl` (the agent dir:
`$PI_CODING_AGENT_DIR`, else `~/.pi/agent`), one `message` line per assistant reply with its `usage`.

Read by `tools/work/coord-watch.py` (`children`, `seat`: the watchdog's child alarms) and `role_data.week_spend`
(`spend`: the role budgets), and `role_gate.Facts` (`record`: a resume's id, parent and role). The coordinators
counted: the live seat and every parent a child names.
"""
import json
import os
import pathlib
import re
import time

SEAT_LIVE_S = 120  # inbox.ts touches the seat every 30 s


def agent_dir():
    return pathlib.Path(os.environ.get("PI_CODING_AGENT_DIR") or pathlib.Path.home() / ".pi" / "agent")


def records(work):
    """The children's records in `work` (the main tree's `.work`), newest first."""
    out = []
    for f in (pathlib.Path(work) / "pi-children").glob("*.json"):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(r, dict) and r.get("id"):
            out.append(r)
    return sorted(out, key=lambda r: -int(r.get("updated") or 0))


def record(work, sid):
    """Child `sid`'s record, or None (none, unreadable, or an id that is no file name)."""
    if not sid or not re.fullmatch(r"[\w.-]+", sid):
        return None
    try:
        r = json.loads((pathlib.Path(work) / "pi-children" / f"{sid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return r if isinstance(r, dict) and r.get("id") == sid else None


def seat(work, now=None):
    """The live pi coordinator's session id (`.seat` touched within SEAT_LIVE_S), or None."""
    f = pathlib.Path(work) / "pi-inbox" / ".seat"
    try:
        if (now or time.time()) - f.stat().st_mtime < SEAT_LIVE_S:
            return f.read_text(encoding="utf-8").strip() or None
    except OSError:
        pass
    return None


def children(work, parent=None):
    """coord-watch's rows (id, title, updated in ms, busy, outcome) of pi's children, newest first; `parent`: that
    session's children only."""
    return [(str(r["id"]), str(r.get("title") or r.get("role") or ""), int(r.get("updated") or 0), bool(r.get("busy")),
             r.get("outcome")) for r in records(work) if not parent or r.get("parent") == parent]


def session_file(sid, root=None):
    hits = sorted((pathlib.Path(root or agent_dir()) / "sessions").glob(f"*/*_{sid}.jsonl"))
    return hits[-1] if hits else None


def usage(sid, since=0, root=None):
    """{(provider, model): [cost $, input, output, reasoning, cache read, cache write]} of a pi session's assistant
    replies at or after `since` (ms); {} when its file is not found. pi counts reasoning in `output`."""
    out = {}
    f = session_file(sid, root)
    if not f:
        return out
    try:
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            m = json.loads(line).get("message") or {}
        except (ValueError, AttributeError):
            continue
        u = m.get("usage") if isinstance(m, dict) and m.get("role") == "assistant" else None
        if not isinstance(u, dict) or int(m.get("timestamp") or 0) < since:
            continue
        row = out.setdefault((str(m.get("provider") or ""), str(m.get("model") or "")), [0.0, 0, 0, 0, 0, 0])
        row[0] += float((u.get("cost") or {}).get("total") or 0)
        for i, k in enumerate(("input", "output", None, "cacheRead", "cacheWrite"), 1):
            row[i] += int(u.get(k) or 0) if k else 0
    return out


def spend(work, since, root=None, now=None):
    """{session id: {"role", "created", "usage"}} of this project's pi sessions with replies at or after `since` (ms):
    each child updated since then, and each coordinator (the live seat, every parent a child names)."""
    recs = [r for r in records(work) if int(r.get("updated") or 0) >= since]
    who = {str(r["id"]): (str(r.get("role") or "other"), int(r.get("started") or 0)) for r in recs}
    for p in [seat(work, now), *(r.get("parent") for r in records(work))]:
        if p and str(p) not in who:
            who[str(p)] = ("coordinator", 0)
    out = {}
    for sid, (role, created) in who.items():
        u = usage(sid, since, root)
        if u:
            out[sid] = {"role": role, "created": created, "usage": u}
    return out
