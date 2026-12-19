"""pi's sessions for the role tools, beside the opencode database (`role_data`). Read-only, stdlib only.

pi has no session database: `.pi/extensions/subagent.ts` writes each child it starts to
`<main tree>/.work/pi-children/<id>.json` ({id, parent, role, title, started, updated, busy, outcome}), and
`.pi/extensions/inbox.ts` touches `.work/pi-inbox/.seat` (the live coordinator's session id) every 30 s. A session's
tokens and $ are in its pi session file, `<agent dir>/sessions/<cwd>/<stamp>_<id>.jsonl` (the agent dir:
`$PI_CODING_AGENT_DIR`, else `~/.pi/agent`), one `message` line per assistant reply with its `usage`.

Read by `tools/work/coord-watch.py` (`children`, `seat`: the watchdog's child alarms) and `role_data.week_spend`
(`spend`: the role budgets), and `role_gate.Facts` (`record`: a resume's id, parent and role). The coordinators
counted: the live seat and every parent a child names.

`attach` (through `role_data.connect`): every reader of the opencode database sees pi's sessions too. Each pi session
file becomes rows of OpenCode's shape in TEMP tables `pi_session_v2`, `pi_session_message`, `pi_session_part`, and
TEMP views `session_v2`, `session_message`, `session_part` (SQLite looks in `temp` first) are OpenCode's rows UNION
ALL pi's. A claude-sub session (provider `claude-agent`) holds Claude Code's tool calls as text lines only; its tool
parts come from Claude Code's transcript, `<$CLAUDE_CONFIG_DIR or ~/.claude>/projects/*/<uuid_of(id)>.jsonl`.
pi's own `read` returns its lines unnumbered: its part gets OpenCode's `metadata.display` span (`_pi_read_span`).
"""
import hashlib
import json
import os
import pathlib
import re
import time
from datetime import datetime

SEAT_LIVE_S = 120  # inbox.ts touches the seat every 30 s
ROTATE_GAP = 4  # consecutive missing `#n` Claude transcript rotations before stopping the probe
TABLES = {  # the opencode columns the readers use, when there is no opencode database to copy them from
    "session_v2": ("id", "project_id", "parent_id", "slug", "directory", "title", "version", "cost", "tokens_input",
                   "tokens_output", "tokens_reasoning", "tokens_cache_read", "tokens_cache_write", "agent", "model",
                   "time_created", "time_updated", "time_archived", "time_idle", "idle_outcome", "time_busy"),
    "session_message": ("id", "session_id", "type", "seq", "time_created", "time_updated", "data"),
    "session_part": ("message_id", "session_id", "ordinal", "type", "call_id", "time_created", "time_updated", "data")}
CLAUDE_TOOLS = {"Bash": "bash", "PowerShell": "shell", "Task": "task", "Agent": "task", "MultiEdit": "multiedit"}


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


def files(root=None):
    return sorted((pathlib.Path(root or agent_dir()) / "sessions").glob("*/*.jsonl"))


def uuid_of(sid):
    """The Claude Code session id claude-sub.ts gives pi session `sid` (its `uuidOf`)."""
    if re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", sid, re.I):
        return sid.lower()
    h = hashlib.sha256(sid.encode()).hexdigest()
    return f"{h[:8]}-{h[8:12]}-4{h[13:16]}-a{h[17:20]}-{h[20:32]}"


def _ms(ts):
    """Epoch ms of an ISO stamp (pi's and Claude Code's entries) or of a number; 0 when neither."""
    if isinstance(ts, (int, float)):
        return int(ts)
    try:
        return round(datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return 0


def _lines(f):
    try:
        text = pathlib.Path(f).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict):
            out.append(e)
    return out


def _text(content):
    if isinstance(content, str):
        return content
    return "\n".join(c.get("text") or "" for c in content or [] if isinstance(c, dict) and c.get("type") == "text")


PI_READ_NOTE = re.compile(r"\n\n\[(?:Showing lines (\d+)-(\d+) of \d+[^\]\n]*|\d+ more lines in file\. Use offset=(\d+) "
                          r"to continue\.)\]$")  # the note pi's read.js closes a partial read with
PI_READ_LONG = re.compile(r"\[Line \d+ is [^\]\n]*, exceeds [^\]\n]* limit\. Use bash: [^\n]*\]")  # a line it cannot show


def _pi_read_span(args, content):
    """The lines pi's own `read` returned, as OpenCode's `metadata.display` ({lineStart, lineEnd}), or None: pi returns
    them unnumbered (its read.js), so they are its offset on, counted in its first text part up to its closing note
    (nested-rules.ts adds parts after it)."""
    text = next((c.get("text") for c in content or [] if isinstance(c, dict) and c.get("type") == "text"), None)
    if not isinstance(text, str) or PI_READ_LONG.fullmatch(text):
        return None
    try:
        start = max(1, int((args or {}).get("offset") or 1))
    except (TypeError, ValueError):
        return None
    note = PI_READ_NOTE.search(text)
    if note and note[1]:
        return {"lineStart": int(note[1]), "lineEnd": int(note[2])}
    end = int(note[3]) - 1 if note else start + len(text.splitlines()) - 1
    return {"lineStart": start, "lineEnd": end} if end >= start else None


def _claude_files(sid, claude=None, seeds=()):
    """Claude Code transcripts for pi session `sid` and its compaction/rotation seeds (`s`, `s#1`, `s#2`, ...)."""
    base = pathlib.Path(claude or os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude") / "projects"
    if not base.is_dir():
        return []
    dirs = [d for d in sorted(base.iterdir()) if d.is_dir()]
    out, seen = [], set()
    for s in (sid, *seeds):
        n, miss = 0, 0
        while miss < ROTATE_GAP:
            name, hit = f"{uuid_of(f'{s}#{n}' if n else s)}.jsonl", False
            for d in dirs:
                p = d / name
                if p.is_file():
                    hit = True
                    if p not in seen:
                        seen.add(p)
                        out.append(p)
            miss = 0 if hit else (miss + 1 if n else 0)
            n += 1
    return out


def _claude_tools(sid, claude=None, seeds=()):
    """[(ms, tool part data)] of Claude Code's tool calls in pi session `sid`'s transcript(s), oldest first."""
    calls, order = {}, []
    for path in _claude_files(sid, claude, seeds):
        for e in _lines(path):
            if e.get("type") not in (None, "assistant", "user"):
                continue  # skip api-request-blob snapshots that repeat tool_use without timestamps
            for c in (e.get("message") or {}).get("content") or []:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "tool_use" and c.get("id") and c["id"] not in calls:
                    inp = dict(c.get("input") or {})
                    if "file_path" in inp:
                        inp.setdefault("filePath", inp["file_path"])
                    name = str(c.get("name") or "")
                    calls[c["id"]] = {"type": "tool", "id": c["id"], "name": CLAUDE_TOOLS.get(name, name.lower()),
                                      "state": {"status": "running", "input": inp}}
                    order.append((_ms(e.get("timestamp")), c["id"]))
                elif c.get("type") == "tool_result" and c.get("tool_use_id") in calls:
                    st, out = calls[c["tool_use_id"]]["state"], _text(c.get("content"))
                    st.update({"status": "error", "error": out} if c.get("is_error") else {"status": "completed", "output": out})
    return [(t, calls[i]) for t, i in order]


def _merge_claude(sid, msgs, parts, calls, seeds, claude):
    """Append Claude Code's transcript tool parts into `parts` for a claude-sub session."""
    asks = [(at, mid) for mid, kind, at, _ in msgs if kind == "assistant"]
    for at, data in _claude_tools(sid, claude, seeds):
        if data["id"] not in calls:
            mid = next((i for t, i in asks if t >= at), asks[-1][1] if asks else f"{sid}-live")
            parts.append((mid, "tool", data["id"], at, data))


def _session(f, recs, claude=None, with_seeds=False):
    """(session row, [message rows], [part rows]) of one pi session file, in OpenCode's shape; None if no header."""
    es = _lines(f)
    if not es or es[0].get("type") != "session" or not es[0].get("id"):
        return (None, ()) if with_seeds else None
    sid = str(es[0]["id"])
    rec = recs.get(sid) or {}
    born = _ms(es[0].get("timestamp"))
    s = {"id": sid, "project_id": "pi", "parent_id": rec.get("parent"), "slug": sid, "directory": es[0].get("cwd") or "",
         "title": rec.get("title") or "", "version": "pi", "cost": 0.0, "tokens_input": 0, "tokens_output": 0,
         "tokens_reasoning": 0, "tokens_cache_read": 0, "tokens_cache_write": 0, "agent": rec.get("role"),
         "model": None, "time_created": int(rec.get("started") or born), "time_updated": born, "time_archived": None,
         "time_idle": None, "idle_outcome": None, "time_busy": None}
    msgs, parts, calls, prov, seeds = [], [], {}, set(), []
    for n, e in enumerate(es[1:], 1):
        t, at, eid = e.get("type"), _ms(e.get("timestamp")), e.get("id") or f"{sid}-{n}"
        s["time_updated"] = max(s["time_updated"], at)
        if t == "model_change":
            s["model"] = json.dumps({"id": e.get("modelId"), "providerID": e.get("provider")})
            if e.get("provider"):
                prov.add(e.get("provider"))
        elif t == "custom" and isinstance(e.get("data"), dict) and e["data"].get("role") and not rec.get("role"):
            s["agent"] = e["data"]["role"]
        elif t == "session_info" and e.get("name") and not rec.get("title"):
            s["title"] = e["name"]
        elif t == "compaction":
            if at:
                seeds.append(f"{sid}@{at}")
            msgs.append((eid, "compaction", at, {"time": {"created": at}, "status": "completed", "reason": "auto",
                                                         "summary": e.get("summary") or "", "tokensBefore": e.get("tokensBefore")}))
        elif t == "custom_message":
            msgs.append((eid, "synthetic", at, {"time": {"created": at}, "text": _text(e.get("content"))}))
        elif t == "message" and isinstance(m := e.get("message"), dict):
            role, at = m.get("role"), _ms(m.get("timestamp")) or at
            s["time_updated"] = max(s["time_updated"], at)
            if role == "user":
                msgs.append((eid, "user", at, {"time": {"created": at}, "text": _text(m.get("content"))}))
                s["time_busy"] = at
            elif role == "assistant":
                u = m.get("usage") or {}
                tok = {"input": int(u.get("input") or 0), "output": int(u.get("output") or 0), "reasoning": 0,
                       "cache": {"read": int(u.get("cacheRead") or 0), "write": int(u.get("cacheWrite") or 0)}}
                cost = float((u.get("cost") or {}).get("total") or 0)
                prov.add(m.get("provider"))
                for k, v in (("cost", cost), ("tokens_input", tok["input"]), ("tokens_output", tok["output"]),
                             ("tokens_cache_read", tok["cache"]["read"]), ("tokens_cache_write", tok["cache"]["write"])):
                    s[k] += v
                if isinstance(last := u.get("last"), dict):  # claude-sub: the turn's sum above, its last call here
                    tok = {"input": int(last.get("input") or 0), "output": int(last.get("output") or 0), "reasoning": 0,
                           "cache": {"read": int(last.get("cacheRead") or 0), "write": int(last.get("cacheWrite") or 0)}}
                msgs.append((eid, "assistant", at, {  # a message's tokens: its last request's, as OpenCode's step
                    "time": {"created": at, "completed": at}, "agent": s["agent"], "finish": m.get("stopReason"),
                    "model": {"id": m.get("model"), "providerID": m.get("provider")}, "cost": cost, "tokens": tok}))
                if m.get("stopReason") != "toolUse":
                    s["time_idle"] = at
                for c in m.get("content") or []:
                    if not isinstance(c, dict):
                        continue
                    if c.get("type") == "text" and c.get("text"):
                        parts.append((eid, "text", None, at, {"type": "text", "text": c["text"]}))
                    elif c.get("type") == "thinking" and c.get("thinking"):
                        parts.append((eid, "reasoning", None, at, {"type": "reasoning", "text": c["thinking"]}))
                    elif c.get("type") == "toolCall" and c.get("id"):
                        calls[c["id"]] = {"type": "tool", "id": c["id"], "name": c.get("name") or "",
                                          "state": {"status": "running", "input": c.get("arguments") or {}}}
                        parts.append((eid, "tool", c["id"], at, calls[c["id"]]))
            elif role == "toolResult" and m.get("toolCallId") in calls:
                call = calls[m["toolCallId"]]
                st, out = call["state"], _text(m.get("content"))
                st.update({"status": "error", "error": out} if m.get("isError") else {"status": "completed", "output": out})
                if call["name"] == "read" and not m.get("isError") and (span := _pi_read_span(st["input"], m.get("content"))):
                    st["metadata"] = {"display": span}  # gate_coord.read_lines: the span, as OpenCode's read stores it
    if "claude-agent" in prov:  # claude-sub: Claude Code's own tools are in its transcript even when pi MCP tools ran too
        _merge_claude(sid, msgs, parts, calls, seeds, claude)
    if rec:  # a child's own record knows when it went busy or idle
        s["idle_outcome"] = rec.get("outcome")
        upd = int(rec.get("updated") or s["time_updated"])
        s["time_busy"], s["time_idle"] = (upd, None) if rec.get("busy") else (s["time_busy"] or s["time_created"], upd)
    return ((s, msgs, parts), tuple(seeds)) if with_seeds else (s, msgs, parts)


_SEEN = {}  # a watcher's beat reconnects often: a session file parsed once while it and its record stay the same


def _parsed(f, recs, claude):
    try:
        st = f.stat()
    except OSError:
        return None
    sid = f.stem.split("_", 1)[-1]
    f_key = (st.st_mtime_ns, st.st_size, json.dumps(recs.get(sid), sort_keys=True), str(claude))
    prev = _SEEN.get(f)
    if prev and prev[0] == f_key:
        c_stats = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in _claude_files(sid, claude, prev[2]))
        if prev[1] == c_stats:
            return prev[3]
    res, seeds = _session(f, recs, claude, with_seeds=True)
    c_stats = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in _claude_files(sid, claude, seeds))
    _SEEN[f] = (f_key, c_stats, seeds, res)
    return res


def attach(con, work=None, root=None, claude=None):
    """Make `con` (the opencode database, or an empty one) show pi's sessions: TEMP tables `pi_<table>` and TEMP views
    `<table>` over OpenCode's rows and pi's (module doc). `work`: the main tree's `.work` (the children's records).
    Returns how many pi sessions it added; nothing here throws on a bad file (it is skipped)."""
    recs = {str(r["id"]): r for r in records(work)} if work else {}
    rows = [x for f in files(root) if (x := _parsed(f, recs, claude))]
    for table, default in TABLES.items():
        have = [r[1] for r in con.execute(f"pragma main.table_info({table})")]
        cols = have or list(default)
        con.execute(f"drop view if exists temp.{table}")
        con.execute(f"drop table if exists temp.pi_{table}")
        con.execute(f"create temp table pi_{table} ({', '.join(cols)})")
        if table == "session_v2":
            vals = [s for s, _, _ in rows]
        elif table == "session_message":
            vals = [{"id": i or f"{s['id']}-{n}", "session_id": s["id"], "type": k, "seq": n, "time_created": at,
                     "time_updated": at, "data": json.dumps(d)} for s, ms, _ in rows for n, (i, k, at, d) in enumerate(ms)]
        else:
            vals = [{"message_id": mid, "session_id": s["id"], "ordinal": n, "type": k, "call_id": cid, "time_created": at,
                     "time_updated": at, "data": json.dumps(d)} for s, _, ps in rows for n, (mid, k, cid, at, d) in enumerate(ps)]
        con.executemany(f"insert into pi_{table} values ({', '.join('?' * len(cols))})",
                        [[v.get(c) for c in cols] for v in vals])
        both = f"select * from main.{table} union all " if have else ""
        con.execute(f"create temp view {table} as {both}select * from temp.pi_{table}")
    return len(rows)
