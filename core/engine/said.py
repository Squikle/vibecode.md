"""What of a message is the owner's own, and did he say these words? The rules are the same for every engine; the engine brings the
texts."""
import datetime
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
