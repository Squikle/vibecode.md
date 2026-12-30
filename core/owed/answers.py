"""The coordinator's long answers are checked by an agent of its own, and that check starts by itself: ten that nobody has checked make it due.

`.kit/answers-check.md` is the order for the checker, and the switch: without that file nothing is counted and nothing starts. How far it was
checked is read from the checker's own last answer, where no other agent can write: `- <mark>: ok`, or `- <mark>: <the find>`."""
import contextlib
import re
from datetime import datetime, timedelta

import common
from engine import said as quotes
from find import mask
from owed import book, start
from roles import goal
from tick import facts

DUE, MOST = 10, 40  # so many unchecked answers start a check; so many go into one
LONG = 400  # characters
NOT_ONE = ("<", "The watch found", "What the agents waste")  # so begins what a program wrote
LIMIT_S = 60 * 60  # a check takes no longer; and one that is due that long and did not start is told
AGAIN_S = 2 * 60  # after so long with no chat of its name the start is tried once more
REST_S, EMPTY_RUNS = 2 * 3600, 2  # after so many checks in a row that checked nothing, one try in this time
KEPT_DAYS = 14
FIRST_LINE = 200  # characters of a report's first line that go into the coordinator's chat
BACK_DAYS = 2  # so far back is looked for the answer before the first one of a list
ROLE, FIRST = "auditor", ".work/audit/coordinator-standing.md"
MARK = re.compile(r"(?m)^[ \t]*[-*][ \t]+`?([\w-]+)`?[ \t]*:[ \t]*(.*)$")
FROM = re.compile(r"(?m)^\W*from:\s*(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d(?::\d\d)?)")


def look(w):
    """[the finding `owed-check`], or []: the check is due for an hour and did not start."""
    order = common.home() / ".kit" / "answers-check.md"
    text = common.read(order)
    if text is None:
        return []
    if w.b.away:  # the chats cannot be read; what was due stays so
        due = w.old.get("owed-check")
        return _late(w, due["mark"], w.b.away) if due else []
    try:
        due, why = _run(w, text)
    except common.Refused as e:
        due, why = (w.old.get("owed-check") or {}).get("mark") or "?", e.why
    return _late(w, due, why) if due else []


def _late(w, many, why):
    from watch.eyes import stood
    one = w.seen["owed-check"] = {**(w.old.get("owed-check") or {"at": w.now}), "mark": many}
    if stood(one["at"], w.now, w.awake) < LIMIT_S:
        return []
    return [{"key": "owed-check", "since": one["at"], "mark": "-", "tell": False,
             "what": f"The check of the coordinator's answers is due since {w.clock(one['at'])} {f'with {many} answers ' * (many != '?')}and did not start: {why}"}]


def _run(w, order):
    """(how many answers wait for a check that did not start, or None; why)"""
    checks, begun = book.read().get("checks"), FROM.search(order)
    if not checks:
        if not begun:
            return "?", "the order file has no line `from: <time>`, so nobody knows where to begin"
        checks = {"upto": f"{begun[1]}T{begun[2]}" + ":00" * (len(begun[2]) == 5), "left": [], "runs": []}
    last = checks["runs"][-1] if checks["runs"] else None
    if last and not last["ended"]:
        chat = w.b.sessions.get(w.b.engine.session_id(ROLE, _name(last["n"])))
        if not last.get("began"):
            if chat:  # the program was cut off right behind the start
                _change(last["n"], began=last["at"])
                return None, ""
            why = _begin(w, order, last) if w.now - facts.seconds(last["at"]) >= AGAIN_S else last.get("why") or "it begins just now"
            return (len(last["marks"]), why) if why else (None, "")
        if not _over(w, last, chat):
            return None, ""
        checks = _end(w, checks, last)
    _report(w, checks)
    found, slow, short = _unchecked(w, checks)
    if len(found) < DUE:
        return None, ""
    ended = checks["runs"][-EMPTY_RUNS:]
    if len(ended) == EMPTY_RUNS and not any(x["checked"] for x in ended) and w.now - facts.seconds(ended[-1]["at"]) < REST_S:
        return len(found), f"the last {EMPTY_RUNS} checks ended with no result"
    if why := start.held(w.now):
        return len(found), why
    listed = _listed(w, found)
    run = {"n": _next(checks), "at": facts.iso(w.now), "to": max(checks["upto"], listed[-1]["at"]), "marks": [[x["mark"], x["at"]] for x in listed], "ended": None}
    common.write(_folder() / f"{run['n']}-list.md", _list(listed))
    left = [x for x in checks["left"] if x[0] not in short]  # what is still being written comes into it: `upto` goes past its time
    left += [x for x in slow if x[1] <= run["to"] and x not in left]
    _keep({**checks, "left": left, "runs": [*checks["runs"], run]})  # before the chat begins: cut off here, the next look goes on with it
    why = _begin(w, order, run)
    return (len(found), why) if why else (None, "")


def _name(n):
    return f"answers-{n}"


def _folder():
    return common.work() / "audit" / "answers"


def _next(checks):
    """A number that no list and no run had: its chat is named by it."""
    return 1 + max([0, *(x["n"] for x in checks["runs"]), *(int(x.name.split("-")[0]) for x in _folder().glob("*-list.md") if x.name.split("-")[0].isdigit())])


def _keep(checks):
    edge = (datetime.now() - timedelta(days=KEPT_DAYS)).isoformat()
    with book.change() as have:
        have["checks"] = {**checks, "left": [x for x in checks["left"] if x[1] >= edge], "runs": [x for x in checks["runs"] if x["at"] >= edge or x is checks["runs"][-1]]}


def _change(n, **what):
    with book.change() as have:
        next(x for x in have["checks"]["runs"] if x["n"] == n).update(what)


# --- the answers

def _chats(w, since):
    """The chats that the owner has with the coordinator, also closed ones: a new one takes nothing from the old."""
    names = [name for name, role in w.b.roles.items() if role.get("default")]
    hours = (w.now - facts.seconds(since)) / 3600 + 1
    every = w.b.sessions.values() if hours <= 24 else w.b.engine.sessions(hours)
    return [s for s in every if s["role"] in names and not s["ours"] and not s["parent"] and s["updated"] >= since]


def _long(m):
    return m["who"] == "agent" and len(m["text"]) > LONG and "**" in m["text"] and not m["text"].lstrip().startswith(NOT_ONE)


def _mark(m):
    return m["id"][-8:]


def _unchecked(w, checks):
    """([{"mark", "at", "sid"}] of all long answers that nobody has checked, the oldest first; [mark, at] of each that may still be half
    written; the marks that were such and ended up as no long answer)"""
    left = {mark for mark, _ in checks["left"]}
    since = min([checks["upto"], *(at for _, at in checks["left"])])
    out, slow, short = [], [], set()
    for s in _chats(w, since):
        said = w.b.engine.messages(s["id"], since)
        if s["busy"] and said and said[-1]["who"] == "agent":
            last = said.pop()
            slow += [[_mark(last), last["at"]]] if last["at"] > checks["upto"] else []
        short |= {_mark(m) for m in said if _mark(m) in left and not _long(m)}
        out += [{"mark": _mark(m), "at": m["at"], "sid": s["id"]} for m in said if _long(m) and (m["at"] > checks["upto"] or _mark(m) in left)]
    return sorted(out, key=lambda x: x["at"]), slow, short


def _listed(w, found):
    """Those for one check, each with its text and the owner's messages between the answer before it and itself."""
    some = found[:MOST]
    while len(some) < len(found) and found[len(some)]["at"] == some[-1]["at"]:  # `upto` is a second: none of it may stay behind
        some.append(found[len(some)])
    since = (datetime.fromisoformat(some[0]["at"]) - timedelta(days=BACK_DAYS)).isoformat(timespec="seconds")
    out, quoted = {}, quotes.Quoted(w.b.engine)
    for sid in {x["sid"] for x in some}:
        theirs = []
        for m in w.b.engine.messages(sid, since):
            if m["who"] == "owner":
                theirs.append({**m, "text": quoted.mark(m["text"], sid, m["at"])})
            elif _long(m):
                out[sid, _mark(m)] = m["text"], theirs
                theirs = []
    return [{**x, "text": out[x["sid"], x["mark"]][0], "theirs": out[x["sid"], x["mark"]][1]} for x in some]


def _list(listed):
    out = [f"# {len(listed)} answers of the coordinator that nobody has checked", "", "Each with its mark, whole; before it what the owner wrote since the answer before. Behind `> ` stands what was written, also where it looks like a heading of this list."]
    for x in listed:
        for m in x["theirs"]:
            out += ["", f"## The owner, {_at(m['at'])}", "", _set_in(m["text"])]
        out += ["", f"## Answer {x['mark']}, {_at(x['at'])}", "", _set_in(x["text"])]
    return "\n".join(out) + "\n"


def _set_in(text):
    return "\n".join(f"> {x}".rstrip() for x in mask.mask(text, line=False).splitlines())


def _at(iso):
    return f"{iso[5:10]} {iso[11:16]}"


# --- one run

def _begin(w, order, run):
    """Starts its chat. "" or why it did not."""
    here, n = _folder(), run["n"]
    before = next((x for k in range(n - 1, 0, -1) if (x := here / f"{k}.md").is_file()), common.home() / FIRST)
    text = (f"{order.strip()}\n\nThe list: {here / f'{n}-list.md'}\nThe last report: {before if before.is_file() else 'there is none yet'}\n"
            f"Your report goes into: {here / f'{n}.md'}")
    why = start.held(w.now)
    if not why:
        try:
            start.begin(ROLE, _name(n), goal.on(text))
        except common.Refused as e:
            why = e.why
    _change(n, **({"why": why} if why else {"began": facts.iso(w.now), "why": ""}))
    return why


def _over(w, run, chat):
    """Did it end, with all that it started, or its time?"""
    from tick.rules import planning
    return w.now - facts.seconds(run["began"]) >= LIMIT_S or bool(chat) and not planning._at_work(w.b, chat, w.now)


def _end(w, checks, run):
    """What its last answer names is checked; the rest goes into the next list. Its chat is closed: what comes later does not count."""
    sid = w.b.engine.session_id(ROLE, _name(run["n"]))
    marks = {mark for mark, _ in run["marks"]}  # a short word behind the full answer, such as one to another agent, does not void it
    said = next((m["text"] for m in reversed(w.b.engine.messages(sid)) if m["who"] == "agent" and any(mark in marks for mark, _ in MARK.findall(m["text"]))), "")
    named = {}
    for mark, what in MARK.findall(said):
        named.setdefault(mark, []).append(what.strip("*`_ \t"))
    seen = {mark: what for mark, what in named.items() if all(x and not x.startswith("<") and not x.casefold().startswith("not checked") for x in what)}
    done, listed = [x for x in run["marks"] if x[0] in seen], [x[0] for x in run["marks"]]
    finds = sum(any(y.rstrip(".").casefold() != "ok" for y in seen[mark]) for mark, _ in done)
    ended = {**run, "ended": facts.iso(w.now), "checked": len(done), "finds": finds, "of": len(listed)}
    left = [x for x in checks["left"] if x[0] not in listed] + [x for x in run["marks"] if x[0] not in seen]
    checks = {**checks, "upto": run["to"], "left": sorted(left, key=lambda x: x[1]), "runs": [*checks["runs"][:-1], ended]}
    _keep(checks)
    book.event("answers", run=run["n"], of=len(listed), checked=len(done), finds=finds)
    with contextlib.suppress(common.Refused):
        w.b.engine.close(sid)
    return checks


def _report(w, checks):
    """The coordinator hears of an ended check once, by a message that wakes it."""
    last = checks["runs"][-1] if checks["runs"] else None
    if not last or not last["ended"] or last.get("told") or not (sid := facts.coordinator(w.b)):
        return
    page = _folder() / f"{last['n']}.md"
    first = next((x.strip("# ") for x in (common.read(page) or "").splitlines() if x.strip()), "")
    first = mask.mask(first, line=False)[:FIRST_LINE]
    text = (f"The check of your answers to the owner ended by itself: {last['checked']} of {last['of']} were checked, {last['finds']} with a find. "
            + (f"The report: {page}. Its first line: \"{first}\"" if first else f"It wrote no report ({page})") + ". What it did not check stands in the next list.")
    if w.b.engine.send(sid, text, f"answers-checked:{last['n']}", later=w.b.engine.holds(sid), by="answers"):
        last["told"] = True
        _change(last["n"], told=True)
