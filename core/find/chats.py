"""The project's chats as a source: which ones are its own, what changed, and who said each text."""
import json
import re
import sqlite3
from pathlib import Path

import common
from find.mask import mask

PIECE = 1200  # characters; a hit is one piece of a message
# The harness wrote these into a message that the engine takes for typed.
WRAPPED = re.compile(r"<(system-reminder|background-result|task-notification)\b.*?(?:</\1>|\Z)", re.S)
POSTED = re.compile(r"\s*(?:\[watch\]|WATCH\[)")


class Unread(Exception):
    """A source, or one chat or file of it, that could not be read."""


def pieces(text):
    """The text in parts of at most PIECE characters, cut between paragraphs, else lines, else words."""
    out = []
    while len(text) > PIECE:
        cut = next((at for mark in ("\n\n", "\n", " ") if (at := text.rfind(mark, PIECE // 3, PIECE)) > 0), PIECE)
        out.append(text[:cut])
        text = text[cut:].lstrip()
    return [p for p in (*out, text) if p.strip()]


def _own(rows, engine, main):
    """The ids of this project's sessions, and how many children were left out as nobody can tell whose they are.

    Its folders are the repository, its worktrees, and a removed worktree under `<repository>-wt/`. A child that worked
    in a folder of no repository belongs to its parent; one in another repository never comes in."""
    lanes, place = Path(f"{main}-wt"), {}
    for folder in {r["directory"] for r in rows}:
        if engine._in_project(folder, main):
            place[folder] = "own"
        elif not Path(folder).is_dir():
            place[folder] = "own" if lanes in Path(folder).resolve().parents else "gone"
        else:
            try:
                place[folder] = common.root(folder) and "other"
            except (common.Refused, OSError):
                place[folder] = "none"
    by, verdict = {r["id"]: r for r in rows}, {}

    def of(sid, depth=0):
        if sid not in by or depth > 50:
            return "none"
        if sid not in verdict:
            row = by[sid]
            verdict[sid] = here = place[row["directory"]]
            if here in ("none", "gone"):
                above = of(row["parent_id"], depth + 1)
                verdict[sid] = {"none": above, "gone": "lost" if above in ("own", "lost") else "gone"}[here]
        return verdict[sid]
    own = [r for r in rows if of(r["id"]) == "own"]
    return own, sum(v == "lost" for v in verdict.values())


def listing():
    """{sid: {"mark","name","role"}} and notes. The mark changes with each new or changed message.

    `engine.sessions()` would ask the running server and drops the chats of removed worktrees; the times in the session
    row lag behind its messages. So an engine with a database is read here, any other through `sessions()`."""
    engine = common.engine()
    if not hasattr(engine, "_db"):
        return {s["id"]: {"mark": s["updated"], "name": mask(s["title"] or ""), "role": s["role"], "engine": engine}
                for s in engine.sessions(24 * 36500)}, []
    try:
        with engine._db() as db:
            rows = db.execute("select id, parent_id, directory, title, agent, metadata from session_v2").fetchall()
            own, lost = _own(rows, engine, common.main_tree())
            marks = {r["id"]: r["mark"] for r in db.execute(
                "select s.value id, (select m.seq || ':' || m.time_updated || ':' || coalesce((select max(p.time_updated) "
                "from session_part p where p.session_id = m.session_id and p.message_id = m.id), 0) from session_message m "
                "where m.session_id = s.value order by m.seq desc limit 1) mark from json_each(?) s",
                (json.dumps([r["id"] for r in own]),))}
    except (common.Refused, sqlite3.Error, OSError) as e:
        raise Unread(getattr(e, "why", None) or str(e))
    out = {}
    for r in own:
        kit = json.loads(r["metadata"] or "{}").get("kit") or {}
        out[r["id"]] = {"mark": marks[r["id"]] or "", "name": mask(r["title"] or ""), "role": kit.get("role") or r["agent"],
                        "engine": engine}
    left = f"left out: {lost} child chat{'s' * (lost != 1)} whose folder is gone, so nobody can tell the project"
    return out, [left] if lost else []


def _who(m):
    """(who, text): the engine tells who said it; the harness's own lines in a typed message are not the owner's."""
    if m["who"] != "owner":
        return m["who"], m["text"]
    own = WRAPPED.sub("", m["text"])
    return ("code", m["text"]) if POSTED.match(own) or not own.strip() else ("owner", own)


def _answers(engine, sid, since):
    """{message id: [text]}: what the owner picked or wrote in the question tool, with the question."""
    out = {}
    if not hasattr(engine, "_db") or sid.startswith(engine.OURS):
        return out
    with engine._db() as db:
        for r in db.execute(
                "select p.message_id, p.data from session_part p join session_v2 s on s.id = p.session_id where "
                "p.session_id = ? and s.parent_id is null and p.time_created >= ? and p.type = 'tool' and "
                "json_extract(p.data, '$.name') = 'question'", (sid, engine._ms(since) if since else 0)):
            state = json.loads(r["data"]).get("state") or {}
            asked = (state.get("input") or {}).get("questions") or []
            for n, some in enumerate((state.get("metadata") or {}).get("answers") or []):
                if some:
                    question = asked[n].get("question", "") if n < len(asked) else ""
                    out.setdefault(r["message_id"], []).append(f"{' / '.join(some)}\n(the answer to: {question})")
    return out


def read(sid, item, last):
    """(from when on the index is replaced, or None for all; its new pieces; where to go on next time).
    `last` is the third value of the call before. A piece: (ref, n, who, at, head, text)."""
    engine = item["engine"]
    end, since = json.loads(last) if last else (None, None)
    try:
        said = engine.messages(sid, since)
        if since and end not in {m["id"] for m in said}:  # taken back meanwhile, and maybe more before it
            since, said = None, engine.messages(sid)
        answers = _answers(engine, sid, since)
    except (common.Refused, sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise Unread(f"{type(e).__name__}: {e}")
    out = []
    for m in said:
        texts = [_who(m), *(("owner", text) for text in answers.get(m["id"], []))]
        parts = [(who, piece) for who, text in texts for piece in pieces(mask(text))]
        out += [(m["id"], n, who, m["at"], "", piece) for n, (who, piece) in enumerate(parts)]
    return since, out, json.dumps([said[-1]["id"], said[-1]["at"]]) if said else None
