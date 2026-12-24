"""What was done and said in the project's chats, from the coding tool's database. Read-only.

The one door: every text of a chat comes in here and is masked here, whole, before anybody can cut, count or print it. No other
file of this part asks the database or the engine for a text (`test_there_is_one_door`)."""
import collections
import functools
import json
import re

import common
from find.mask import ASKS, GONE, MOVE, mask
from tally import read

Call = collections.namedtuple("Call", "at step tool given text out failed error code")  # `text`: its command, path, pattern or prompt
NAMES = {"bash": "shell", "task": "subagent", "multiedit": "edit", "patch": "edit", "apply_patch": "edit"}
COLOUR = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\[[0-9;]+m")
COUNT = re.compile(r"(?i)(?<![a-z])(?:tokens|keys|key)(?![a-z])")  # a number under such a name is a count
PATCHED = re.compile(r"^\*\*\* \w+ File: (.+)$", re.M)


@functools.lru_cache(20_000)  # the names and the short words come again and again
def _short(text):
    return hide(text)


def hide(text):
    if MOVE.search(text):  # `mask` must see where
        return COLOUR.sub("", mask(text))
    return mask(COLOUR.sub("", text) if "\x1b" in text else text)


def _secret(name, value):
    """Text under a name like `password`, and a number of four digits or more under one that is no count: a PIN."""
    if isinstance(value, bool) or not isinstance(value, (str, int)) or not ASKS.search(name):
        return False
    return isinstance(value, str) or abs(value) > 999 and not COUNT.search(name)


def clean(given):
    """The same with every key and password in it hidden; what stands under a name like `password` goes whole."""
    if isinstance(given, dict):
        return {clean(k): GONE if _secret(str(k), v) else clean(v) for k, v in given.items()}
    return (_short if len(given) < 200 else hide)(given) if isinstance(given, str) else [clean(x) for x in given] if isinstance(given, list) else given


class Out:
    """What a call brought back. It tells its size and whether it `says` something; its lines come out masked. To mask all of it takes too long."""

    def __init__(self, raw):
        self._raw = raw

    def __len__(self):
        return len(self._raw)

    @property
    def size(self):
        return len(self._raw.encode("utf-8", "replace"))

    def says(self, what, most=None):
        return bool(what.search(self._raw[:most]))

    def lines(self, most, like):
        """The first ones, or none when no one of them is `like` it."""
        some = self._raw.splitlines()[:most]
        return hide("\n".join(some)).splitlines() if any(like.search(COLOUR.sub("", x)) for x in some) else []


def joined(parts):
    """One line of a message that the console broke, maybe in the middle of a key: from there on nothing is shown."""
    whole = clean("".join(parts))
    return re.sub(r"[\w+/-]{4,}$", "", whole.split(GONE)[0]) + GONE if GONE in whole else " ".join(parts)


def chats(db, since):
    """`tally.read.chats`, its texts masked."""
    return {sid: {**c, "title": clean(c["title"]), "role": clean(c["role"])} for sid, c in read.chats(db, since).items()}


def asked(sid, since):
    """[(when, text)] of what the owner wrote."""
    return [(m["at"], clean(m["text"])) for m in common.engine().messages(sid, since) if m["who"] == "owner"]


def of(db, sid, since=0):
    """The finished tool calls of a chat, in order. One the kit cannot read is left out."""
    out = []
    for r in db.execute("select message_id, time_created, data from session_part where session_id = ? and type = 'tool' and "
                        "time_created >= ? order by time_created, message_id, ordinal", (sid, since)):
        part = json.loads(r["data"])
        state = part.get("state") or {}
        given = clean(state.get("input"))
        if state.get("status") not in ("completed", "error") or not isinstance(given, dict):
            continue
        name = part.get("name") or part.get("tool") or "?"
        text = next((v if isinstance(v, str) else clean(str(v)) for k in ("command", "path", "filePath", "pattern", "prompt", "code") if (v := given.get(k))), "")
        error = state.get("error")
        out.append(Call(r["time_created"], r["message_id"], clean(NAMES.get(name, name)), given, text or next(iter(written(given)), ""),
                        Out(_text(part, state)), state["status"] == "error", clean(str((error.get("message") if isinstance(error, dict) else error) or "")),
                        (state.get("metadata") or {}).get("exit")))
    return out


def _text(part, state):
    got = part.get("content") or state.get("content")
    if isinstance(got, list):
        return "".join(str(x.get("text") or "") for x in got if isinstance(x, dict))
    return str(got or state.get("output") or "")


def written(given):
    """The files that an edit names, a patch too."""
    path = given.get("path") or given.get("filePath")
    return [path] if path else PATCHED.findall(str(given.get("patchText") or given.get("patch") or ""))


def said(db, sid, since=0):
    """The agent's own texts."""
    return [clean(r[0] or "") for r in db.execute(
        "select json_extract(p.data, '$.text') from session_part p join session_message m on m.id = p.message_id and m.session_id = "
        "p.session_id where p.session_id = ? and p.type = 'text' and m.type = 'assistant' and p.time_created >= ? order by "
        "p.time_created, p.ordinal", (sid, since))]


def told(db, sid):
    """What others wrote into the chat; not what the coding tool put there, like the output of a command that ended."""
    return [clean(r[0] or "") for r in db.execute("select json_extract(data, '$.text') from session_message where session_id = ? and type = 'user' "
                                           "order by seq", (sid,))]


def short(text, n=90):
    """One line of it, hidden first and cut after."""
    text = " ".join(hide(str(text)).split())
    return text if len(text) <= n else text[:n - 3] + "..."
