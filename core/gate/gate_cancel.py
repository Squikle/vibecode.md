"""`kit gate cancel <sha>`: a live gate of the sha (`<sha8>`, `<sha8>.only`) killed with its process tree, every hold
stamped with its pid freed, and its run marked.

- **Holds:** each file a gate stamps `<who> <time>` then `pid <n>`: the slots `<out>/*/slot*` (`gate_slots.Slot`),
  the ship gate's marker (`gate_hold.NAME`), the urgent gate's hold (`gate_queue.URGENT_NAME`), its tickets in the
  hold room (`gate_hold.ROOM`) and the gate line (`<out>/line/`), a lock of the main tree's `.work/` (`*.lock`) that
  names the pid. Each dropped only while it is still the gate's (`lock.drop_if`); another gate's, whatever its pid's
  digits, stays.
- **Mark:** `<run>/cancelled` (`gate_ship.CANCELLED`: `by`, `at`, `ship`, `pid` lines) and one line in
  `<out>/cancel.log`. No `<sha8>.json` is written. `gate.pid` stays, naming the dead pid: `status` and `wait` say
  `CANCELLED` (`gate_ship.cancelled`); the next `run` of the sha removes the mark (`take`).
- A gate that already ended, or none: `status`'s lines, nothing changed.

Why (the source project): a gate started on the wrong head held a gate slot and the ship gate's marker for its whole
run; killing its pid by hand left its slot and tickets to their stale age, and its run read DEAD, not why."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import getpass
import os
import subprocess
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves it off
import gate_core as core  # noqa: E402
import gate_hold  # noqa: E402
import gate_queue  # noqa: E402
import gate_ship  # noqa: E402
from lock import alive, drop_if, hold_text  # noqa: E402

LOG = "cancel.log"
ASK_S = 10


def run(args: list[str], timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False,
                          creationflags=core.NO_WINDOW)  # a caller with no console: no window


def children(pid: int) -> list[int]:
    """`pid`'s descendants on posix (`ps -eo pid=,ppid=`), the deepest last."""
    table = [line.split() for line in RUN(["ps", "-eo", "pid=,ppid="]).stdout.splitlines()]
    kids, todo = [], [pid]
    while todo:
        parent = todo.pop()
        found = [int(p) for p, pp in (x for x in table if len(x) == 2) if int(pp) == parent]
        kids += found
        todo += found
    return kids


def kill_tree(pid: int) -> None:
    """The gate and every process under it: `taskkill /T /F` on Windows. Else the gate is asked to end (`SIGTERM`), as only
    it knows what its ended parts left running (`gate_core.LEFT`); after `ASK_S` each one is `SIGKILL`ed, parent first."""
    if core.WINDOWS:
        RUN(["taskkill", "/PID", str(pid), "/T", "/F"])
        return
    import signal
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    end = time.monotonic() + ASK_S
    while alive(pid):
        if time.monotonic() > end:
            break
        time.sleep(0.1)
    else:
        return
    for p in [pid, *children(pid)]:
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass


KILL, RUN = kill_tree, run  # the tests' seams


def holds(config: dict) -> list[Path]:
    """Every file a gate may hold, its own or not: the slots, the ship marker, the hold and line tickets, the locks."""
    out, work = core.out_dir(config), core.home(config) / ".work"
    rooms = sorted(p for p in out.iterdir() if p.is_dir()) if out.is_dir() else []
    slots = [s for room in rooms for s in sorted(room.glob("slot*"))]
    tickets = [t for room in (gate_hold.ROOM, "line") if (out / room).is_dir() for t in sorted((out / room).iterdir())]
    return [*slots, out / gate_hold.NAME, out / gate_queue.URGENT_NAME, *tickets, *(sorted(work.glob("*.lock")) if work.is_dir() else [])]


def free(config: dict, pid: int) -> list[str]:
    """Each hold of the gate `pid` (its `pid <n>` line), freed while still its own: their names."""
    freed = []
    for path in holds(config):
        text = hold_text(path)
        if (got := core.PID.search(text)) and int(got.group(1)) == pid and drop_if(path, text):
            freed.append(path.name if path.parent.name in (core.out_dir(config).name, ".work")
                         else f"{path.parent.name}/{path.name}")
    return freed


def who() -> str:
    return f"{os.environ.get('OPENCODE_SESSION_ID') or 'no session'} ({getpass.getuser()})"


def cancel(config: dict, sha: str, by: str | None = None, clock=time.time) -> tuple[str, int]:
    """Each live gate of `sha` cancelled: one `CANCELLED` line each, exit 0. None lives: `status`'s lines.
    A process not known to be the gate is left alone, exit 1."""
    out, by = core.out_dir(config), by or who()
    live = [n for n in (sha[:8], sha[:8] + ".only") if gate_ship.running(out / n, out / f"{n}.json")]
    if not live:
        return gate_ship.status(config, sha)
    lines, code = [], 0
    for name in live:
        folder = out / name
        pid = int(core.PID.search(hold_text(folder / "gate.pid")).group(1))
        if core.STARTED(pid) is None:  # known, it is older than the mark (`core.runs`)
            lines.append(f"GATE {sha[:8]} NOT CANCELLED: when process {pid} began cannot be read, so it may be another "
                         f"program with the gate's number; nothing was ended: look at it, then end it by hand ({folder})")
            code = 1
            continue
        ship = (got := core.PID.search(hold_text(out / gate_hold.NAME))) is not None and int(got.group(1)) == pid
        KILL(pid)
        freed, at = free(config, pid), int(clock())  # whole seconds: the mark's `at` and the line's stamp agree
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(at))
        (folder / gate_ship.CANCELLED).write_text(f"by {by}\nat {at}\nship {'yes' if ship else 'no'}\npid {pid}\n",
                                                  encoding="utf-8")
        with open(out / LOG, "a", encoding="utf-8") as log:
            log.write(f"{stamp} {name} pid {pid} by {by} ship-gate {'yes' if ship else 'no'} "
                      f"freed {', '.join(freed) or 'none'}\n")
        lines.append(f"GATE {sha[:8]} CANCELLED: by {by} at {stamp[11:]}, pid {pid} killed, "
                     f"{len(freed)} holds freed{' (the ship gate)' if ship else ''} (logs: {folder}). "
                     "The tick runs the gate of a job once more by itself; kit drop <job> stops the job")
    return "\n".join(lines), code
