"""A file in the main folder, or in the hidden one with the docs, that was changed and that nobody commits: a write that landed beside its
job, seen by no one.

Told after `SETTLE_S`, and as a new case only after it changed: when another chat wrote it as soon as that change has settled, else at most
once in `AGAIN_S`, so that whoever goes on writing there does not hear of each pause, nor do two that write in turn. The finding keeps in
`heard` when each of them was named last."""
import contextlib
import hashlib
import json
import re
from pathlib import Path

import common
from branch import state
from tick import facts
from watch.eyes import Unknown
from watch.machine import mtime

SETTLE_S = 10 * 60
AT_WORK_S = 3600  # whoever wrote it and is still at work will commit it; after so long it is told all the same
AGAIN_S = 6 * 3600
GIT_S = 20
MOST = 5  # files named one by one; the rest is a number
HIDDEN = f"{common.HIDDEN[1:]}-changed-"  # so begins the key of a file there
OWN = (".playwright-mcp/",)  # a browser tool's own
WRITES = ("edit", "write", "patch", "multiedit")


def changed(w):
    return _changed(w, common.main_checkout(), "changed-", "the main folder")


def changed_hidden(w):
    """The same in the hidden folder, a repository of its own. A check for itself: git at work in the one says nothing of the other."""
    top = common.home()
    return [] if top == common.main_checkout() else _changed(w, top, HIDDEN, f"the folder {common.HIDDEN}")


def _changed(w, top, word, where):
    if busy := "a merge of the kit runs" if common.locked("merge") else "`kit plan` runs" if common.locked("plan") else _git_at_work(top):
        raise Unknown(f"{busy}, so nobody knows whose its changed files are")
    here = [x for x in w.b if x["tree"] and x["state"] not in ("merged", "closed") and Path(x["tree"]).resolve() == top]
    out, rest = [], []
    for path in sorted(_paths(top), key=lambda p: f"{word}{_short(p)}" not in w.was):  # a new one does not push out one that was told
        if any(state.overlap([path], [x], (x["batch"] or {}).get("of")) for x in here):  # a job that works in this folder itself
            continue
        at = mtime(top / path)
        key = f"{word}{_short(path)}"
        told = w.was.get(key)
        seen = w.first(key, f"{at}-{(top / path).stat().st_size}" if at else "gone", at or None)
        settled = w.now - seen["at"] >= SETTLE_S
        if not told and not settled:
            continue
        if len(out) == MOST:
            rest.append(path)
            continue
        if settled and "who" not in seen:  # not before: whoever writes it may write once more
            seen["who"] = _writer(w, top / path, seen["at"])
        chat = w.b.sessions.get(who := seen.get("who"))
        due = settled and not (chat and chat["busy"] and w.now - seen["at"] < AT_WORK_S)
        if not told and not due:
            continue
        mark, heard = _short(seen["mark"]), told.get("heard", {"": told["since"]}) if told else {}
        last = heard.get(who, 0) if who else max(heard.values(), default=0)  # a writer nobody knows counts as the last one
        if due and (not told or mark != told["mark"] and w.now - last >= AGAIN_S):
            case = {"mark": mark, "heard": {**heard, who or "": w.now}}
        else:
            case = {"mark": told["mark"], "heard": heard}
        out.append({"key": key, "since": seen["at"], **case, "tell": True,
                    "what": f"{facts.plain(path)} was {'changed' if at else 'deleted'} in {where} at {w.clock(seen['at'])}, and nobody commits it"
                            + (f'. The {chat["role"]} "{chat["title"]}" wrote it' if chat else "")
                            + ". Ask whoever wrote it to commit it or move it to its job; discard nothing"})
    if rest:
        seen, names = w.first(f"{word}more"), {_short(x) for x in rest}
        if names - {*seen.get("known", ())} and w.now - seen.get("told", 0) >= AGAIN_S:  # one more came to them
            seen.update(known=sorted(names), told=w.now)
        out.append({"key": f"{word}more", "since": seen["at"], "mark": str(int(seen["told"])), "tell": True,
                    "what": f"{len(rest)} more files are changed in {where}, and nobody commits them: git -C {top.as_posix()} status"})
    return out


def _git_at_work(top):
    """What of a merge or a commit lies there, or "". It stays when git was killed, and then every merge waits for it."""
    said = _git(top, "rev-parse", "--git-path", "index.lock", "--git-path", "MERGE_HEAD", "--git-path", "rebase-merge")
    left = next((x for x in said.splitlines() if (top / x).exists()), None)
    return f"git is at work there or broke off, for {(top / left).as_posix()} is there" if left else ""


def _paths(top):
    """Its changed and its new files, a renamed one by its new name."""
    out, parts = [], _git(top, "status", "--porcelain", "-z", "--untracked-files=all").split("\0")
    while parts:
        entry = parts.pop(0)
        if entry[:1] in ("R", "C") and parts:
            parts.pop(0)
        if len(entry) > 3 and not entry[3:].startswith(OWN):
            out.append(entry[3:])
    return sorted(out)


def _git(top, *args):
    """`--no-optional-locks`: a look must not stand in the way of a commit."""
    done = common.run(["git", "--no-optional-locks", *args], GIT_S, cwd=top)
    if done.returncode:
        raise RuntimeError(f"git {args[0]}: {done.stderr.strip()}")
    return done.stdout


def _writer(w, path, at):
    """The chat whose edit left `path` as it stands, or None. A write by a shell command names no file."""
    found, marks = [], ", ".join("?" * len(WRITES))
    if not hasattr(w.b.engine, "database"):
        return None
    with contextlib.suppress(Exception), w.b.engine.database() as db:  # closed, or it keeps its chats in another form: no name then
        for sid in w.b.sessions:
            for done, given in db.execute(
                    "select time_updated, json_extract(data, '$.state.input') from session_part where session_id = ? and type = 'tool' and "
                    f"time_updated between ? and ? and json_extract(data, '$.name') in ({marks})", (sid, (at - 5) * 1000, (at + 120) * 1000, *WRITES)):
                given = json.loads(given or "{}")
                name = given.get("path") or given.get("filePath")
                if name and f"/{_slashes(path)}".endswith("/" + _slashes(name).lstrip("/")):
                    found.append((done, sid))
    return max(found, default=(0, None))[1]


def _slashes(path):
    return re.sub(r"/+(\./)*", "/", str(path).replace("\\", "/").casefold()).removeprefix("./")


def _short(text):
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:8]
