"""What of a message is the owner's own, and did he say these words? The rules are the same for every engine; the engine brings the
texts."""
import datetime
import functools
import re

SHORT_WORDS = 2  # so short a piece proves nothing: it counts only where the quote is the whole message
SHORT_H = 24
# The harness wrote these into a message that the engine takes for typed. One that never closes counts only at the
# start: the owner may just speak of it.
_TAG = r"<(system-reminder|background-result|task-notification)\b"
WRAPPED = re.compile(rf"{_TAG}(?:(?!<\1\b).)*?</\1>|\A\s*{_TAG}(?!.*</\2>).*", re.S)
POSTED = re.compile(r"\s*(?:\[watch\]|WATCH\[)")


def own(text):
    """What the owner wrote himself of a message that came through his input box; "" when that is nothing, or a program's line."""
    mine = WRAPPED.sub("", text)
    return "" if POSTED.match(mine) or not mine.strip() else mine


HOLE = re.compile(r"(!`[^`]*`)|\$(?:ARGUMENTS|\d+)")  # where a `/command` takes what a program prints, or what they type behind its name


def typed(text, commands):
    """(what the owner typed of this message, the `/command` that all the rest of it is the text of, or ""). The coding tool keeps such a
    text as their own message with no mark, and a project may bring a command that says yes. What a program printed in it nobody typed, and
    where it ends does not show: of such a one nothing counts. `commands`: as the engine gives them."""
    found, flat = [], " ".join(text.split())
    shapes = [(name, shape) for name, body in commands.items() if (shape := _shape(body))]
    for name, (_, *shape) in shapes:
        if (mine := _behind(text.strip(), *shape)) is not None:
            found.append((mine, name))
    if not found:  # the file says something else by now
        found = [("", name) for name, (begins, *_) in shapes if len(begins) == 60 and flat.startswith(begins)]
    return min(found, key=lambda x: len(x[0]), default=(text, ""))


def printed(commands):
    """Is one of them nothing but a program? That may print any text, so `typed` passes it over. Ask this too where a single word is a yes."""
    return any("!`" in x and not re.search(r"\w", HOLE.sub("", x)) for x in map(_bare, commands.values()))


def _bare(body):
    return re.sub(r"\A---\n.*?\n---(?:\n|\Z)", "", body.replace("\r\n", "\n"), flags=re.S).strip()


@functools.lru_cache(maxsize=256)
def _shape(body):
    """(its first 60 letters, a rule for each piece of a command's text, does a program print in it, has it a place for what they type), or
    None when it has no word of its own."""
    body = _bare(body)
    pieces, holes = [""], []
    for at, to, hole in [*((m.start(), m.end(), m) for m in HOLE.finditer(body)), (len(body), len(body), None)]:
        pieces[-1] = body[holes[-1].end() if holes else 0:at]
        if hole:
            holes.append(hole)
            pieces.append("")
    if not re.search(r"\w", "".join(pieces)):
        return None
    rule = lambda x: re.sub(r"\\s\+\Z", r"(?:\\s|\\Z)", "".join(r"\s+" if y.isspace() else re.escape(y) for y in re.split(r"(\s+)", x) if y))
    return " ".join(pieces[0].split())[:60], [rule(x) for x in pieces], any(x[1] for x in holes), any(not x[1] for x in holes)


def _behind(text, rules, runs, takes):
    """What stands in the places of a command's text, or None when this message is not that text. Each piece is looked for once, from
    where the last one ended."""
    mine, at = [], 0
    for i, rule in enumerate(rules):
        last = takes and i == len(rules) - 1  # with no place for it, what they typed comes behind the text
        m = re.compile(rule + r"\s*\Z" * last, re.I).search(text, at) if i else re.compile(rule, re.I).match(text)
        if not m:
            return None
        mine += [text[at:m.start()].strip()] * bool(i)
        at = m.end()
    if text[at:] and not takes:
        if not text[at].isspace():
            return None
        mine.append(text[at:].strip())
    return "" if runs else "\n".join(x for x in dict.fromkeys(mine) if x)


def behind(found):
    """For a reader of `found`: that the rest of the message was a command's text."""
    return f"behind the command `/{found['command']}`" if found.get("command") else ""


def _words(text):
    return re.findall(r"\w+", text.casefold())


def _holds(have, pieces):
    """Do the pieces stand in this one message, one after the other?"""
    if have == sum(pieces, []):
        return True
    at = 0
    for piece in pieces:
        n = len(piece)
        at = next((i + n for i in range(at, len(have) - n + 1) if have[i:i + n] == piece), None) if n > SHORT_WORDS else None
        if at is None:
            return False
    return True


def find(quote, texts, now=None):
    """The newest of `texts` [{"sid","at","text",...}] that holds the whole quote, or None. Case, punctuation and spaces do not
    count; `...` and ` / ` stand for words left out. A quote of one or two words must be a message of the last 24 hours."""
    pieces = [w for p in re.split(r"\.\.\.|\u2026|\s/\s", quote) if (w := _words(p))]
    if not pieces:
        return None
    since = ""
    if sum(map(len, pieces)) <= SHORT_WORDS:
        since = ((now or datetime.datetime.now()) - datetime.timedelta(hours=SHORT_H)).isoformat(timespec="seconds")
    for t in sorted(texts, key=lambda t: t["at"], reverse=True):
        if t["at"] >= since and _holds(_words(t["text"]), pieces):
            return t
    return None
