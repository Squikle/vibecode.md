"""The gate slots and their line (`kit gate run`, `--queue`, `--urgent`): a whole gate's slot, its ticket's place,
the urgent gate's hold and `status`'s line of them."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import gate_core as core
import lock
from gate_slots import Slot, loads
from lock import TOUCH_S, check_stop, drop_if, hold_text, say, since, stamp

# ---------------------------------------------------------------- gate slots and the gate line
# A whole gate (not `--only`) with a part that loads this machine (`loads`) runs in one of `gate_slots` (2) slots,
# `.work/ci/gate/slot<k>`, from its first part to its end. Why (the source project, 713 gates, UNVERIFIED): a whole
# gate took a median 31 min alone, 36 beside 1 other gate, 54 beside 2: 3 at once end no more gates an hour than 2,
# with more load reds. With `--queue` a gate waits in the line `.work/ci/line/` (a ticket `<rank>-<start ns>-<pid>`:
# `0` a ship gate, `1` the urgent gate, `2` any other, each rank first come first; a dead gate's ticket dropped),
# says its place when it changes, at most `gate_wait_minutes` (300), and leaves it once it has its slot; without
# `--queue`, all slots taken is `HELD`, exit 3, nothing run. 0 slots: off. A ticket of a gate begun before the ranks
# (`<start ns>-<pid>`) sorts after `0` and before `1`: the old gate waits for a ship gate, an urgent gate waits for it.

REFUSED_S = 60  # a dead urgent gate's hold that cannot be deleted (a program has it open) is tried this long
EXIT_HELD = 3  # `run` held (slots full, no --queue, or the line's limit) or stopped by a newer head


class Held(Exception):
    """Every gate slot taken and no `--queue`, or `gate_wait_minutes` in the line: no part ran."""


def needs_slot(plan: dict) -> bool:
    return plan["mode"] != "only" and any(loads(p) for p in plan["parts"])


class Line:
    """This gate's ticket in the gate line; `ahead` is the live tickets older than it, oldest first."""

    def __init__(self, config: dict, who: str, ship: bool = False):
        self.room = core.out_dir(config) / "line"
        rank = "0" if ship else "1" if URGENT.is_set() else "2"
        self.path = self.room / f"{rank}-{time.time_ns():020d}-{os.getpid()}"
        self.who = who

    def join(self) -> None:
        self.room.mkdir(parents=True, exist_ok=True)
        self.path.write_text(f"{self.who} {stamp()}\npid {os.getpid()}", encoding="utf-8")

    def ahead(self) -> list[str]:
        out = []
        for p in sorted(self.room.iterdir()):
            if p.name >= self.path.name:
                break
            text = hold_text(p)
            if core.live(p, text):
                out.append(since(text))
            elif text:
                drop_if(p, text)
        return out

    def leave(self) -> None:
        lock.drop(self.path)


def touch(path: Path, stop: threading.Event) -> None:
    """A held gate slot's time renewed: a gate longer than `SLOT_STALE_S` is never taken for dead."""
    while not stop.wait(TOUCH_S):
        try:
            os.utime(path)
        except OSError:
            pass


@contextmanager
def gate_turn(config: dict, sha: str, need: bool, queue: bool, ship: bool = False):
    """A gate slot held while the block runs (it answers the slot's path), None when not `need`ed or 0 slots. The
    ticket leaves the line once the slot is held; both are gone on every way out (only its own slot)."""
    limit = int(config["gate_slots"])
    if not need or limit <= 0:
        yield None
        return
    slot, start, told = Slot(config, "gate", limit, f"gate-{sha[:8]}", "gate"), time.monotonic(), None
    line, stop = Line(config, slot.who, ship), threading.Event()
    slot.room.mkdir(parents=True, exist_ok=True)
    line.join()
    try:
        while True:
            before, others = line.ahead(), slot.holders()  # the line first: a gate that moves on is in one of them
            if len(before) < limit - len(others) and slot.try_take():
                break
            held = f"{len(others)} of {limit} gate slots taken" + (f" ({', '.join(others)})" if others else "")
            if not queue:
                raise Held(f"{held}; run again after them, or with --queue to wait in the line")
            if (now := f"queued: place {len(before) + 1} in the gate line, {held}") != told:
                say(now)  # before the limit: a gate held at its first look still says it queued (`Slot.take` too)
                told = now
            waited = (time.monotonic() - start) / 60
            if waited >= float(config["gate_wait_minutes"]):
                raise Held(f"{waited:.0f} min in the gate line, {held}")
            check_stop()
            time.sleep(lock.WAIT_S)
        line.leave()  # a gate in both counts twice: the next one would wait beside a free slot
        if told:
            say(f"gate slot taken after {(time.monotonic() - start) / 60:.1f} min")
        threading.Thread(target=touch, args=(slot.path, stop), daemon=True).start()
        yield slot.path
    finally:
        stop.set()
        line.leave()
        slot.release()


def gate_view(config: dict) -> str:
    """`status`'s last line: the gate slots' holders, the live tickets in the line in their order, the urgent gate."""
    limit = int(config["gate_slots"])
    if limit <= 0:
        return "gate slots: off"
    held = Slot(config, "gate", limit, "", "gate").holders()
    room, waiting, path = core.out_dir(config) / "line", [], core.out_dir(config) / URGENT_NAME
    for p in sorted(room.iterdir()) if room.is_dir() else []:
        if core.live(p, text := hold_text(p)):
            waiting.append(since(text))
    return (f"gate slots: {len(held)} of {limit} taken" + (f" ({', '.join(held)})" if held else "")
            + f"; line: {len(waiting)} waiting" + (f" ({', '.join(waiting)})" if waiting else "")
            + (f"; urgent: {urgent_words(hot)}" if core.live(path, hot := hold_text(path)) else ""))


# ---------------------------------------------------------------- the urgent gate
# `run --urgent --why "<reason>"` (`--queue` implied): its ticket ranks `1`, after a ship gate's `0`, before every
# other gate's `2` whatever its start; a ship gate begun before it still holds its heavy parts (`gate_hold.py`). One
# at a time: `.work/ci/urgent` (`<who> <time>`, `pid <n>`, `why <reason>`); a second while it lives is `HELD`, exit 3,
# a dead one's taken over. Each reason goes to `.work/ci/urgent.log`. Why (the source project): a fix the whole team
# waits on queued behind lane gates begun before it.

URGENT_NAME, URGENT_LOG = "urgent", "urgent.log"  # in `.work/ci/`: the urgent gate's hold, every urgent gate's reason
URGENT = threading.Event()  # set while this gate is the urgent one: its ticket ranks `1`


class Taken(Held):
    """`--urgent` while another urgent gate lives: refused at the start, no part run (exit 3)."""

    def __init__(self, holder: str):
        super().__init__(f"an urgent gate runs ({urgent_words(holder)}); one at a time: run again after it, or "
                         "without --urgent")


def urgent_words(text: str) -> str:
    """An urgent hold's `<who> since <time>: <why>`."""
    why = next((x[4:] for x in text.splitlines() if x.startswith("why ")), "")
    return since(text) + (f": {why}" if why else "")


@contextmanager
def urgent(config: dict, sha: str, why: str | None):
    """While the block runs this gate's ticket ranks `1` (`URGENT`), when `why` is given. The hold is taken with `x`;
    a dead holder's dropped, a live one's refused (`Taken`), and so is a dead one's that Windows will not let go for
    `REFUSED_S`; freed after while still its own."""
    if why is None:
        yield
        return
    why, out = " ".join(why.split()), core.out_dir(config)
    path, mine = out / URGENT_NAME, f"gate-{sha[:8]} {stamp()}\npid {os.getpid()}\nwhy {why}"
    out.mkdir(parents=True, exist_ok=True)
    end = time.monotonic() + REFUSED_S
    while True:
        try:
            with open(path, "x", encoding="utf-8") as hold:
                hold.write(mine)
            break
        except FileExistsError:
            other = hold_text(path)
            if core.live(path, other) or time.monotonic() >= end:
                raise Taken(other) from None
            if not drop_if(path, other):
                time.sleep(1)
    with open(out / URGENT_LOG, "a", encoding="utf-8") as log:
        log.write(f"gate-{sha[:8]} {stamp()} why {why}\n")
    say(f"urgent: this gate goes first in the gate line, after a ship gate ({why})")
    URGENT.set()
    try:
        yield
    finally:
        URGENT.clear()
        drop_if(path, mine)
