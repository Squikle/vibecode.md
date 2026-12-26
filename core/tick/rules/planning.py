"""A role that was started for a file, and ended without it, is not forgotten: whoever started it hears of it once.

The guard writes each such start down (`roles/start.py`). Here the session that it began is found again, by its parent, its title
and the time. A chat with a planning role that the owner opened has nobody who waits for it: when it stands still and
its file is there, the coordinator hears that."""
import hashlib
import re

import common
from roles import start
from tick import facts

RULE = "planning"
STILL_S = 2 * 60
LIMIT_S = 6 * 3600  # a session that stands at a used-up limit goes on once there is a new one
LIMIT = re.compile(r"^(?!.*(context|too long|output token limit)).*(limit|quota|overloaded|too many requests|\b429\b)", re.I | re.S)  # one that passes
OWN = ("product", "architect", "designer")
SLACK_S = 2  # a file's time and the clock of the record


def look(batches, engine, now):
    if batches.away or batches.gap:  # after a sleep of the machine everyone looks idle
        return []
    out = []
    for row, child in _rows(batches, engine, now):
        if child is None or _at_work(batches, child, now):
            continue
        have = _changed(row["result"])
        if have and have >= facts.seconds(row["at"]) - SLACK_S:
            _settle(row, "handed in")
            continue
        why = child["failed"]
        how = f"broke off: {why}" if why else "was stopped" if child["stopped"] else "ended"
        what = f"`{row['role']}` \"{row['title']}\" {how}, and {row['result']} {'is older than its start' if have else 'is not there'}"
        text = f"{what}. Look at what it said last, then let it go on (`subagent` with `sessionID` {child['id']}) or do without it, and say so where it was asked for"
        out.append({"key": f"{RULE}:{row['path'].stem}:{int(facts.seconds(row['at']))}", "what": what,
                    "act": ("send", row["by"], text) if facts.there(batches, row["by"]) else ("tell", text)})
    return out + _own(batches, now)


def open(batches):
    """What is under way, for the owner's page: [{"role", "title", "by_role", "at", "result", "at_work", "alone": why it began without their ask, or ""}]."""
    return [{**{key: row.get(key) for key in ("role", "title", "by_role", "at", "result")}, "at_work": bool(child) and _at_work(batches, child, batches.now),
             "alone": row["asked"][len(start.ALONE):] if str(row.get("asked")).startswith(start.ALONE) else ""}
            for row, child in _rows(batches, batches.engine, batches.now)]


def _rows(b, engine, now):
    """[(a start that has no end yet, its session or None)]. A start whose session is found nowhere never began: whoever
    called heard that from the call itself."""
    rows = [x for x in start.started() if not x.get("ended")]
    sessions = b.sessions
    if lost := [x for x in rows if not _child(x, sessions) and now - facts.seconds(x["at"]) > STILL_S]:  # asleep for days: ask further back
        hours = (now - min(facts.seconds(x["at"]) for x in lost)) / 3600 + 1
        sessions = {**{s["id"]: s for s in engine.sessions(hours)}, **sessions}
    out = []
    for x in rows:
        child = _child(x, sessions)
        if not child and x in lost:
            _settle(x, "never began")
        else:
            out.append((x, child))
    return out


def _child(row, sessions):
    began = facts.seconds(row.get("began", row["at"]))
    mine = [s for s in sessions.values() if (s["parent"], s["role"], s["title"]) == (row["by"], row["role"], row["title"])]
    return min(mine, key=lambda s: abs(facts.seconds(s["began"]) - began), default=None)


def _at_work(b, session, now, depth=0):
    """It, or a session it started and waits for. Who stands at a used-up limit goes on by itself, so that counts too."""
    if session["failed"] and LIMIT.search(session["failed"]) and now - facts.seconds(session["last"]) < LIMIT_S:
        return True
    if session["busy"] or session["waits"] or not session["idle_since"] or now - facts.seconds(session["idle_since"]) < STILL_S:
        return True
    return depth < 5 and any(_at_work(b, s, now, depth + 1) for s in b.sessions.values() if s["parent"] == session["id"])


def _changed(result):
    """When this file, or the newest one in this folder, was written; None: there is none."""
    at = common.work().parent / result
    files = [x for x in at.rglob("*") if x.is_file()] if at.is_dir() else [at] if at.is_file() else []
    return max((x.stat().st_mtime for x in files), default=None)


def _settle(row, how):
    """Not when its session was given another message since the look: then the file is owed anew."""
    with common.lock("started"):
        now = common.read(row["path"])
        if now and now["at"] == row["at"]:
            common.write(row["path"], {**now, "ended": how})


def _own(b, now):
    """A file belongs to the chat that was last begun before it was written; one that a started role owes is no news."""
    top, owed = common.work().parent, {x["result"] for x in start.started()}
    chats = [s for s in b.sessions.values() if not s["parent"] and not s["ours"] and b.roles.get(s["role"], {}).get("kind_of", s["role"]) in OWN]
    out = []
    for path in {at for s in chats for pattern in _files(b.roles[s["role"]].get("gives", "")) for at in top.glob(pattern)}:
        name, wrote = path.relative_to(top).as_posix(), path.stat().st_mtime
        fits = [s for s in chats if any(path.match(x) for x in _files(b.roles[s["role"]].get("gives", "")))
                and facts.seconds(s["began"]) <= wrote <= facts.seconds(s["last"]) + STILL_S]
        if name in owed or not fits or _at_work(b, chat := max(fits, key=lambda s: s["began"]), now):
            continue
        text = f"The owner's own chat with `{chat['role']}`, \"{chat['title']}\", wrote {name}: read it, and plan what follows from it"
        out.append({"key": f"{RULE}:{chat['id']}:{hashlib.sha256(name.encode()).hexdigest()[:8]}", "what": text, "act": ("tell", text)})
    return sorted(out, key=lambda x: x["key"])


def _files(gives):
    """The patterns of what a role hands in: `.work/plan/<pass>/pass.md` is `.work/plan/*/pass.md`. A bare name stands beside the
    one before it."""
    out = []
    for x in re.findall(r"`([^`]+)`", gives):
        if x.startswith(".work/"):
            out.append(re.sub(r"<[^>]+>", "*", x))
        elif out and re.fullmatch(r"[\w.-]+\.\w+", x):
            out.append(out[-1].rsplit("/", 1)[0] + "/" + x)
    return [x for x in out if not x.endswith("/")]
