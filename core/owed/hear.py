"""What the owner typed: `box 4 done` and `drop box 4`, which code reads itself, words that somebody points to, and the messages that
nobody sorted. Only what they typed or chose in a chat of their own; an agent's text with the same words is none."""
import re
from datetime import datetime

import common
from engine import said
from find import mask
from owed import book
from tick import facts
from view import words

NUMBERS = r"(\d{1,6}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s+)\d{1,6})*)"
DONE = re.compile(rf"\s*box(?:es)?\s+{NUMBERS}\s+done\s*\.?\s*", re.I)
DROP = re.compile(rf"\s*drop\s+box(?:es)?\s+{NUMBERS}\s*\.?\s*", re.I)
KITS = "ses_kit"  # so begins a chat that the kit started


def typed(days):
    return [x for x in common.engine().owner_texts(days, kit=True) if not x["sid"].startswith(KITS)]


def number(message):
    return words._short(message["id"])


def kept(messages):
    """The same, as `words.json` keeps them for the page."""
    quoted = said.Quoted(common.engine())
    return {number(x): {"at": x["at"], "text": x.get("shown") or quoted.mark(mask.mask(x["text"].strip(), line=False), x["sid"], x["at"])} for x in messages}


def orders(text):
    """[("done" or "drop", number of a box)]: whole lines alone."""
    out = []
    for row in text.splitlines():
        for what, form in (("done", DONE), ("drop", DROP)):
            if m := form.fullmatch(row):
                out += [(what, int(n)) for n in re.findall(r"\d+", m[1])]
    return out


def _only(text):
    """Is all of it such a reply? Then it asks for nothing more, and code did what it says."""
    return all(DONE.fullmatch(x) or DROP.fullmatch(x) for x in text.splitlines() if x.strip())


def take(have, messages):
    """Does what they typed to the boxes. Gives the replies that name none that is open: [(number of the message, number of the box)]."""
    boxes, odd = {x["n"]: x for x in have["boxes"]}, []
    for x in messages:
        for what, n in orders(x["text"]) if not x["question"] else ():
            box, mark = boxes.get(n), number(x)
            kind = "said" if what == "done" else "dropped"
            if box and any(y.get("message") == mark and (book.closed(box) or y["what"] == kind and y["by"] == "the owner") for y in box["log"]):
                continue  # heard at an earlier look; that the coordinator used the message for something else does not count
            if not box or book.closed(box):
                odd.append((mark, n))
            elif x["at"] > box["log"][0]["at"]:
                entry = book.note(box, "the owner", "said" if what == "done" else "dropped", message=mark, text=_shown(x))
                entry["at"] = x["at"]
                if what == "drop":
                    box["dropped"] = {"at": x["at"], "words": entry["text"]}
                    book.ended(box, "taken off by their words")
    return odd


def _shown(message):
    return _short(said.shown(common.engine(), message))


def _short(text):
    text = " ".join(mask.mask(text, line=False).split())
    return text if len(text) <= 200 else text[:200] + " ..."


def find(quote, box, now, after=None):
    """Their message with these words, newer than the box, or than `after`; else a refusal."""
    start = after or box["log"][0]["at"]
    found = said.find(quote, [x for x in typed((now - facts.seconds(start)) / 86400 + 0.01) if x["at"] > start], datetime.fromtimestamp(now))
    if not found:
        common.refuse(f"the owner wrote no {quote!r} after {start[:16].replace('T', ' ')}, for box {box['n']}", "their newer words, letter by letter: all of one message, or pieces of three words or more with \"...\" "
                      "between them (one or two words are a whole message of the last 24 hours). Else ask them")
    return {"message": number(found), "text": _shown(found), "wrote": found["at"], "question": found["question"], "whole": found["text"]}


def kinds():
    """{the id of a message: its kind}, as `kit words --kind` keeps them. Read only."""
    return {key: x.get("kind") for key, x in ((common.read(common.work() / "kit" / "kinds.json") or {}).get("kinds") or {}).items()}


def unsorted(have, messages, now, wait):
    """The messages since the first day of the list with no box, and no kind other than an order, `wait` seconds after they came. What they
    chose for a question is its answer, and a reply to a box is done by code."""
    if "since" not in have:
        return []
    has, named = {n for box in have["boxes"] for n in box["from"]}, kinds()
    return [x for x in messages if x["at"][:10] >= have["since"] and now - facts.seconds(x["at"]) >= wait and not x["question"]
            and number(x) not in has and named.get(x["id"]) in (None, "", "order") and not _only(x["text"])]
