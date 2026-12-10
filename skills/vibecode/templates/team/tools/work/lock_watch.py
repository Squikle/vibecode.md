"""`coord-watch.py`'s lines on the machine locks, the gate slots and the gate parts that wait (read by importlib, no
command of its own):
- hold-<lock>-<who>:     a machine lock (`.work/<name>.lock`, `tools/ci/lock.py`: `<who> <time>`) held HOLD_MIN or more
- lock-hog-<lock>-<who>: one held LOCK_HOG_MIN or more, under HOLD_MIN, by a run that is no gate's (`gate-<sha8>`):
                         a hand run that keeps the gates waiting
- gate-slot<k>:          a gate slot (`.work/ci/gate/slot<k>`, `tools/ci/gate.py`: `gate-<sha8> <time>`, `pid <n>`)
                         held SLOT_QUIET_MIN or more while its run folder `.work/ci/<sha8>` went unwritten as long
- wait-<run>-<part>:     a gate part's `waiting for` line (`coord-beat.waits`) WAIT_MIN old or more
- idle-<run>-<part>:     one IDLE_MIN old that waits on locks of which one is free now and again after `again()`
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import re
import time
from pathlib import Path

IDLE_MIN, WAIT_MIN, HOLD_MIN = 3, 60, 120  # a full gate runs in one foreground shell under HOLD_MIN
LOCK_HOG_MIN = 30   # a hand run on a lock the gates wait for
SLOT_QUIET_MIN = 45  # a gate slot held and its run folder unwritten: a gate hung in a remote call
GATE = re.compile(r"gate-[0-9a-f]{8}$")  # a gate's holder name (`gate.py`)


def held(text: str):
    """(who, since) of a hold's `<who> <YYYY-MM-DDTHH:MM:SS...>`; ValueError when it is not one."""
    m = re.match(r"(\S+) (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", text)
    if not m:
        raise ValueError(text[:40])
    return m[1], time.mktime(time.strptime(m[2], "%Y-%m-%dT%H:%M:%S"))


def locks(work: Path) -> dict[str, tuple[str, float]]:
    """{lock name: (who, since)} of each readable `.work/<name>.lock`."""
    out = {}
    for path in sorted(work.glob("*.lock")) if work.is_dir() else []:
        try:
            out[path.stem] = held(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
    return out


def slots(work: Path, now: float) -> list[str]:
    mins = lambda t: int((now - t) // 60)
    out = []
    for slot in sorted((work / "ci" / "gate").glob("slot*")):
        try:
            text = slot.read_text(encoding="utf-8", errors="replace")
            (who, since), pid = held(text), re.search(r"^pid (\d+)", text, re.M)
            run = work / "ci" / who.removeprefix("gate-")
            wrote = max((p.stat().st_mtime for p in run.iterdir() if p.is_file()), default=since) \
                if run.is_dir() else since
        except (OSError, ValueError):  # gone meanwhile, or not a gate's
            continue
        if mins(since) >= SLOT_QUIET_MIN and mins(wrote) >= SLOT_QUIET_MIN:
            out.append(f"WATCH[gate-{slot.name}]: gate {slot.name} held {mins(since)} min by {who}, its run quiet "
                       f"{mins(wrote)} min ({run}): hung in a remote call, or waiting on one lock holder (its "
                       f"gate.log's last line); hung: stop pid {pid[1] if pid else '?'}")
    return out


def watch(work: Path, now: float, waits, again=None) -> list[str]:
    """The lines; `waits`: `coord-beat.waits(work / "ci", now * 1000)`; `again()`: called once before a free lock is
    called idle, the locks then read again (a lock between two runs is free for a moment; None: as they are)."""
    hm = lambda t: time.strftime("%H:%M", time.localtime(t))
    mins = lambda t: int((now - t) // 60)
    out, held_now = [], locks(work)
    for name, (who, since) in held_now.items():
        if mins(since) >= HOLD_MIN:
            out.append(f"WATCH[hold-{name}-{who}]: lock {name} held by {who} for {mins(since)} min (since "
                       f"{hm(since)}): a stuck or runaway run")
        elif mins(since) >= LOCK_HOG_MIN and not GATE.match(who):
            out.append(f"WATCH[lock-hog-{name}-{who}]: lock {name} held by {who}, not a gate, for {mins(since)} min "
                       f"(since {hm(since)}): stop it or let the gates by")
    out += slots(work, now)
    names = lambda what: what.split(", held by")[0].split(" or ") if ", held by" in what else []
    free = lambda what, now_held: [n for n in names(what) if n not in now_held]
    rows = [(run, part, what.split(", held by")[0], t, free(what, held_now)) for run, part, what, t in waits]
    if again and any(f and mins(t) >= IDLE_MIN for *_, t, f in rows):
        again()
        later = locks(work)
        rows = [(run, part, what, t, [n for n in f if n not in later]) for run, part, what, t, f in rows]
    for run, part, what, t, f in rows:
        if f and mins(t) >= IDLE_MIN:
            out.append(f"WATCH[idle-{run}-{part}]: lock {'/'.join(f)} FREE while {run} {part} waits on {what} since "
                       f"{hm(t)} ({mins(t)} min): its gate's wait is stuck")
        elif mins(t) >= WAIT_MIN:
            out.append(f"WATCH[wait-{run}-{part}]: {run} {part} waits on {what} since {hm(t)} ({mins(t)} min)")
    return out
