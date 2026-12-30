"""`log/order.md`: one line for each move, only ever added to. `WORD` is the owner's, `ORDER` the coordinator's own, which never
holds against a word, `DONE` a row that left without a spec to show for it. A `WORD` points at the owner's message: its time, its
chat and its first line."""
import re
import time

import common
from engine import said as quotes
from plan import docs

LINE = re.compile(r"^(?:[-*] +)?(\d{4}-\d\d-\d\d(?: \d\d:\d\d)?) (WORD|ORDER|DONE) (.*)$")
PAIR = re.compile(r'([a-z]+)=("[^"]*"|\S+)')
LONG = 200


def lines(top=None, text=None):
    """[(when, kind, {key: value})], the oldest first."""
    text = (common.read(docs.where("log", "order.md", top=top)) or "") if text is None else text
    found = [m for x in text.splitlines() if (m := LINE.match(x.strip()))]
    return [(m[1], m[2], {k: v.strip('"') for k, v in PAIR.findall(m[3])}) for m in found]


def last(*tops, kinds=("WORD",)):
    """{row: (its newest move, when)}, over the logs of these checkouts. The move is `top`, `after:<id>`, `before:<id>`, `hold`,
    `status`, `drop` or `back`; for a word `when` is the time of the owner's message."""
    out = {}
    for when, kind, said in (x for top in dict.fromkeys(tops) for x in lines(top) if x[1] in kinds):
        at = said.get("at", when).replace("T", " ")
        out.update({row: (said.get("move", ""), at) for row in said.get("rows", "").split(",") if row and at >= out.get(row, ("", ""))[1]})
    return out


def newest(top=None):
    """{row: the owner's newest move of it}"""
    return {row: move for row, (move, _) in last(top).items()}


def left(top=None):
    """Rows that left as done, by `kit plan done`, and are not in the log as dropped since."""
    return {row for row, (move, _) in last(top, kinds=("WORD", "ORDER", "DONE")).items() if move == "done"}


def first(found):
    """The first line of the owner's message; ` ...` says that there is more of it."""
    text = quotes.shown(common.engine(), found).strip()
    line = text.splitlines()[0][:LONG].rstrip()
    return line + " ..." * (line != text)


def _clean(text):
    return " ".join(str(text).replace('"', "'").split())


def entry(rows, move, why="", found=None, more=(), top=None, kind="ORDER"):
    """(the log, (its text, the same with one line more)). `found`: the owner's message, which makes it a `WORD`."""
    path = docs.where("log", "order.md", top=top)
    old = docs.read(path)
    text = old or docs.form("order.md")
    pairs = [("quote", first(found)), ("at", found["at"]), ("chat", found["sid"])] if found else [("why", why)]
    line = f"- {time.strftime('%Y-%m-%d %H:%M')} {'WORD' if found else kind} rows={','.join(rows)} move={move}"
    line += "".join(f' {name}="{_clean(value)}"' for name, value in (*pairs, *more) if value)
    end = "\r\n" if "\r\n" in text else "\n"
    return path, (old, text + end * (not text.endswith("\n")) + line + end)
