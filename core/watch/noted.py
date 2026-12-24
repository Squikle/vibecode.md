"""What somebody asked the watch to do, in `.work/kit/watched.json`: programs whose file must keep moving, things set aside until a
day, and findings that are quiet for a while. Only `kit watch` writes it."""
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import common

EMPTY = ("programs", "later", "quiet")
NAME = re.compile(r"[A-Za-z0-9][\w.-]{0,39}")
NEVER = {"disk": "a full disk", "tick": "a stopped tick", "main": "a red main", "main-red": "a red main"}  # quiet never holds for these
UNITS = {"m": 60, "h": 3600}
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MINUTE = "%Y-%m-%dT%H:%M"


def path():
    return common.work() / "kit" / "watched.json"


def read():
    said = common.read(path()) or {}
    if not isinstance(said, dict):
        common.refuse(f"{path()} is no list of what to watch", "correct that file")
    return lists(said)


def lists(said):
    return {key: [x for x in said.get(key) or [] if isinstance(x, dict)] for key in EMPTY}


def change(fn):
    with common.lock("watch"):
        said = read()
        out = fn(said)
        common.write(path(), said)
    return out


def limit(every):
    """After so many minutes without a beat a program counts as stopped: two more beats missed, for a slow one an hour or a quarter
    of its time, whichever is more."""
    return every + min(2 * every, max(60, every // 4))


def until(text, now=None):
    """A day (its first minute), a day with a time, `HH:MM` (the next one), a day of the week (the next one, never today) or `+90m`,
    `+2h`, `+1d`, as `YYYY-MM-DDTHH:MM`. A day is counted by the calendar: one with a change of the clock has 23 or 25 hours."""
    now = time.time() if now is None else now
    here, word = datetime.fromtimestamp(now), text.lower()
    if m := re.fullmatch(r"\+(\d{1,5})([mh])", text):
        at = now + int(m[1]) * UNITS[m[2]]
    elif m := re.fullmatch(r"\+(\d{1,5})d", text):
        at = (here + timedelta(days=int(m[1]))).timestamp()
    elif re.fullmatch(r"\d\d:\d\d", text):
        at = _seconds(f"{stamp(now)[:10]}T{text}", text)
        if at <= now:
            at = _seconds(f"{(here + timedelta(days=1)).date()}T{text}", text)
    elif len(word) >= 3 and (day := next((n for n, name in enumerate(DAYS) if name.startswith(word)), None)) is not None:
        at = _seconds(str((here + timedelta(days=(day - here.weekday()) % 7 or 7)).date()), text)
    else:
        at = _seconds(text.replace(" ", "T"), text)
    if at <= now:
        common.refuse(f"{text} is over", "name a day or a time that comes")
    return stamp(at)


def _seconds(iso, said):
    try:
        if not re.fullmatch(r"\d{4}-\d\d-\d\d(T\d\d:\d\d)?", iso):
            raise ValueError
        return datetime.fromisoformat(iso).timestamp()
    except ValueError:
        common.refuse(f"{said!r} is no time", "YYYY-MM-DD, YYYY-MM-DD HH:MM, HH:MM, friday, +90m, +2h or +1d", 2)


def add(name, file, every, how="", now=None):
    if not NAME.fullmatch(name):
        common.refuse(f"{name!r} is no name", "letters, digits, dot and dash, 40 at most", 2)
    if every < 1:
        common.refuse(f"every {every} minutes is no rhythm", "--every 1 or more", 2)
    file = Path(file)
    one = {"name": name, "file": str(file if file.is_absolute() else common.work().parent / file), "every": every,
           "how": " ".join(how.split()), "at": stamp(now)}
    change(lambda s: s.update(programs=[x for x in s["programs"] if x["name"] != name] + [one], quiet=_loud(s, f"program-{name}")))
    return one


def _loud(said, key):
    """The quiets without that of `key`: whoever asks for it anew wants to hear of it."""
    return [x for x in said["quiet"] if x.get("key") != key]


def later(what, day, now=None):
    what, day = " ".join(what.split()), until(day, now)
    if not what:
        common.refuse("nothing is set aside", 'say what: kit watch later "<what>" --until <date>', 2)

    def put(said):
        others = [x for x in said["later"] if x["what"] != what]  # the same words again: another day
        slug = "later-" + (re.sub(r"[^a-z0-9]+", "-", what.lower())[:32].strip("-") or "item")
        key = next(k for k in (slug, *(f"{slug}-{n}" for n in range(2, len(others) + 3))) if k not in {x["key"] for x in others})
        said["later"], said["quiet"] = [*others, {"key": key, "what": what, "until": day, "at": stamp(now)}], _loud(said, key)
        return said["later"][-1]
    return change(put)


def quiet(key, day, why, known, now=None):
    """`known`: the keys there are. Another one would quiet nothing, and nobody would see that."""
    why = " ".join(why.split())
    if key in NEVER:
        common.refuse(f"{NEVER[key]} is never quiet", "mend it; until then it is said")
    if not why:
        common.refuse("a quiet without a reason", 'say why: --why "<reason>"', 2)
    if key not in known:
        common.refuse(f"the watch says nothing of {key!r}", f"one of {', '.join(sorted(known))}" if known else "`kit watch` shows what it says")
    one = {"key": key, "until": until(day, now), "why": why, "at": stamp(now)}
    change(lambda s: s.update(quiet=[x for x in s["quiet"] if x["key"] != key and x["until"] > stamp(now)] + [one]))
    return one


def done(key):
    """Takes a thing set aside, a program or a quiet off the list: which of them it was, or None."""
    names = {"later": lambda x: (x["key"],), "programs": lambda x: (x["name"], f"program-{x['name']}"), "quiet": lambda x: (x["key"],)}

    def drop(said):
        for kind, of in names.items():
            if hit := [x for x in said[kind] if key in of(x)]:
                said[kind] = [x for x in said[kind] if x not in hit]
                said["quiet"] = [x for x in said["quiet"] if x["key"] not in of(hit[0])]
                return kind
        return None
    return change(drop)


def hushed(said, key, now):
    """The entry that keeps `key` quiet now, or None."""
    return next((x for x in said["quiet"] if x.get("key") == key and key not in NEVER and stamp(now) < str(x.get("until") or "")), None)


def weekday(iso):
    return DAYS[datetime.fromisoformat(iso).weekday()].capitalize()


def stamp(now=None):
    return time.strftime(MINUTE, time.localtime(time.time() if now is None else now))
