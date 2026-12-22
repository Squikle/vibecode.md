"""The ship gate's hold (`REFERENCE.md`, "Hold"): a ship gate and any other gate never run their `heavy` parts
(a perf or GPU suite) at once; the gate begun first goes first.

- A ship gate is a whole `run` (not `--only`) of local `main`'s head: the merge gate. With a heavy part to run it holds
  `.work/ci/ship-gate` (`<sha8> <time>`, `pid <n>`, `begun <ns>`) from its start to its end, renewed each `TOUCH_S`;
  a second ship gate (main moved on) waits for it. Holding it, it first waits for each other gate with a heavy part
  begun before it (its ticket in `.work/ci/hold/`), at most `wait_minutes` (`gate_wait_minutes` with `--queue`), then
  `HELD`, nothing run.
- Any other gate with a heavy part keeps a ticket there from its start to its end. A ship gate begun at or before it
  holds its heavy parts: the run loop moves each to the end (`deferred`), then `pause` waits for the ship gate at most
  `wait_minutes` and the part runs as planned, or it is WAITED (never GREEN). `uncapped`, the wide rerun and the base
  check's runs of a heavy part wait the same way. A ship gate begun after it waits for it instead.
- A dead gate's marker or ticket (its pid gone: `gate_core.live`) holds nothing and is dropped at the next look.

Why (the source project): a lane's chained gates ran their browser suites inside a ship gate and starved its suite
into a 60-min timeout. Imports `gate_core` and `gate_slots`.

    kit gate hold      the ship gate running now, or "none"
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import os
import re
import threading
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves it off
import gate_core as core  # noqa: E402
import gate_queue  # noqa: E402
import gate_slots  # noqa: E402
import lock  # noqa: E402
from lock import check_stop, drop_if, hold_text, say, since, stamp  # noqa: E402

NAME, ROOM = "ship-gate", "hold"
BEGUN_LINE, PID_LINE = re.compile(r"^begun (\d+)$", re.M), re.compile(r"^pid (\d+)$", re.M)
BEGUN: list[int] = []  # this gate's start (ns) inside `hold`; empty outside one: any live ship gate holds


def heavy(parts: list[dict], skip=()) -> bool:
    """Whether a plan runs a heavy part on this machine (`skip`: the parts reused)."""
    return any(p.get("heavy") and not p.get("remote") and p["name"] not in skip for p in parts)


def ships(plan: dict, config: dict) -> bool:
    """A ship gate: a whole run (not `--only`) of local `main`'s head."""
    if plan["mode"] == "only":
        return False
    done = core.run(["git", "rev-parse", "-q", "--verify", f"refs/heads/{core.trunk(config['main'])}^{{commit}}"],
                    cwd=config["main"])
    return done.stdout.strip() == plan["sha"]


def marker(config: dict) -> str | None:
    """The live ship gate's marker text (another process's), or None; a dead one dropped on the way."""
    path = core.out_dir(config) / NAME
    text = hold_text(path)
    if not text and not path.exists():
        return None
    if not core.live(path, text):
        drop_if(path, text)
        return None
    pid = PID_LINE.search(text)
    return None if pid and int(pid.group(1)) == os.getpid() else text or "someone"


def holder(config: dict) -> str | None:
    """The ship gate holding this gate's heavy parts, `<sha8> since <time>`; None when none runs or it began after
    this gate (it waits for this one)."""
    text = marker(config)
    if not text:
        return None
    begun = BEGUN_LINE.search(text)
    if BEGUN and begun and int(begun.group(1)) > BEGUN[0]:
        return None
    return since(text)


def deferred(part: dict, config: dict) -> bool:
    """A heavy part held now: the run loop runs it after the rest."""
    if not part.get("heavy") or part.get("remote") or not (who := holder(config)):
        return False
    say(f"held: {part['name']} waits for the ship gate {who}; the other parts run first")
    return True


def pause(config: dict, end: float | None = None, tag: str = "") -> str | None:
    """Before a heavy part's run: while a ship gate holds this gate, wait; the WAITED words past `end` (monotonic;
    default `wait_minutes` from now), else None."""
    end = time.monotonic() + config["wait_minutes"] * 60 if end is None else end
    told = None
    while (who := holder(config)) is not None:
        if who != told:
            say(f"{tag}: held: waiting for the ship gate {who}")
            told = who
        left = end - time.monotonic()
        if left <= 0:
            return f"{config['wait_minutes']:g} min for the ship gate {who}"
        check_stop()
        time.sleep(min(lock.WAIT_S, left))
    return None


def before(config: dict) -> list[str]:
    """The live tickets of the gates begun before this one, oldest first: `<who> since <time>`."""
    room, mine, out = core.out_dir(config) / ROOM, f"{BEGUN[0]:020d}", []
    for p in sorted(room.iterdir()) if room.is_dir() else []:
        if p.name >= mine:
            break
        text = hold_text(p)
        if core.live(p, text):
            out.append(since(text))
        elif text:
            drop_if(p, text)
    return out


def wait(config: dict, end: float, minutes: float, look) -> None:
    """While `look()` names someone: said when it changes, a look each `WAIT_S`; `Held` past `end`."""
    told = None
    while who := look():
        if who != told:
            say(f"ship gate: waiting for {who}")
            told = who
        if time.monotonic() >= end:
            raise gate_queue.Held(f"{minutes:g} min waiting for {who}")
        check_stop()
        time.sleep(lock.WAIT_S)


def take(config: dict, sha: str, end: float, minutes: float) -> tuple[Path, str]:
    """The marker made for this ship gate, after any other ship gate's end."""
    path = core.out_dir(config) / NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    mine = f"{sha[:8]} {stamp()}\npid {os.getpid()}\nbegun {BEGUN[0]}"
    while True:
        wait(config, end, minutes, lambda: (m := marker(config)) and f"the ship gate {since(m)}")
        try:
            with open(path, "x", encoding="utf-8") as out:
                out.write(mine)
            return path, mine
        except FileExistsError:  # taken since the look: the next look says by whom
            time.sleep(lock.WAIT_S)


@contextmanager
def hold(config: dict, plan: dict, queue: bool = False, skip=()):
    """A gate run's block (`gate.py do_run`): a ship gate with a heavy part holds the marker, its first part after the
    gates begun before it; any other gate with one keeps its ticket. Both freed (only its own) on every way out."""
    BEGUN[:] = [time.time_ns()]
    stop, path, mine = threading.Event(), None, ""
    minutes = float(config.get("gate_wait_minutes", 300) if queue else config["wait_minutes"])
    try:
        if heavy(plan["parts"], skip):
            if ships(plan, config):
                path, mine = take(config, plan["sha"], time.monotonic() + minutes * 60, minutes)
            else:
                path = core.out_dir(config) / ROOM / f"{BEGUN[0]:020d}-{os.getpid()}"
                mine = f"gate-{plan['sha'][:8]} {stamp()}\npid {os.getpid()}"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(mine, encoding="utf-8")
            threading.Thread(target=gate_queue.touch, args=(path, stop), daemon=True).start()
            if path.name == NAME:
                end = time.monotonic() + minutes * 60
                wait(config, end, minutes, lambda: (b := before(config)) and
                     (f"1 gate that runs ({b[0]})" if len(b) == 1 else f"{len(b)} gates that run (first {b[0]})"))
        yield path
    finally:
        stop.set()
        if path and hold_text(path) == mine:  # a delete still refused after its tries: `holder` drops it once
            lock.drop(path)                    # this pid is gone; the gate's own result stands
        BEGUN.clear()


def main(argv: list[str]) -> int:
    """By hand: the ship gate running now, or `none`."""
    if argv:
        print("gate: hold takes no argument; fix: kit gate hold", file=sys.stderr)
        return 2
    text = marker(core.load(None))
    print(since(text) if text else "none")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
