"""`.work/kit/owed.json`, the list itself, and beside it what is read again: the owner's messages behind the boxes, and the log.

A box holds pointers alone. Where it stands is worked out at each look (`stand.py`) and stored nowhere, but for one thing: `proved`, with
the day and the commit, or `dropped`, with the owner's words. Either one closes it."""
import contextlib
import json
from datetime import datetime, timedelta

import common
from find import mask

KEPT_DAYS = 30  # so long a closed box stays in the file; after that a line in `old.jsonl` has it
LOG_DAYS = 15
LOG_MOST = 400_000  # characters: only a longer log is looked through for what is too old


def path():
    return common.work() / "kit" / "owed.json"


def last():
    """The copy lies where `kit backup` takes it along: `.work/kit/` it leaves out."""
    return folder() / "owed.last.json"


def folder():
    return common.work() / "owed"


def now():
    return datetime.now().isoformat(timespec="seconds")


def there():
    """Is there a list? One that is gone while its copy stands was lost: that is no empty list."""
    return path().exists() or last().exists()


def read():
    if not there():
        return {"next": 1, "boxes": [], "late": []}
    try:
        return _whole(path())
    except (common.Refused, OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        common.refuse(f"the list of what the owner is owed cannot be read, and nothing is written over it: {path()}: {getattr(e, 'why', e)}",
                      f"{common.typed('kit owe restore')} takes the last good state")


def _whole(at):
    have = common.read(at)
    if have is None:
        raise ValueError("it is not there")
    for x in have["boxes"]:
        if not (isinstance(x["n"], int) and isinstance(x["says"], str) and isinstance(x["proof"], list) and isinstance(x["log"], list)):
            raise ValueError(f"box {x['n']} has another form")
    if have["next"] <= max((x["n"] for x in have["boxes"]), default=0):
        raise ValueError("its next number is taken")
    return have


def restore():
    """The last good state, only while the file itself cannot be read: over a good one it would lose what came since."""
    good = False
    with contextlib.suppress(common.Refused):
        good = bool(read()) and path().exists()
    if good:
        common.refuse("the list can be read, so nothing is brought back", "kit owe shows it")
    try:
        have = _whole(last())
    except (common.Refused, OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        common.refuse(f"the copy cannot be used either: {last()}: {getattr(e, 'why', e)}",
                      f"the copy of the notes has one, at most 30 minutes old: git --git-dir={common.notes()} log --all -- *owed.last.json")
    with common.lock("owed"):
        if path().exists():
            path().replace(folder() / f"broken-{now().replace(':', '-')}.json")
        common.write(path(), have)
    return have


@contextlib.contextmanager
def change():
    """The list to change, by one at a time. An error on the way writes nothing."""
    with common.lock("owed"):
        have = read()
        was = json.dumps(have)
        yield have
        if json.dumps(have) != was:
            _put_away(have)
            common.write(path(), have)
            common.write(last(), have)


def new(have, says, of, proof, **more):
    """A box with the next number. The first one begins the list: from that day on messages count as unsorted."""
    have.setdefault("since", now()[:10])
    box = {"n": have["next"], "says": " ".join(mask.mask(says, line=False).split()), "from": list(of), "on": None, "proof": list(proof), "marks": {}, "log": [], **more}
    have["next"] += 1
    have["boxes"].append(box)
    return box


def note(box, by, what, **more):
    box["log"].append({"at": now(), "by": by, "what": what, **{k: x for k, x in more.items() if x is not None}})
    return box["log"][-1]


def closed(box):
    return box.get("proved") or box.get("dropped")


def open_(have):
    return [x for x in have["boxes"] if not closed(x)]


def one(have, n):
    """An open box, or a refusal."""
    box = next((x for x in have["boxes"] if x["n"] == n), None)
    if box is None:
        common.refuse(f"box {n} was closed long ago" if 0 < n < have["next"] else f"no box has the number {n}", "kit owe shows them")
    if done := closed(box):
        common.refuse(f"box {n} is closed since {done['at'][:10]}", "is it not right after all: a new box that names this one")
    return box


def _put_away(have):
    """What was closed long ago leaves the file. One whose cause nobody has named stays: that is still owed."""
    edge = (datetime.now() - timedelta(days=KEPT_DAYS)).isoformat()
    old = [x for x in have["boxes"] if closed(x) and closed(x)["at"] < edge and (x.get("cause") or not failed(x))]
    if old:
        have["boxes"] = [x for x in have["boxes"] if x not in old]
        _append(folder() / "old.jsonl", old)


def ended(box, how):
    """An alarm for this box is over: the log says how, for whoever counts the false ones."""
    if failed(box):
        event("ended", box=box["n"], how=how)


def failed(box):
    """The times that nobody had it."""
    return [x for x in box["log"] if x["what"] == "nobody"]


# --- the owner's messages behind the boxes, whole, so that the page needs no chat

def words():
    try:
        return common.read(folder() / "words.json") or {}
    except common.Refused:  # only a copy: the chats have them
        return {}


def keep_words(found):
    """`found`: {number: {"at", "text"}}, the texts masked."""
    have = words()
    if new_ := {n: x for n, x in found.items() if n not in have}:
        common.write(folder() / "words.json", {**have, **new_})


# --- the log: what the numbers of the first days are counted from

def event(what, **more):
    at = folder() / "log.jsonl"
    _append(at, [{"at": now(), "what": what, **more}])
    if at.stat().st_size > LOG_MOST:
        edge = (datetime.now() - timedelta(days=LOG_DAYS)).isoformat()
        common.write(at, "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in events() if x["at"] >= edge))


def events():
    out = []
    for line in (common.read(folder() / "log.jsonl") or "").splitlines():
        with contextlib.suppress(ValueError):  # half a line: somebody was killed while writing
            out.append(json.loads(line))
    return [x for x in out if isinstance(x, dict) and "at" in x]


def _append(at, rows):
    at.parent.mkdir(parents=True, exist_ok=True)
    common._again(lambda: _add(at, "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows)), at)


def _add(at, text):
    with open(at, "a", encoding="utf-8", newline="\n") as file:
        file.write(text)
