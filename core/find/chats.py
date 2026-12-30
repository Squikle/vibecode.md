"""The project's chats as a source: which ones are its own, what changed, and who said each text."""
import functools
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

import common
from engine.said import Quoted, cut
from find.mask import ASKS, GONE, mask

PIECE = 1200  # characters; a hit is one piece of a message
BESIDE = 120  # characters of a question beside its answer, and of the answer beside the question
WEEK, EVER = 7, 36500  # days of the owner's messages that are read for what an agent repeats: for new messages, and for a whole chat
LATE = 30000  # rows: so many of the newest are looked through for a change in an older message; here about 3 days


class Unread(Exception):
    """A source, or one chat or file of it, that could not be read."""


def pieces(text):
    """The text in parts of at most PIECE characters, cut between paragraphs, else lines, else words. One that begins within what the owner
    quotes says first whose words those are."""
    out, at = [], 0
    while len(text) - at > PIECE:
        ends = next((to for mark in ("\n\n", "\n", " ") if (to := text.rfind(mark, at + PIECE // 3, at + PIECE)) > 0),
                   at + PIECE)
        out.append(cut(text[:ends], at))
        at = re.compile(r"\s*").match(text, ends).end()
    return [p for p in (*out, cut(text, at)) if p.strip()]


def _alive(top):
    """The repository of this checkout exists. A removed worktree may leave its `.git` file behind."""
    git = top / ".git"
    return git.is_dir() or (top / git.read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()).exists()


def _place(folder, main, lanes):
    """Whose a folder is: "own", "other", of "none", "gone", or "broken" when its record or its `.git` is.

    What stands in one of the folders `lanes` is a worktree, also when it was removed, unless another repository has it."""
    if not folder or not isinstance(folder, str):
        return "broken"
    lane = False
    try:
        at = Path(folder).resolve()
        lane = bool(lanes & {*at.parents})
        if common.main_tree(at) in (main, common.main_tree(common.place())):
            return "own"
        top = common.root(at)
        return "own" if lane and not (lanes & {*top.parents} and _alive(top)) else "other"
    except common.Refused:
        return "own" if lane else "none" if at.is_dir() else "gone"
    except (OSError, ValueError, IndexError):
        return "own" if lane else "broken"


def _own(rows, main):
    """The rows of this project's sessions, how many children were left out as nobody can tell whose they are, and the
    ids whose folder cannot be judged. A child that worked in a folder of no repository belongs to its parent; one in
    another repository never comes in."""
    lanes = common.engine().lanes()
    place = {folder: _place(folder, main, lanes) for folder in {r["directory"] for r in rows}}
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
    return own, sum(v == "lost" for v in verdict.values()), [sid for sid, v in verdict.items() if v == "broken"]


# How many messages, the last one with its own and its last part's time, how many parts.
MARK = """select s.value id, (select count(*) from session_message m where m.session_id = s.value) || ':' ||
    (select m.seq || ':' || m.time_updated || ':' || coalesce((select max(p.time_updated) from session_part p
     where p.session_id = m.session_id and p.message_id = m.id), 0) from session_message m where m.session_id = s.value
     order by m.seq desc limit 1) || ':' || (select count(*) from session_part p where p.session_id = s.value) mark
    from json_each(?) s"""
NEWEST = "select session_id, max(time_updated) at from {0} not indexed where rowid > (select max(rowid) from {0}) - ? " \
         "group by session_id"


def listing():
    """{sid: {"mark","newest","name","role","engine","typed"}} and notes. The mark changes with each new message or part and with the last
    message; `newest` grows when any of the newest rows changes, so also a part of an older message.

    `engine.sessions()` would ask the running server and drops the chats of removed worktrees; the times in the session
    row lag behind its messages. So an engine with a database is read here, any other through `sessions()`. Not through
    `engine.chats()`: there one broken record ends the listing, and a worktree removed by half is no longer ours."""
    engine = common.engine()
    typed = functools.cache(lambda days: engine.owner_texts(days, kit=True))  # one reading for all chats of this call
    if not hasattr(engine, "database"):
        return {s["id"]: {"typed": typed, "mark": s["updated"], "name": mask(s["title"] or ""), "role": s["role"], "engine": engine}
                for s in engine.sessions(24 * 36500)}, []
    try:
        with engine.database() as db:
            rows = db.execute("select id, parent_id, directory, title, agent, metadata from session_v2").fetchall()
            own, lost, broken = _own(rows, common.home())
            marks = {r["id"]: r["mark"] for r in db.execute(MARK, (json.dumps([r["id"] for r in own]),))}
            newest = {}
            for table in ("session_message", "session_part"):
                for r in db.execute(NEWEST.format(table), (LATE,)):
                    newest[r["session_id"]] = max(r["at"], newest.get(r["session_id"], 0))
    except common.Refused as e:
        raise Unread(f"{e.why} ({e.fix})")
    except (sqlite3.Error, OSError) as e:
        raise Unread(f"their database: {e}")
    out = {}
    for r in own:
        try:
            kit = json.loads(r["metadata"] or "{}").get("kit") or {}
            out[r["id"]] = {"typed": typed, "mark": marks[r["id"]] or "", "newest": newest.get(r["id"], 0),
                            "name": mask(r["title"] or ""), "role": kit.get("role") or r["agent"], "engine": engine}
        except (ValueError, AttributeError, TypeError):
            broken.append(r["id"])
    notes = []
    if lost:
        notes.append(f"left out: {lost} child chat{'s' * (lost != 1)} whose folder is gone, so nobody can tell the "
                     "project")
    if broken:
        notes.append(f"NOT READ {len(broken)} of the chats: a broken record, or a folder with a broken `.git`: "
                     f"{', '.join(map(str, sorted(broken)[:3]))}{', ...' * (len(broken) > 3)}")
    return out, notes


def _answers(engine, sid, since):
    """{message id: [(question, answer, header, when they gave it)]}: what the owner picked or wrote in the question tool."""
    out = {}
    if not hasattr(engine, "database") or sid.startswith(engine.OURS):
        return out
    with engine.database() as db:
        for r in db.execute(
                "select p.message_id, p.data, p.time_updated at from session_part p join session_v2 s on s.id = p.session_id where "
                "p.session_id = ? and s.parent_id is null and p.time_created >= ? and p.type = 'tool' and "
                "json_extract(p.data, '$.name') = 'question'", (sid, engine.ms(since) if since else 0)):
            state = json.loads(r["data"]).get("state") or {}
            asked = (state.get("input") or {}).get("questions") or []
            for n, some in enumerate((state.get("metadata") or {}).get("answers") or []):
                if some:
                    one = asked[n] if n < len(asked) else {}
                    out.setdefault(r["message_id"], []).append(
                        (one.get("question", ""), " / ".join(some), one.get("header") or "",
                         datetime.fromtimestamp(r["at"] / 1000).isoformat(timespec="seconds")))
    return out


def _start(text):
    text = " ".join(text.split())
    return text[:BESIDE] + "..." * (len(text) > BESIDE)


def _asked(question, answer, header):
    """`answer`: masked. The question is the agent's and the answer the owner's; each stands beside the other. Whatever answers a question
    for a password, key, token, secret or PIN is taken for one; its header may be all that names it."""
    question, answer = mask(question), GONE if ASKS.search(f"{header}\n{question}") else answer
    return [("agent", question, f"the owner answered: {_start(answer)}"),
            ("owner", answer, f"answers the agent's question: {_start(question)}")]


def _since(engine, sid, last):
    """(the time of the oldest message that is new or changed since `last`, None for the whole chat; the next `last`)."""
    ours = "session_message where session_id = ?"
    older = "select count(*) from session_part where session_id = ? and time_updated < ?"

    def one(ask, *more):
        return db.execute(ask, (sid, *more)).fetchone()
    with engine.database() as db:
        count, end, newest = one(f"select count(*), max(time_created), max(time_updated) from {ours}")
        part, = one("select max(time_updated) from session_part where session_id = ?")
        newest = max(newest or 0, part or 0)
        after = json.dumps([count, end, newest, *one(older, newest)])
        if not last:
            return None, after
        count, end, newest, parts = json.loads(last)
        still, = one(f"select count(*) from {ours} and time_created <= ?", end)
        if not count or still != count or one(older, newest)[0] > parts:  # one was taken back, or the clock was
            return None, after
        first, = one(f"select min(time_created) from {ours} and time_updated >= ?", newest)
        part, = one("select min(m.time_created) from session_part p join session_message m on m.id = p.message_id where "
                    "p.session_id = ? and p.time_updated >= ?", newest)
        oldest = min(end, first or end, part or end) / 1000
        return datetime.fromtimestamp(oldest).isoformat(timespec="seconds"), after


def read(sid, item, last):
    """(from when on the index is replaced, or None for all; its new pieces; where to go on next time).
    `last` is the third value of the call before. A piece: (ref, n, who, at, head, text, what stands beside it)."""
    engine = item["engine"]
    try:
        since, last = _since(engine, sid, last) if hasattr(engine, "database") else (None, None)
        said, quoted = engine.messages(sid, since), Quoted(engine, lambda: item["typed"](WEEK if since else EVER))
        theirs = {m["id"]: quoted.mark(mask(m["text"]), sid, m["at"]) for m in said if m["who"] == "owner"}
        answers = {of: [(question, quoted.mark(mask(answer), sid, at), header) for question, answer, header, at in some]
                   for of, some in _answers(engine, sid, since).items()}
    except (common.Refused, sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise Unread(f"{type(e).__name__}: {e}")
    out = []
    for m in said:
        texts = [(m["who"], theirs.get(m["id"]) or mask(m["text"]), ""), *(half for pair in answers.get(m["id"], []) for half in _asked(*pair))]
        parts = [(who, piece, beside) for who, text, beside in texts for piece in pieces(text)]
        out += [(m["id"], n, who, m["at"], "", piece, beside) for n, (who, piece, beside) in enumerate(parts)]
    return since, out, last
