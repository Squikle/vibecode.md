"""The owner's yes: their message, found in their own chat, and the rows it is about.

No code can tell what they meant. So the message is kept and shown whole, with its time and what it answers, and whoever reads it
judges. Code only looks whether it is their word on the row: they typed or chose it, it is tied to what they answered, nothing of
theirs about the row is newer, and it names the row, itself or by what it answers."""
import datetime
import re
import sqlite3

import common
from engine import said as quotes
from plan import log
from plan.book import Backlog
from plan.table import TICK

FOUND = "kit/words.json"  # under `.work/kit/`, where no role may write
SILENCE = "\u00b7"  # all that an agent writes when it has nothing to say: they do not answer that
OWN = "; or, if it goes against no word of theirs, make it your own move: --by coordinator, and say in the words where they wrote it"


def look(quote):
    """(their message with these words, as `owner_said` gives it, and `before`: the question that it was chosen for, or the agent's
    message before a typed one; `later`: all they wrote after it; `since`: what `show` has of that, until `check` knows the row the
    next one only; or None, why not)"""
    try:
        engine = common.engine()
        if found := quotes.find(quote, texts := engine.owner_texts()):
            later = [t for t in texts if t["at"] > found["at"]]
            return {**found, "later": later, "since": later[:1], "before": found.get("question") or _before(engine, found)}, ""
        why = "in no message of theirs in this project in the last 7 days"
    except (common.Refused, OSError, sqlite3.Error) as e:
        why = f"their messages cannot be read ({e})"
    return None, f"these words of the owner were not found: {why}"


def need(quote, way=OWN):
    """`look`, or a refusal that names the way which stays open."""
    found, why = look(quote)
    return found or common.refuse(f"{why}; nothing changed", f"quote one message letter by letter, or ask them and name the row by its id: their answer counts{way}")


def _before(engine, found):
    since = (datetime.datetime.fromisoformat(found["at"]) - datetime.timedelta(days=3)).isoformat(timespec="seconds")
    before = ""
    for m in engine.messages(found["sid"], since):
        if m["who"] == "owner" and m["at"] == found["at"] and all(x in m["text"] for x in found["text"].split("\n")):  # a `/command` says more there
            return before
        if m["who"] == "agent" and m["text"].strip() not in ("", SILENCE):
            before = m["text"]
    return ""  # not among them: nothing says what it answers


def show(found, ids=()):
    """The whole message, what it answers, and three that they wrote after it: the next one, which may take it back, and the newest
    that name the row. `ids`: the rows that it was kept for."""
    quote, quoted = lambda text: [f"> {x}" for x in text.splitlines()], quotes.Quoted(common.engine())
    theirs = lambda t: quote(quoted.mark(t["text"], t["sid"], t["at"]))
    after = [[f"AFTER it they wrote, {t['at']}, does it still hold?", *theirs(t)] for t in found.get("since", ())]
    if len(after) > 3:
        after[1:-2] = [[f"({len(after) - 3} more in between, not shown)"]]
    return "\n".join([*([f"kept as their word on {', '.join(f'`{x}`' for x in ids)}:"] if ids else []), f"The owner, {found['at']}, {quotes.behind(found) or 'the whole message'}:", *theirs(found),
                      *(["Before it the agent wrote:", *quote(found["before"])] if found["before"] else []),
                      *(x for lines in after for x in lines)])


def _title(row, book):
    """What the row is called: its title up to the first `:`, `;`, `.` or bracket, when that is three words or more and no other
    row begins so; else all of it."""
    short = re.split(r"[:;.](?=\s)|\s\(", row.title, maxsplit=1)[0]
    n = len(quotes._words(short))
    return short if n > 2 and sum(quotes._words(x.title)[:n] == quotes._words(short) for x in book.rows) == 1 else row.title


def _numbered(text, row, book):
    """Is it named by its number: `P12` as a word of its own, or a line that is nothing but `12 go`? Any other bare number may be a price or a time."""
    if row.number is None or sum(x.number == row.number for x in book.rows) != 1:
        return False
    return bool(re.search(rf"(?<![\w.-])P{row.number}(?![\w-]|\.\w)", text, re.I)) or any(re.fullmatch(rf"{row.number}\s+go[.!]?", x.strip(), re.I) for x in text.splitlines())


def _names(text, row, book, theirs=False):
    """Does the text name the row: by its id, in backticks or with a `-` in it, or by its title when that has three words or more: a
    shorter one stands in many a sentence. The title of another row that has this one in it names only that other row.
    `theirs`: in the owner's own message its number will do too. An agent's names many a task by its number in passing."""
    if theirs and _numbered(text, row, book):
        return True
    if row.id in TICK.findall(text) or "-" in row.id and re.search(rf"(?<![\w.-]){re.escape(row.id)}(?![\w-])", text):
        return True
    flat = lambda x: f" {' '.join(quotes._words(x))} "
    title, text = flat(_title(row, book)), flat(text)
    for x in book.rows:
        if x is not row and title in flat(x.title) != title:
            text = text.replace(flat(x.title), " | ").replace(flat(_title(x, book)), " | ")
    return len(title.split()) > 2 and title in text


def _kept():
    return common.read(common.work() / FOUND) or []


def check(found, row, book, move="", way=""):
    """Refuses a message that is not the owner's word on this row: each command of this part asks here, `heard` too. `look` has seen
    to it that they wrote it, and `before` is what they answered. The rest is asked here: nothing of theirs about the row is newer,
    in the log, here and on `main`, or kept from any checkout; and one of the two names the row."""
    did, when = log.last(book.top, common.main_checkout(book.top)).get(row.id, ("", ""))
    at, kept = found["at"].replace("T", " "), max((x["at"] for x in _kept() if row.id in x["rows"]), default="").replace("T", " ")
    if at < max(when, kept) or at == when and did in ("hold", "drop") and did != move:  # what ended the row is no word for more
        common.refuse(f"their word on `{row.id}` of {max(when, kept)} stands{f' ({did})' * (when >= kept)}, and this one, of {at}, is not newer; nothing changed",
                      "ask the owner; their next word counts")
    if row.id not in found.get("rows", ()) and not (_names(found["text"], row, book, True) or _names(found["before"], row, book)):
        common.refuse(f"neither their message nor what it answers names `{row.id}`; nothing changed", f"ask again and name it, {_title(row, book)} (`{row.id}`){way}")

    since = found.get("since", ())  # what they wrote later may take it back: code cannot tell, so `show` has it
    found["since"] = [t for i, t in enumerate(found.get("later", ())) if t in since or not i or _names(t["text"], row, book, True) or _names(t["question"], row, book)]


def store(found, ids, new=False):
    """Keeps the message as one about these rows. `new`: the row is made now, so what they wrote about an older one of its name is
    none about it. The caller has the lock `plan`."""
    have = _kept()
    rows = [{**x, "rows": left} for x in have if (left := [y for y in x["rows"] if y not in ids])] if new else have
    more = [{**{key: found[key] for key in ("text", "at", "sid", "before", "command") if key in found}, "rows": ids}] if found else []
    if (all_ := rows + [x for x in more if x not in rows]) != have:
        common.write(common.work() / FOUND, all_)


def heard(quote, row):
    """(the owner's message about this row, for `show`, or None; why it does not count). The quote is the whole message. It says that
    they wrote it about the row: not about which step, and not that it was a yes. Nothing once the row is done, dropped or on
    hold, and never from a file that git tracks: that came with the project."""
    mine = [x for x in _kept() if quotes._words(quote) and quotes._words(x["text"]) == quotes._words(quote) and row in x["rows"]]
    if not mine:
        return None, f"no message of theirs about `{row}` with just these words is kept"
    if common.planted():
        return None, f"git tracks a file in {common.STATE}, so .work/{FOUND} may have come with the project"
    book = Backlog(common.home())
    there = next((x for x in book.rows if x.id == row), None)
    if not there or there.get("status").strip("* ").lower().startswith("held"):
        return None, f"`{row}` is " + ("on hold" if there else "no open row")
    found = max(mine, key=lambda x: x["at"])
    try:
        found["later"] = [t for t in common.engine().owner_texts() if t["at"] > found["at"]]
        check(found, there, book)
    except common.Refused as e:
        return None, e.why
    except (OSError, sqlite3.Error) as e:
        return None, f"their messages cannot be read ({e})"
    return found, ""


def said(quote, row):
    """`heard`, as True or False."""
    return bool(heard(quote, row)[0])
