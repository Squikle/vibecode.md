"""The gate's run loop (`gate.py do_run`; `REFERENCE.md`, "Lines"): each machine's parts in a line of their
own, and each part's runs alone (`gate_reds.rerun`, a wide break's quiet retry first) right after its own first pass
in that line, never after every part's first pass.

- Each other machine (a `host`'s parts, `hosts.py`; the old `remote`'s) is one thread: its parts one after the
  other in the plan's order.
- This machine is the other line: its parts in the plan's order, a heavy part a ship gate holds last (`gate_hold`).
- A reused part (`gate_cache`) is answered as stored, then judged as any part.
- It only orders the runs: the base check and `uncapped` stay after all parts (`gate_reds.judged`; the base check
  weighs the gate's minutes), the verdict is `gate_reds.verdict`'s. With no remote part the parts run in today's
  order, one line.

Why (the source project): every rerun waited for the last first pass, the second machine's for this one's browser
suite: 21-25 min of wall time per whole gate. Imports `gate_hold`, `gate_part` and `gate_reds`.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import threading
from pathlib import Path

import gate_core as core
import gate_hold
import gate_part
import gate_reds
from lock import check_stop


def wait(thread: threading.Thread) -> None:
    while thread.is_alive():
        thread.join(core.POLL_S)  # Windows wakes no longer wait on Ctrl+C


def run(plan: dict, config: dict, tree: Path, logs: Path, known: list[dict], hits: dict, parts: list[dict]) -> None:
    """Every planned part once, in its machine's line, its runs alone right after its first pass; `parts` refilled in
    the plan's order as each one ends, so a `Stopped` keeps the parts run so far. A line's `Stopped` or crash is
    raised here once both lines ended (a part running there finishes first: never killed)."""
    sha, order, done, guard, failed = plan["sha"], [p["name"] for p in plan["parts"]], {}, threading.Lock(), []

    def one(p: dict) -> None:
        check_stop()
        got = hits.get(p["name"]) or gate_part.run_part(p, config, tree, logs, sha)
        gate_reds.rerun([got], plan["parts"], config, tree, logs, sha, known)
        with guard:
            done[p["name"]] = got
            parts[:] = [done[n] for n in order if n in done]

    def line(todo: list[dict]) -> None:
        try:
            for p in todo:
                one(p)
        except BaseException as e:  # its `Stopped` or crash, raised by the gate's own thread
            failed.append(e)

    away = [p for p in plan["parts"] if p.get("remote") and p["name"] not in hits]
    machines: dict[str, list[dict]] = {}
    for p in away:
        machines.setdefault(p.get("host") or "", []).append(p)
    threads = [threading.Thread(target=line, args=(todo,), daemon=True) for todo in machines.values()]
    for thread in threads:
        thread.start()
    try:
        later = []  # a heavy part a ship gate holds: after the rest (`gate_hold.py`)
        for p in plan["parts"]:
            if p in away:
                continue
            if p["name"] not in hits and gate_hold.deferred(p, config):
                later.append(p)
                continue
            one(p)
        for p in later:
            one(p)
        for thread in threads:
            wait(thread)
    except BaseException as e:
        if isinstance(e, KeyboardInterrupt):  # the gate ends now: the other lines' commands too
            core.end_started()
        for thread in threads:
            wait(thread)
        raise
    if failed:
        raise failed[0]
