"""Did the owner say these words? The rule is the same for every engine; the engine brings his texts."""
import datetime
import re

SHORT_WORDS = 2  # so short a quote counts only as a whole message
SHORT_H = 24


def _words(text):
    return re.findall(r"\w+", text.casefold())


def find(quote, texts, now=None):
    """The newest of `texts` [{"sid","at","text"}] that holds the quote, as {"sid","at"}, or None. Case, punctuation
    and spaces do not count; a quote is read piece by piece round `...` and ` / `, each piece in one text."""
    pieces = [w for p in re.split(r"\.\.\.|\u2026|\s/\s", quote) if (w := _words(p))]
    if not pieces:
        return None
    now = now or datetime.datetime.now()
    fresh = (now - datetime.timedelta(hours=SHORT_H)).isoformat(timespec="seconds")
    short = sum(map(len, pieces)) <= SHORT_WORDS
    texts = [(_words(t["text"]), t) for t in sorted(texts, key=lambda t: t["at"], reverse=True)]
    first = None
    for piece in pieces:
        need = f" {' '.join(piece)} "
        for have, t in texts:
            if (have == piece and t["at"] >= fresh) if short else need in f" {' '.join(have)} ":
                first = first or {"sid": t["sid"], "at": t["at"]}
                break
        else:
            return None
    return first
