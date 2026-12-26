"""The project's chats and what their requests used, from the coding tool's database. Read-only."""
import bisect
import collections
import contextlib
import json
import os
import re
import sqlite3
import time
from pathlib import Path

import common
from tally.prices import KINDS

CHANGED = "tell your agent this line and the version of the coding tool"
CHILD = ("subagent", "task")  # the tools that start a chat
START = r"(?:(?<![A-Za-z])[A-Za-z]:[\\/]|(?<![\w:/.~])/(?!/))"
ABSOLUTE = re.compile("|".join((rf'(?<="){START}[^"\n;|&<>]+', rf"(?<='){START}[^'\n;|&<>]+", rf"{START}[^\s\"'`;|&<>()*?$,{{}}\[\]]+")))  # a path in a command
UNIT = {"m": 60, "h": 3600, "d": 86400}
Request = collections.namedtuple("Request", "sid at seq step model tokens paid")  # `tokens` None: cut off, or still running


def moment(text, now):
    """`3d`, `12h`, `90m` before now, or a date `2026-12-01`, `2026-12-01T10:30`: in ms."""
    if m := re.fullmatch(r"(\d+(?:\.\d+)?)([mhd])", text):
        return int((now - float(m[1]) * UNIT[m[2]]) * 1000)
    with contextlib.suppress(ValueError, OSError, OverflowError):
        return int(time.mktime(time.strptime(*((text, "%Y-%m-%d") if len(text) < 11 else (text.replace(" ", "T"), "%Y-%m-%dT%H:%M"))))) * 1000
    common.refuse(f"{text!r} is no time", "3d, 12h, 90m, 2026-12-01 or 2026-12-01T10:30", 2)


@contextlib.contextmanager
def database():
    """The coding tool's, read-only. One that is built otherwise than the kit knows it is a refusal, no crash."""
    if not hasattr(engine := common.engine(), "database"):
        common.refuse("this coding tool keeps no record of what a chat cost", "`engine` in .kit/kit.json: only `opencode` has one")
    try:
        with engine.database() as db:
            yield db
    except sqlite3.Error as e:
        busy = "locked" in str(e) or "busy" in str(e)
        common.refuse(f"the coding tool's database cannot be read: {e}", "another program holds it: try again in a minute" if busy else CHANGED)


def chats(db, since, until=2 ** 62):
    """{id: chat} of this project's chats that began before `until` and changed after `since`."""
    rows = {r["id"]: r for r in db.execute("select id, time_created, time_updated from session_v2 where time_updated >= ? and "
                                           "time_created < ?", (since, until))}
    return {c["id"]: {**c, "role": c["role"] or "none", "title": c["title"] or "", "created": rows[c["id"]]["time_created"]}
            for c in common.engine().chats(db)[0] if c["id"] in rows}


def requests(db, since=0, until=2 ** 62, sid=None, after=-1):
    """Each request to a model, a compaction too, of all chats or of one, there from the message number `after` on."""
    where, more = ("session_id = ? and seq > ? and ", (sid, after)) if sid else ("", ())
    for r in db.execute("select session_id, time_created, seq, type, json_extract(data, '$.model.providerID') || '/' || "
                        "json_extract(data, '$.model.id') model, json_extract(data, '$.tokens') tokens, json_extract(data, '$.cost') "
                        f"paid from session_message where {where}type in ('assistant', 'compaction') and time_created >= ? and "
                        f"time_created < ?{' order by seq' * bool(sid)}", (*more, since, until)):
        yield Request(r["session_id"], r["time_created"], r["seq"], r["type"] == "assistant", r["model"] or "no model", _count(r["tokens"]), r["paid"] or 0)


def _count(text):
    """The four numbers of a request, or None: it has none, or not by the names that the kit knows."""
    try:
        t = json.loads(text or "null") or {}
        cache = t.get("cache") or {}
        return tuple(0 + (n or 0) for n in (t["input"], t["output"] + (t.get("reasoning") or 0), cache.get("read"), cache.get("write")))
    except KeyError:
        return None
    except (TypeError, AttributeError):
        common.refuse(f"the coding tool's database holds a token count that is none: {str(text)[:80]}", CHANGED)


class Sum:
    """What some requests used. `usd` leaves out the `missing` ones: `unpriced`, {model: how many}, and `untold`, without tokens."""

    def __init__(self):
        self.steps = self.shrinks = self.untold = 0
        self.tokens, self.parts, self.unpriced = [0] * 4, [0.0] * 4, collections.Counter()

    def add(self, r, prices):
        self.steps += r.step
        self.shrinks += not r.step
        if r.tokens is None:
            self.untold += 1
            return 0
        self.tokens = [a + b for a, b in zip(self.tokens, r.tokens)]
        cost = prices.cost(r.model, r.at, r.tokens, r.paid)
        if cost is None:
            self.unpriced[r.model] += 1
            return 0
        self.parts = [a + b for a, b in zip(self.parts, cost)]
        return sum(cost)

    def __iadd__(self, other):
        for key in ("steps", "shrinks", "untold"):
            setattr(self, key, getattr(self, key) + getattr(other, key))
        self.tokens, self.parts = ([a + b for a, b in zip(getattr(self, k), getattr(other, k))] for k in ("tokens", "parts"))
        self.unpriced += other.unpriced
        return self

    @property
    def usd(self):
        return sum(self.parts)

    @property
    def missing(self):
        return self.untold + sum(self.unpriced.values())

    def __getitem__(self, kind):
        return self.tokens[KINDS.index(kind)]


def total(sums):
    out = Sum()
    for one in sums:
        out += one
    return out


def spend(db, ids, prices, since=0, until=2 ** 62, key=lambda r: r.sid, only=lambda r: True):
    """{key: Sum} of the requests of the chats `ids`."""
    out = collections.defaultdict(Sum)
    for r in requests(db, since, until):
        if r.sid in ids and only(r):
            out[key(r)].add(r, prices)
    return out


# Words

def money(one, n=2, per=None):
    """The one word for money: with what is missing from it. `per`: for each of so many."""
    if per == 0:
        return "-"
    lost = f", {one.missing} missing" if one.missing and per is None else ""
    return f"unknown{lost}" if one.missing and not one.usd else f"{'>= ' * bool(one.missing)}${one.usd / (per or 1):,.{n}f}{lost}"


def placed(db, there, until=2 ** 62):
    """A function: for which project a request was, `own`, `other` or `unclear`. By the folders that the chat's tool calls name: a
    request belongs where the last call before it was, the first ones where the first call was. `unclear`: one command names two
    projects, or no call has named any yet. A `.work/` says nothing. It reads each call since the chat began: seconds, not for `live`."""
    main, known, said = common.home(), {}, {}
    for sid, c in there.items():
        at, where = said[sid] = [], []
        for ms, given, command in db.execute(
                "select time_created, json_extract(data, '$.state.input.path', '$.state.input.filePath', '$.state.input.workdir'), "
                "json_extract(data, '$.state.input.command') from session_part where session_id = ? and type = 'tool' and "
                "time_created < ? order by time_created", (sid, until)):
            paths = [Path(os.path.normpath(os.path.join(c["folder"], x)))
                     for x in (*json.loads(given), *ABSOLUTE.findall(str(command or ""))) if isinstance(x, str)]
            some = {_whose(x, main, known) for x in paths if ".work" not in x.parts and x.drive[:2] != "\\\\"} - {None}
            if some or not at:
                at.append(ms)
                where.append(some.pop() if len(some) == 1 else "unclear")
    return lambda r: said[r.sid][1][max(bisect.bisect_right(said[r.sid][0], r.at) - 1, 0)] if said[r.sid][0] else "unclear"


def _whose(path, main, known):
    """`own`, `other`, or None: the repository above a path, of a removed lane the one beside its `<project>-wt`."""
    if path not in known:
        known[path] = None
        for top in (path, path.parent / path.name[:-3]) if path.name.endswith("-wt") else (path,):
            if os.path.exists(top / ".git"):
                there = common.main_tree(top)  # itself, for a lane that git has forgotten
                known[path] = "own" if there in (main, common.main_tree(common.place())) or there == top.resolve() and there.parent in common.engine().lanes() else "other"
                break
        if not known[path] and path.parent != path:
            known[path] = _whose(path.parent, main, known)
    return known[path]


def a_merge(part, merges, n=2):
    """(least, most, words): the money for each merge here. `part`: {`own`, `other`, `unclear`: Sum}; what is unclear makes the range."""
    if not merges:
        return None, None, "-"
    own, both = part["own"], total((part["own"], part["unclear"]))
    low, high = money(own, n, merges), money(both, n, merges)
    other = f", without {money(part['other'], n, 1)} for other projects" * bool(part["other"].usd or part["other"].missing)
    return own.usd / merges, both.usd / merges, (low if low == high else f"{low} to {high}") + other


def short(n):
    return "unknown" if n is None else f"{n / 1e6:,.1f}M" if n >= 1e6 else f"{n / 1e3:,.0f}k" if n >= 1e3 else f"{n:.0f}"


def when(ms):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ms / 1000))


def table(head, rows):
    """Markdown, its columns even, so that it reads in a terminal too."""
    rows = [[str(x).replace("|", "/").replace("\n", " ") for x in row] for row in (head, *rows)]
    wide = [max(3, *(len(row[i]) for row in rows)) for i in range(len(head))]
    lines = ["| " + " | ".join(x.ljust(w) for x, w in zip(row, wide)) + " |" for row in rows]
    return "\n".join([lines[0], "|" + "|".join("-" * (w + 2) for w in wide) + "|", *lines[1:]])


def notes(one, prices=None, gap=""):
    """What is not in the sums, by name, and which price was taken on trust. `gap`: from `unseen`."""
    out = [f"NO PRICE: {n} requests on {model}" for model, n in one.unpriced.most_common()]
    out += [f"NO TOKEN COUNT: {one.untold} requests, cut off or still running"] * bool(one.untold) + [gap] * bool(gap)
    return out + [f"PRICE ON TRUST: {', '.join(sorted(names))} {f'between {when(low)} and' if low else 'before'} {when(high)}, when the kit "
                  f"{'saw that the name had changed its model' if low else 'first looked'}" for (low, high), names in (prices.trust if prices else {}).items()]


def unseen(db, by, since, until=2 ** 62):
    """The tokens that the coding tool counted for a chat and that no message holds, of the chats that lie whole in the window."""
    off = {sid: n - sum(by[sid].tokens) for sid, n in db.execute(
        "select id, tokens_input + tokens_output + tokens_reasoning + tokens_cache_read + tokens_cache_write from session_v2 where "
        "time_created >= ? and time_updated < ?", (since, until)) if sid in by}
    lost = [n for n in off.values() if n]
    return f"NOT IN THE MESSAGES: {short(sum(map(abs, lost)))} tokens of {len(lost)} chats that began in this time (older ones are not looked at). A likely cause: about one "\
           "request for each chat that grew past three quarters of its limit" if lost else ""
