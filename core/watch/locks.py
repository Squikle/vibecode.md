"""The machine's locks and test slots, the test parts that wait for one, and test runs that died."""
import re

import common
from tick import facts
from watch.eyes import gate as modules
from watch.machine import mtime

HOLD_S, HOG_S = 120 * 60, 30 * 60  # a whole test run ends under the first; whoever is none keeps the test runs waiting
SLOT_S = 45 * 60  # a slot is held and its run writes nothing for so long
WAIT_S, FREE_S = 60 * 60, 3 * 60  # a part that waits is told after the first; one whose lock is free after the second
DEAD_S = 24 * 3600
HOLD = re.compile(r"(\S+) (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)")
GATE = re.compile(r"gate-([0-9a-f]{8})")
SAID = re.compile(r"(.+?): (?:held: )?waiting for (.+)")
LINE = ("gate", "ship gate")  # these wait for the run's own turn, and are no part of it
BRANCH = re.compile(r"^branch (\S+)\s*$", re.M)


def _held(lock, path):
    """(who, since, text) of a hold that lives, else None: whoever wants it next takes a dead one over."""
    text = lock.hold_text(path)
    m = HOLD.match(text)
    if not m or lock.gone(text, mtime(path)):
        return None
    return m[1], facts.seconds(m[2]), text


def wrote(run, since):
    """When this test run last wrote to one of its logs, but not before `since`."""
    folder = common.work() / "ci" / run
    return max([since, *(mtime(x) for x in (folder.iterdir() if folder.is_dir() else ()))])


def holds(w):
    lock, = modules("lock")
    out = []
    for path in sorted(common.work().glob("*.lock")):
        if not (one := _held(lock, path)):
            continue
        who, since, text = one
        gate, pid = GATE.fullmatch(who), lock.PID.search(text)
        if w.now - since < (HOLD_S if gate else HOG_S):
            continue
        by = (f"the test run of {w.job(gate[1])}; it hangs: kit gate cancel {gate[1]}" if gate else
              f"{who}{f' (process {pid[1]})' if pid else ''}, which is no test run of a job, and the test runs wait behind it")
        out.append({"key": f"lock-{path.stem}-{_plain(who)}", "since": since, "mark": str(int(since)), "tell": True,
                    "what": f"the lock {path.stem} is held since {w.clock(since)} by {by}"})
    for path in sorted((common.work() / "ci" / "gate").glob("slot*")):
        one = _held(lock, path)
        gate = GATE.fullmatch(one[0]) if one else None
        if not gate:
            continue
        since = one[1]
        last = wrote(gate[1], since)
        if w.now - last >= SLOT_S:
            out.append({"key": f"slot-{gate[1]}", "since": since, "mark": str(int(since)), "tell": True,
                        "what": f"the test run of {w.job(gate[1])} holds a slot since {w.clock(since)} and has written nothing since "
                                f"{w.clock(last)}; it hangs: kit gate cancel {gate[1]}"})
    return out


def waits(w):
    core, lock = modules("gate_core", "lock")
    out = []
    for pid in sorted((common.work() / "ci").glob("*/gate.pid")):
        run, log = pid.parent.name, pid.parent / "gate.log"
        if not core.live(pid, lock.hold_text(pid)):
            continue
        for part, what in _open((common.read(log) or "").splitlines()).items():
            names, _, holder = what.partition(", held by ")
            key = f"{run}-{_plain(part)}"
            began = w.first(f"wait-{key}", names, mtime(log))["at"]
            who = w.job(run[:8]) + (": the test run" if part in LINE else f": its test part {part}")
            free = [x for x in names.split(" or ") if holder and re.fullmatch(r"[\w.-]+", x) and not (common.work() / f"{x}.lock").exists()]
            if free and w.now - w.first(f"stuck-{key}", free[0])["at"] >= FREE_S:  # between two runs it is free for a moment
                out.append({"key": f"stuck-{key}", "since": began, "mark": str(int(began)), "tell": True,
                            "what": f"{who} waits for {free[0]} since {w.clock(began)}, which is free; it hangs: kit gate cancel {run[:8]}"})
            else:
                out.append({"key": f"wait-{key}", "since": began, "mark": str(int(began)), "tell": part not in LINE and w.now - began >= WAIT_S,
                            "what": f"{who} waits for {names} since {w.clock(began)}" + (f", held by {_people(w, holder)}" if holder else "")})
    return out


def _open(lines):
    """{part: what it waits for}: its last word on that, until its command starts."""
    said = {}
    for line in lines:
        if line.startswith("$ "):
            said = {k: v for k, v in said.items() if k not in (*LINE, line[2:].strip())}
        elif line.startswith("gate slot taken"):
            said.pop("gate", None)
        elif m := SAID.fullmatch(line.strip()):
            said[m[1]] = m[2]
    return said


def dead(w):
    """A run started by hand that ended with no result. One of a job or of `main` the tick starts anew by itself."""
    core, ship, lock = modules("gate_core", "gate_ship", "lock")
    branches = {x["branch"] for x in w.b} | {"main"}
    heads = {(x or "")[:8] for x in (w.b.main.get("head"), *(x["head"] for x in w.b))}
    out = []
    for pid in sorted((common.work() / "ci").glob("*/gate.pid")):
        folder, text, began = pid.parent, lock.hold_text(pid), mtime(pid)
        path, on, sha = folder.with_name(f"{folder.name}.json"), BRANCH.search(text), folder.name[:8]
        if w.now - began > DEAD_S or not folder.name.endswith(".only") and (sha in heads or on and on[1] in branches):
            continue
        if core.live(pid, text) or core.named(folder, path) or (folder / "stop").exists() or ship.cancelled(folder, path, sha):
            continue
        out.append({"key": f"gate-{folder.name}", "since": began, "mark": str(int(began)), "tell": True,
                    "what": f"the test run of {w.job(sha)} that began at {w.clock(began)} died with no result; start it again. Its log: {folder / 'gate.log'}"})
    return out


def _people(w, holder):
    """`gate-<commit> since <time>` in words."""
    said = GATE.sub(lambda m: f"the test run of {w.job(m[1])}", holder)
    return re.sub(r"since (\d{4}\S+T\d\d:\d\d:\d\d)", lambda m: f"since {w.clock(facts.seconds(m[1]))}", said)


def _plain(text):
    return re.sub(r"[^\w.-]+", "-", text)[:40]
