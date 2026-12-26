"""The files of `.work/<id>/`: which keys each needs, and how one is read. One that cannot be used is `Broken`, which
names the file; no reader goes on with half a record."""
import hashlib
import re
import time
from datetime import datetime

import common

TIME, MAYBE = "a time", (str, type(None))
WENT_ON = re.compile(r"(?mi)^[ \t]*[-*][ \t]+[*\d, \t]+[:.][* \t]*went on[^\w\n]*$\n?")
NEEDS = {  # the keys a record cannot be used without, and what each holds
    "batch": {"id": str, "title": str, "branch": str, "base": MAYBE, "tree": MAYBE, "touch": [str], "at": TIME},
    "ready": {"base": str, "head": str, "round": int, "at": TIME},
    "gate": {"head": str, "at": TIME, "exit": (int, type(None)), "line": str},
    "result": {"sha": str, "at": (int, float), "verdict": str, "mode": str},
    "review": {"n": int, "head": str, "verdict": str, "at": TIME},
    "level": {"head": str, "level": str},
    "conflict": {"head": str, "files": [str], "at": TIME},
    "landing": {"id": str, "head": str, "merge": str, "unreviewed": MAYBE, "at": TIME},
    "merged": {"head": str, "merge": str, "at": TIME},
    "closed": {"as": str, "at": TIME},
    "main-gate": {"head": str, "at": TIME, "exit": (int, type(None)), "ship_error": MAYBE,
                  "done": [{"head": str, "base": MAYBE, "verdict": str}]},
}
MAY = {"ready": {"answers": int}}  # what a record may lack, or hold null for


class Broken(Exception):
    """A record that is there and cannot be used; `path` is its file."""

    def __init__(self, path, why):
        super().__init__(f"{path}: {why}")
        self.path = path


UNREADABLE = (Broken, common.Refused, LookupError, TypeError, ValueError, AttributeError, OSError)


def stamp() -> dict:
    """When a record is written: what the clock here says, and in which zone."""
    at = datetime.now().astimezone().isoformat(timespec="seconds")
    return {"at": at[:19], "zone": at[19:]}


def here(record: dict) -> str:
    """When that was by the clock as it stands here now, as the engine gives the owner's messages: the computer may have moved to another zone since."""
    at, zone = record["at"], record.get("zone")
    return datetime.fromisoformat(at + zone).astimezone().isoformat(timespec="seconds")[:19] if zone else at


def read(path, kind: str | None = None) -> dict | None:
    """None: there is no such file."""
    try:
        rec = common.read(path)
    except (common.Refused, ValueError, OSError) as e:
        raise Broken(path, str(getattr(e, "why", e)).removeprefix(f"{path} ")) from e
    if rec is None:
        return None
    if not isinstance(rec, dict):
        raise Broken(path, "it holds no object")
    needs = NEEDS.get(kind, {})
    if missing := [k for k in needs if k not in rec]:
        raise Broken(path, f"no key {', '.join(missing)}")
    held = needs | {k: want for k, want in MAY.get(kind, {}).items() if rec.get(k) is not None}
    if odd := [k for k, want in held.items() if not fits(rec[k], want)]:
        raise Broken(path, f"{odd[0]} cannot be {str(rec[odd[0]])[:60]!r}")
    return rec


def entry(path, part: str, key: str, want: dict) -> dict | None:
    """`rec[part][key]` of a record that holds something of every batch."""
    found = (read(path) or {}).get(part)
    found = found.get(key) if isinstance(found, dict) else found
    if found is not None and not fits(found, want):
        raise Broken(path, f"{part} {key} cannot be {str(found)[:60]!r}")
    return found


def fits(what, want) -> bool:
    if want == TIME:
        try:
            return bool(seconds(what))
        except (TypeError, ValueError, OSError, OverflowError):
            return False
    if isinstance(want, list):
        return isinstance(what, list) and all(fits(x, want[0]) for x in what)
    if isinstance(want, dict):
        return isinstance(what, dict) and all(k in what and fits(what[k], w) for k, w in want.items())
    return isinstance(what, want)


def whole(path, kind: str) -> dict | None:
    """The record, or None when it cannot be used."""
    try:
        return read(path, kind)
    except Broken:
        return None


def report(folder) -> str | None:
    """A mark of the words in `report.md`, which is in no commit; None: there is none, or it cannot be read. A line `went on` is no new
    word: an owner's "go on" would cost a review."""
    try:
        text = common.read(folder / "report.md")
    except UNREADABLE:
        return None
    if text and (bare := WENT_ON.sub("", text)) != text:
        text = re.sub(r"(?mi)\n*^## asked\s*(?=^## |\Z)", lambda m: "\n\n" if m.end() < len(bare) else "\n", bare)
    return None if text is None else hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def written(path) -> str:
    try:
        return iso(path.stat().st_mtime)
    except OSError:
        return iso(time.time())


def iso(at: float) -> str:
    return datetime.fromtimestamp(at).isoformat(timespec="seconds")


def seconds(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()


def verdicts(batch: str, verdict: str | None = None) -> list[dict]:
    """The reviews on record, the oldest first."""
    found = [common.read(p) for p in (common.work() / batch).glob("review-*.json") if re.fullmatch(r"review-\d+", p.stem)]
    return sorted((x for x in found if verdict in (None, x["verdict"])), key=lambda x: x["n"])
