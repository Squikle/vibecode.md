"""Is this the owner's word on this pull request, as it stands now? Whether it was a yes no code can tell: their whole message is
shown with what was done."""
import datetime
import re

import common
from pulls import book
from roles import owner

RUNS = "Its tests will run on your own computer, where your files and logins are."  # no yes to a take without it
QUOTE = r"(?m)(?:^[ \t]*>.*(?:\n|\Z))+"


def names(n, text):
    """`#7`, or a bare 7 that is no part of a longer number, a time or a name."""
    return bool(re.search(rf"(?:#|(?<![\w./:-])){n}(?![\w-]|[.:,]\d)", text))


def tells(n, text):
    """An agent's words name it as `#7` alone: "#2 changes 1 file" tells nobody of #1."""
    return bool(re.search(rf"#{n}(?!\w)", text))


def flat(text):
    """Without line ends and the marks of a quote, which a chat may set otherwise."""
    return " ".join(re.sub(r"(?m)^[ \t]*(?:>[ \t]?)+", "", text).split())


def _shown(n, told, reason):
    """Is this whole quote the reason, in the last message with one about this one alone? Else half of it goes out, that of another, or a draft they turned down."""
    about = [q for m in told if (q := re.findall(QUOTE, m["text"])) and {*re.findall(r"#(\d+)", re.sub(QUOTE, "", m["text"]))} == {str(n)}]
    return bool(about) and flat(reason) in map(flat, about[-1])


def need(n, words, head, reason=None):
    """Their message, or a refusal. `head`: the commit there now. `reason`: of a `close`; without one it is a `take`."""
    if not words.strip():
        common.refuse(f"#{n} waits for the owner's own word", 'ask them, then add --words "<their words>"', 2)
    found = owner._said(words)
    since = (datetime.datetime.fromisoformat(found["at"]) - datetime.timedelta(days=7)).isoformat(timespec="seconds")
    rows = [m for m in common.engine().messages(found["sid"], since) if m["who"] in ("owner", "agent") and m["text"].strip()]
    at = next((i for i, m in enumerate(rows) if m["who"] == "owner" and (m["at"], m["text"]) == (found["at"], found["text"])), None)
    told = [m for m in (rows[:at] if at is not None else [m for m in rows if m["at"] <= found["at"]]) if m["who"] == "agent"]
    if found.get("question"):  # they chose an answer
        told.append({"at": found["at"], "text": found["question"]})
    asked = told[-1]["text"] if told else ""
    others = [k for k in re.findall(r"\d+", found["text"]) if tells(k, found["text"]) or names(k, found["text"]) and names(k, asked)]
    if not names(n, found["text"]) and (others or not tells(n, asked)):
        common.refuse(f"the message of {found['at']} is not about #{n}: neither it nor what it answers names it", f"ask them about #{n}, written like that")
    later = rows[at + 1:] if at is not None else [m for m in rows if m["at"] > found["at"]]
    if newer := next((m for m in later if m["who"] == "owner" and names(n, m["text"])), None):
        common.refuse(f"they wrote about #{n} once more, {newer['at']}", "quote that one; is it no clear word: ask them")
    was = next((x for x in reversed(book.of(n).get("shown") or []) if x["at"] <= found["at"]), None)
    if was and was["head"] != head:
        common.refuse(f"#{n} changed after their word: that was for {was['head'][:8]}, now it is {head[:8]}", f"kit pulls look {n}, tell them what is new, and ask again")
    if not was or not (since := [m for m in told if m["at"] >= was["at"]]) or not any(tells(n, m["text"]) for m in since):
        common.refuse(f"they had not been told of #{n} as it is now when they wrote that", f"kit pulls look {n}, tell them in one line, naming #{n}, and ask")
    if reason is None and not any(RUNS in flat(m["text"]) and tells(n, m["text"]) for m in since):
        common.refuse(f"they were not told that the tests of #{n} run here", f'ask again, naming #{n}, with this line in it, word for word: "{RUNS}"')
    if reason is not None and not _shown(n, since, reason):
        common.refuse("they have not seen this reason, word for word and whole", f"a message about #{n} alone, the reason in it as a quote (`> `); ask, then this line again")
    return found
