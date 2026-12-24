"""One walk at a time on this machine, in the order they came. It imports nothing of the kit.

Each waiter holds a ticket, a file whose name begins with the time it came, and takes `run.lock` only when no older ticket is
held. The system frees both when their process dies, so nothing goes by a process number or by age. Each turn is a line in `queue.log`."""
import contextlib
import json
import os
import time

from walk_copy import _grab, _take, grabbed

STALL_S = 75 * 60  # nothing moved for so long: a waiter leaves. A walk has no limit as a whole, only each of its steps
POLL_S = 2
NEW_S = 5  # a ticket this young may be one that its waiter is about to lock
LOG_KB = 256


def _drop(ticket):
    """Windows deletes no file that another walk reads at this moment. One that stays is nobody's: `_ahead` takes it away."""
    for _ in range(20):
        with contextlib.suppress(PermissionError):
            return ticket.unlink(missing_ok=True)
        time.sleep(0.05)


def _ahead(queue, mine):
    """The live waiters before `mine`, the oldest first. The ticket of a dead one goes away."""
    live = []
    for ticket in sorted(queue.glob("*.json")):
        if ticket.name >= mine:
            break
        with contextlib.suppress(OSError, ValueError):
            said = json.loads(ticket.read_text(encoding="utf-8") or "{}")
            with grabbed(ticket) as free:
                dead = free and time.time() - ticket.stat().st_mtime > NEW_S
            if dead:
                ticket.unlink()
            else:
                live.append(said)
    return live


def _log(folder, line):
    path = folder / "queue.log"
    with contextlib.suppress(OSError):
        if path.is_file() and path.stat().st_size > LOG_KB * 1024:
            path.write_bytes(path.read_bytes()[-LOG_KB * 512:].split(b"\n", 1)[-1])
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")


@contextlib.contextmanager
def turn(folder, who, same=None, say=print, sleep=time.sleep, now=time.monotonic):
    """Yields ("", "") once it is this walk's turn, else ("covered" | "stalled", why). `same`: walks with the same word do the same
    work, so one leaves when another of them still waits."""
    queue = folder / "queue"
    queue.mkdir(parents=True, exist_ok=True)
    mine = queue / f"{time.time_ns():020d}-{os.getpid()}.json"
    start = since = now()
    seen = said = None
    with contextlib.ExitStack() as held:
        ticket = open(mine, "w+b")  # noqa: SIM115
        held.callback(_drop, mine)
        held.callback(ticket.close)  # first: Windows does not delete an open file
        ticket.write(json.dumps({"who": who, "same": same}).encode()), ticket.flush()
        while not _grab(ticket):  # somebody looks at it at this moment
            time.sleep(0.01)
        end = "", ""
        while True:
            ahead = _ahead(queue, mine.name)
            if same and any(x.get("same") == same for x in ahead):
                end = "covered", f"another walk of {who} waits already, and it takes this state along"
                break
            if not ahead and _take(held, folder / "run.lock"):
                (folder / "holder.txt").write_text(who, encoding="utf-8")
                break
            holder = _holder(folder)
            if (holder, len(ahead)) != seen:
                seen, since = (holder, len(ahead)), now()
            if now() - since >= STALL_S:
                end = "stalled", f"nothing moved for {STALL_S // 60} min: {holder} has the turn, {len(ahead)} more wait before this one"
                break
            if said != (line := f"{holder} has the turn, {len(ahead)} more wait before this one"):
                say(said := line)
            sleep(POLL_S)
        _log(folder, f"{who} {'took' if not end[0] else 'left'} waited {int(now() - start)}s {end[1]}".rstrip())
        ticket.close(), _drop(mine)
        yield end


def _holder(folder):
    try:
        return (folder / "holder.txt").read_text(encoding="utf-8") or "another walk"
    except OSError:
        return "another walk"
