"""`kit check`: the gate of one commit in a process of its own that outlives its caller, so nobody waits for it.

The wrapper holds `lock("check-<id>-<sha8>")` for its whole life: the lock, not a pid, says whether it lives. It writes
its end first and frees the lock after. For `main` it also publishes what passed, when the project wants that."""
import os
import sys
import time
from pathlib import Path

import common
from branch import records, shared, state

STARTS_S = 30  # for the wrapper to write its record
LOOK_S = 0.2  # a look by `common.locked` is over long before
GATE_S = 12 * 3600  # the gate ends its own waits long before
KEPT = 20  # finished gates of main


def check(batch: str) -> int:
    if batch == "main":
        head, tree = shared.sha("refs/heads/main"), common.main_checkout()
        _work_of_main(head)
    else:
        b = shared.need(batch, broken=True)  # a new gate writes a broken gate record anew
        if b["below"] in ("queued", "merged", "closed"):
            common.refuse(f"nothing to gate: {batch} is {b['below']}", f"kit batch {batch}")
        head, tree = shared.tip(b), Path(b["tree"])
        shared.stands(batch, tree, head)
        if not head or shared.in_main(head):
            common.refuse(f"nothing to gate: {batch} has no commit of its own", "commit first")
    if not launch(batch, head, tree):
        return 1
    print(f"CHECKING {batch} head={head[:12]}")
    shared.tick()
    return 0


def launch(batch: str, head: str, tree: Path) -> bool:
    """Starts the wrapper and waits for its record. Not when the head has passed, nor when one is at work."""
    if (batch != "main" and passed(batch, head)) or _at_work(_lock(batch, head)):
        return True
    path = _record(batch)
    before = _old(batch)
    log = path.with_name(f"check-{batch}.log")
    log.parent.mkdir(parents=True, exist_ok=True)
    common.detach([*common.kit_cmd(), "check", batch, "--wrapper", head], cwd=tree, log=log)
    end = time.monotonic() + STARTS_S
    while time.monotonic() < end:
        now = _old(batch)
        if now and now != before and now["head"] == head:
            return True
        time.sleep(0.1)
    print(f"gate: the gate of {batch} did not start; fix: read {log}", file=sys.stderr)
    return False


def _at_work(lock: str) -> bool:
    """Asked twice: a mere look takes the lock too, and a gate left out for one would be started by nobody."""
    return common.locked(lock) and (time.sleep(LOOK_S) or common.locked(lock))


def _from(batch: str, head: str) -> str:
    return state.based(common.read(shared.folder(batch) / "ready.json"), head, common.OF)


def passed(batch: str, head: str) -> bool:
    found = state.counted(head, True, _from(batch, head))
    return bool(found) and found["verdict"] in state.PASS


def wrapper(batch: str, head: str) -> int:
    try:
        with common.lock(_lock(batch, head)):
            _run(batch, head)
    except common.Held:  # another one gates this head
        return 0
    shared.tick()
    return 0


def _run(batch: str, head: str) -> None:
    path, old = _record(batch), _old(batch) or {}
    mine = {"id": batch, "head": head, "base": None, "pid": os.getpid(), "at": shared.now(), "exit": None, "line": ""}
    if batch == "main":
        mine |= {"base": _base_of_main(head, old), "shipped": old.get("shipped"), "ship_error": None,
                 "done": old.get("done", [])}
    with common.lock(f"gate-{batch}"):
        common.write(path, mine)
    try:
        if batch == "main" and _green(mine["done"], head):
            code, line = 0, old.get("line", "")
        else:
            # said aloud for a job too: its own ci.json could name another
            base = mine["base"] if batch == "main" else _from(batch, head)
            code, line = _gate(head, base, again=batch == "main")
        mine |= {"exit": code, "line": line}
        if batch == "main":
            _enter(mine)
    except Exception as e:
        mine |= {"exit": 2, "line": f"kit check: {e}"}
        _end(path, mine)
        raise
    _end(path, mine)
    if batch == "main" and _green(mine["done"], head) and common.owner("ship") == "auto" \
            and shared.sha("refs/remotes/origin/main"):
        done = shared.kit("gate", "ship", head, timeout=3600)
        if done.returncode != 3:  # 3: main moved on before its deploy, or the owner is asked first (`missing.py`): the next one ships
            mine |= {"ship_error": shared.said(done)} if done.returncode else {"shipped": head}
        _end(path, mine)


def _gate(head: str, base: str | None, again: bool) -> tuple[int, str]:
    """(exit, its GATE line). One of this head that runs already: its end is waited for. It may have been started with
    another base, so ours runs after it for main (`again`), and for a job when its pass does not count; what it proved is reused."""
    run = ["gate", *shared.of(), "run", head, "--queue", *(["--base", base] if base else [])]
    for last in (False, True):
        done = shared.kit(*run, timeout=GATE_S, cwd=os.getcwd())
        if done.returncode != 4:
            break
        done = shared.kit("gate", *shared.of(), "wait", head, timeout=GATE_S, cwd=os.getcwd())
        if last or not (again or state.result(head, True) and not state.counted(head, True, base)):
            break
    lines = [x for x in done.stdout.splitlines() if x.startswith("GATE ")]
    return done.returncode, lines[-1] if lines else shared.said(done)


def _end(path: Path, mine: dict) -> None:
    """Only while the record is still its own: a newer gate may have written there."""
    with common.lock(f"gate-{mine['id']}"):
        now = _old(mine["id"])
        if now and (now["head"], now.get("pid")) == (mine["head"], mine["pid"]):
            common.write(path, mine)


def _enter(mine: dict) -> None:
    """A finished gate of main goes into `done`: the newest 20, and always the newest that passed."""
    found = state.result(mine["head"], True)
    if not found or found["verdict"] not in (*state.PASS, "NEW-RED") or found["at"] < records.seconds(mine["at"]):
        return
    done = [*mine["done"], {"head": mine["head"], "base": mine["base"], "verdict": found["verdict"],
                            "at": shared.now()}]
    older, newest = done[:-KEPT], done[-KEPT:]
    good = [] if any(x["verdict"] in state.PASS for x in newest) else [x for x in older if x["verdict"] in state.PASS]
    mine["done"] = [*good[-1:], *newest]


def _green(done: list[dict], head: str) -> bool:
    """The newest gate of `head` passed."""
    return next((x["verdict"] in state.PASS for x in reversed(done) if x["head"] == head), False)


def _work_of_main(head: str) -> None:
    shipped = shared.sha("refs/remotes/origin/main")
    if shipped == head:
        common.refuse(f"nothing to gate: main at {head[:12]} is published", "merge a batch first")
    done = (_old("main") or {}).get("done", [])
    if _green(done, head) and not (shipped and common.owner("ship") == "auto"):
        common.refuse(f"nothing to gate: main at {head[:12]} has passed", f"on the owner's word the coordinator runs: kit gate ship {head[:12]} --words \"<their words>\"")


def _base_of_main(head: str, old: dict) -> str | None:
    """What this gate measures from: all that is not published, else all since the last gate that passed, else the
    oldest merge of the kit. None: the gate's own, the first parent."""
    if shipped := shared.sha("refs/remotes/origin/main"):
        return shipped
    if good := [x["head"] for x in old.get("done", []) if x["verdict"] in state.PASS and x["head"] != head]:
        return good[-1]
    found = [records.whole(p, "merged") for p in common.work().glob("*/merged.json")]
    merged = {x["merge"] for x in found if x and x.get("by") == "kit"}
    line = shared.git("rev-list", "--first-parent", "--reverse", "refs/heads/main").stdout.split()
    return next((shared.sha(f"{x}^1") for x in line if x in merged), None) or shared.sha(f"{head}^1")


def _lock(batch: str, head: str) -> str:
    return f"check-{batch}-{head[:8]}"


def _record(batch: str) -> Path:
    return common.work() / "kit" / "main-gate.json" if batch == "main" else shared.folder(batch) / "gate.json"


def _old(batch: str) -> dict | None:
    """The record as it stands; None also when it cannot be read: the next one is written over it."""
    return records.whole(_record(batch), "main-gate" if batch == "main" else "gate")
