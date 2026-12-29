"""The owner's word about the order: the rows move in the same turn, and `faults` finds a row that stands against his newest word."""
import collections
import re
import time
from pathlib import Path

import common
from plan import docs, log, yes
from plan.book import WAITS, Backlog
from plan.table import TICK

STAMP = re.compile(r"\s*\((\w+) \d{4}-\d\d-\d\d\)\s*$")
OURS = "coord"  # the stamp of the coordinator's own move
FOR_THEM = re.compile(r"\W*held\b.*\bowner\b", re.I | re.S)  # `held: the owner's yes`, `held, needs owner: ...`
TIER = re.compile(r"^\s*[-*]\s+\*\*((?:Tier\s+\d+|After)\b[^*]*)\*\*")


def _unstamped(status, mine):
    """Without the stamp of a move. Any other `(<word> <date>)` at its end is somebody's text."""
    m = STAMP.search(status)
    return status[:m.start()] if m and m[1] in (mine, OURS, "owner") else status


def for_them(status, mine):
    """Is the row on hold until the owner says yes? The date of a move behind it names them too, and is none."""
    return bool(FOR_THEM.match(_unstamped(status, mine)))


def shut(ids, top=None):
    """Those of these rows that are on hold for the owner: that opens on their words alone."""
    book = Backlog(common.desk(top))
    mine = stamp(book, log.newest(book.top))
    return [x.id for x in book.rows if x.id in ids and for_them(x.get("status"), mine)]


def way(ids, top=None):
    """What a refusal offers beside asking the owner: nothing where such a row is among them."""
    return "" if shut(ids, top) else yes.OWN


def stamp(book, said):
    """The word that this table has in `(<word> <date>)` for the owner: the one that most rows with a word of theirs end with."""
    found = [m[1] for x in book.rows if x.id in said and (m := STAMP.search(x.get("status"))) and m[1] != OURS]
    return collections.Counter(found).most_common(1)[0][0] if found else "owner"


def _tiers(book):
    """{row: (place of its tier, the tier)} from a list above the table, `- **Tier 1 ...** `a`, `b``. Its first tier counts."""
    out, n = {}, 0
    for line in book.table.lines[:book.table.heads[0][0] if book.table.heads else 0]:
        if m := TIER.match(line):
            n += 1
            for row in TICK.findall(line[m.end():]):
                out.setdefault(row, (n, m[1].strip().rstrip(",:")))
    return out


def faults(book):
    """What in the table stands against the owner's words, one sentence each."""
    said, ids, out = log.newest(book.top), book.ids, []
    place = {x: i for i, x in enumerate(ids) if x}
    mine = stamp(book, said)
    marked = {x.id for x in book.rows if x.id and (m := STAMP.search(x.get("status"))) and m[1] == mine}
    out += [f"`{x}` has the owner's stamp, but no word of theirs names it" for x in sorted(marked - set(said))]
    last = {row: (kind, x.get("move")) for _, kind, x in log.lines(book.top) for row in x.get("rows", "").split(",")}
    out += [f"`{x}` has the owner's word ({move}), and the coordinator dropped it" for x, move in sorted(said.items())
            if x not in place and move != "drop" and last[x] == ("ORDER", "drop")]
    for row, move in sorted(said.items()):
        how, _, other = move.partition(":")
        if row not in place:
            continue  # done, or dropped as they said
        if how == "drop":
            out.append(f"`{row}` was dropped by the owner and is back")
        elif how == "top" and (above := [x for x in ids[:place[row]] if x not in marked]):
            out.append(f"`{row}` comes first by the owner's word, but stands under `{above[0]}`, which they did not place")
        elif how in ("after", "before") and other in place and (place[row] < place[other]) == (how == "after"):
            out.append(f"`{row}` comes {how} `{other}` by the owner's word, but stands on its other side")
        elif how == "hold" and not (status := book.rows[place[row]].get("status")).lower().startswith("held"):
            out.append(f"`{row}` is held by the owner's word, but its status is: {status}")
    tier, ranked = _tiers(book), [x if x not in marked else None for x in ids]
    for i, row in enumerate(ranked):  # a word of theirs beats the tiers
        if row in tier and (later := next((x for x in ranked[:i] if x in tier and tier[x][0] > tier[row][0]), None)):
            out.append(f"`{row}` ({tier[row][1]}) stands under `{later}` ({tier[later][1]})")
    return out


def new_faults(book, text):
    """The faults that a change would bring."""
    old = set(faults(book))
    return [x for x in faults(Backlog(book.top, text)) if x not in old]


def _same(old, new):
    """Are the last of two `log.lines` one word, said on one day? A run that was cut wrote the first."""
    bare = lambda x: (x[0][:10], x[1], {k: v for k, v in x[2].items() if k != "was"})
    return bool(old) and bare(old[-1]) == bare(new[-1])


def word(why, rows, move, anchor=None, *, status="", needs="", found=None, dry=False, top=None):
    """Moves, holds or drops rows. `move`: top, after, before, hold, drop or status. `status`: the new one, or what makes it from
    the old one. `found`: the owner's message, by `yes.need`, when it is his word; else `why` is the coordinator's. ([(old line,
    new line)], the log's line, what to say about the commit). Any row that is not there exactly once: nothing is written."""
    if not found and not why.strip():
        common.refuse("no words", "quote what the owner wrote, or say why it moves", 2)
    if again := [x for x, n in collections.Counter(rows).items() if n > 1]:
        common.refuse(f"--rows names `{again[0]}` twice, nothing changed", "name each row once", 2)
    if not rows or anchor in rows:
        common.refuse(f"`{anchor}` is one of the rows that move" if rows else "no rows", "kit plan word \"<words>\" --rows <id>[,<id>] --after <another id>", 2)
    top = common.desk(top)
    with docs.hold(top):
        book, had = Backlog(top).need(), log.lines(top)
        if move == "drop" and not set(rows) & set(book.ids) and _same(had, log.lines(text=log.entry(rows, move, why, found, top=top)[1][1])):
            return [], "", docs.finish(top)  # it was dropped, and the run was cut before its commit
        picked = [book.one(x) for x in rows]
        if anchor:
            anchor = book.one(anchor)
        full = f"{move}:{anchor.id}" if anchor else move
        theirs = log.newest(top)
        marks = stamp(book, theirs)
        for row in picked if found else ():
            yes.check(found, row, book, move, "" if for_them(row.get("status"), marks) else yes.OWN)
        if not found and move == "drop" and (placed := [x for x in rows if x in theirs]):
            common.refuse(f"the owner has spoken about `{placed[0]}` ({theirs[placed[0]]}), so only they drop it", "ask the owner; their next word counts")
        was = [_unstamped(x.get("status"), marks) for x in picked]
        today = f" ({marks if found else OURS} {time.strftime('%Y-%m-%d')})"
        goal = None if move in ("hold", "drop", "status") else anchor.col if anchor else book.table.heads[0][2]
        says = [status(old) if callable(status) else status or (f"held, needs {needs}" if needs else old if move != "hold" or old.lower().startswith("held") else "held") for old in was]
        if not found and (closed := [x for x, old, now in zip(rows, was, says) if for_them(old, marks) and (move == "drop" or not for_them(now, marks))]):
            common.refuse(f"`{closed[0]}` is on hold for the owner's yes, and that opens on their words alone; nothing changed",
                          f"ask them and name it; then kit plan word \"<their words>\" --rows {','.join(rows)} and the same move, without --by coordinator")
        new = []
        for row, old, now in zip(picked, was, says):
            there = STAMP.search(row.get("status"))
            keeps = not found and move == "status" and there and there[1] == marks  # the owner's stamp is about its place, which stays
            line = row.put("status", _unstamped(now, marks) + (there[0] if keeps else today))
            new.append(row.fit(line, goal, WAITS) if goal else line)
        text = _moved(book, picked, new, move, anchor)
        if not found and (broken := new_faults(book, text)):
            common.refuse(f"it would stand against the owner's word: {'; '.join(broken)}", "ask the owner; their next word counts")
        changes = [(row.line.rstrip("\r\n"), None if move == "drop" else line.rstrip("\r\n")) for row, line in zip(picked, new)]
        more = [("was", " | ".join(was) if move in ("hold", "drop") or needs or status else ""), ("needs", needs)]
        path, (old, logged) = log.entry(rows, full, why, found, more, top)
        new = log.lines(text=logged)
        if found and not dry:
            yes.store(found, rows)  # before the commit, for a run may be cut
        if text == book.raw and _same(had, new):
            return [], "", "" if dry else docs.finish(top)  # the very same word once more
        files = {} if _same(had, new) else {path: (old, logged)}  # else a run was cut after this line
        said = "" if dry else docs.save({**files, book.path: (book.raw, text)}, f"Order: {', '.join(rows)[:80]} {full}")
    return changes, logged.rstrip().rsplit("\n", 1)[-1], said


def _moved(book, picked, new, move, anchor):
    if move in ("hold", "status"):
        there = {row.n: line for row, line in zip(picked, new)}
        return "".join(there.get(i, x) for i, x in enumerate(book.table.lines))
    at = None if move == "drop" else book.table.heads[0][0] if move == "top" else anchor.n + (move == "after")
    return book.table.move(picked, at, [] if move == "drop" else new)
