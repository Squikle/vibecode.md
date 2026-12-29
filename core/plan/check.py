"""`kit plan check`: what in the plan does not hold. It changes nothing."""
import collections
import re
import time

import common
from plan import decisions, docs, names, word
from plan.book import RAW, WAITS, Backlog
from plan.table import TICK, Tables

DAYS = 7  # a wish without a plan for a week: somebody plans it, joins it to another one, or offers the owner to drop it


def check(top, days=DAYS, now=None):
    """([what is wrong], [what is worth a look])"""
    book = Backlog(top).need()
    twice = lambda kind, some: [f"{kind} {x} stands {n} times" for x, n in collections.Counter(some).items() if x is not None and n > 1]
    wrong = twice("row", [x and f"`{x}`" for x in book.ids]) + twice("the number", [x.number for x in book.rows])
    wrong += [f"line {x.n + 1} has no name in backticks: {x.get('batch')[:60]}" for x in book.rows if not x.id]
    wrong += [f"line {n} looks like a row and stands in no table, as below a blank line: {book.table.lines[n - 1].strip()[:60]}" for n in book.table.stray]
    wrong += word.faults(book)
    wrong += [f"`{x.id}`: its spec {docs.short(at, top)} is not there" for x in book.rows if (at := book.spec(x)) and not at.is_file()]
    wrong += names.faults([(x.number, x.id) for x in book.rows])
    wrong += decisions.twice(top) + decisions.by_hand(top)
    look = [f"`{name}` has no plan since {since} or longer: plan it, join it to another row, or offer the owner to drop it" for since, name in unplanned(book, days, now)]
    look += [f"`{x.id}` waits for `{other}`, which is built: take it out of that cell"
             for x in book.rows if not x.get(*WAITS).lower().startswith("nothing")
             for other in TICK.findall(x.get(*WAITS))
             if re.fullmatch(r"[\w.-]+", other) and docs.where("specs", "done", f"{other}.md", top=top).is_file()]
    return wrong, look


def _raw(text):
    """{name: line} of the rows that nobody planned yet."""
    table = Tables(text, "batch", "status")
    return {found[0]: x.line.rstrip("\r\n") for x in table.rows if x.get("status").lower().startswith(RAW) and (found := TICK.findall(x.get("batch")))}


def unplanned(book, days=DAYS, now=None):
    """[(day its line was last touched by then, name)], the oldest first: without a plan now, and `days` ago in git already.
    So a move or another wording never starts the clock anew."""
    if not book.path.is_relative_to(book.top):
        return []
    file = book.path.relative_to(book.top).as_posix()
    then = _git(book.top, "rev-list", "-1", "--first-parent", f"--before=@{int((now or time.time()) - days * 86400)}", "HEAD", "--", file).strip()
    old = _raw(_git(book.top, "show", f"{then}:{file}")) if then else {}
    old = {name: line for name, line in old.items() if name in _raw(book.raw)}
    if not old:
        return []
    since = _touched(book.top, then, file)
    return sorted((time.strftime("%Y-%m-%d", time.localtime(since.get(line, 0))), name) for name, line in old.items())


def _touched(top, rev, file, depth=3):
    """{line: when it was last written}. A move keeps its time; so does a file that was deleted and brought back whole."""
    out, first, sha, when, before = {}, {}, "", 0, False
    for line in _git(top, "blame", "--line-porcelain", "-M", rev, "--", file).split("\n"):
        if re.match(r"[0-9a-f]{40} \d+ \d+", line):
            sha, before = line[:40], False
        elif line.startswith("author-time "):
            when = int(line.split()[1])
        elif line.startswith("previous "):
            before = True
        elif line.startswith("\t"):
            text = line[1:].rstrip("\r")
            out[text] = when
            if not before:  # this commit brought the whole file
                first.setdefault(sha, []).append(text)
    for born, texts in first.items() if depth else ():
        if gone := _git(top, "log", "-1", "--diff-filter=D", "--format=%H", born, "--", file).strip():
            old = _touched(top, gone + "^", file, depth - 1)
            out.update({x: min(out[x], old[x]) for x in texts if x in old})
    return out


def _git(top, *args):
    return docs.git(top, *args).stdout
