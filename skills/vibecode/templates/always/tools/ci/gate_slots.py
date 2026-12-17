"""Who may run now (`gate.py`): the CPU and software slots, the gate slots and their line, stop-older, the
precheck, the busy check and a sha's exported tree."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import os
import re
import shutil
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import gate_core as core
import lock
from lock import TOUCH_S, check_stop, drop_if, hold_text, say, since, stamp


def loads(part: dict) -> bool:
    """Whether a part loads this machine: any local part not marked `light` (a type check, a lint)."""
    return not part.get("remote") and not part.get("light")


def software(part: dict) -> bool:
    return not part.get("remote") and part.get("renderer") == "software"


class Slot:
    """One of `limit` slots in `.work/ci/<room>/` (the CPU admission above), held while a part runs. Held back (all
    taken, or the CPU at `top` while another runs), it tries again each `WAIT_S` until `end` (WAITED)."""

    def __init__(self, config: dict, room: str, limit: int, who: str, tag: str, top: float | None = None):
        self.room, self.what, self.limit, self.top = core.out_dir(config) / room, room, int(limit), top
        self.who, self.tag, self.wait_m = who, tag, config["wait_minutes"]
        self.path, self.mine = None, ""

    def holders(self) -> list[str]:
        """The live slots' `<who> since <time>`, a dead gate's slot dropped on the way."""
        out = []
        for k in range(1, self.limit + 1):
            path = self.room / f"slot{k}"
            text = hold_text(path)
            if not path.exists():
                continue
            if core.live(path, text):
                out.append(since(text))
            else:
                drop_if(path, text)
        return out

    def try_take(self) -> bool:
        mine = f"{self.who} {stamp()}\npid {os.getpid()}"
        for k in range(1, self.limit + 1):
            path = self.room / f"slot{k}"
            try:
                with open(path, "x", encoding="utf-8") as out:
                    out.write(mine)
            except FileExistsError:
                continue
            self.path, self.mine = path, mine
            return True
        return False

    def take(self, end: float) -> str | None:
        self.room.mkdir(parents=True, exist_ok=True)
        seen = None
        while True:
            others = self.holders()
            if len(others) >= self.limit:
                where = f"{len(others)} of {self.limit} {self.what} slots"
            elif self.top is not None and others and (cpu := core.CPU()) >= self.top:
                where = f"the CPU under {self.top:g}% (it is {cpu:.0f}% with {len(others)} other run{'s' * (len(others) > 1)})"
            elif self.try_take():
                return None
            else:  # taken since the look: the next look says
                where = f"{len(others)} of {self.limit} {self.what} slots"
            if (where.split(" (")[0], others) != seen:
                say(f"{self.tag}: waiting for {where}" + (f", held by {' and '.join(others)}" if others else ""))
                seen = (where.split(" (")[0], others)
            left = end - time.monotonic()
            if left <= 0:
                return f"{self.wait_m:g} min for {where}"
            check_stop()
            time.sleep(min(lock.WAIT_S, left))  # inside one foreground call, not a session polling

    def release(self) -> None:
        if self.path and hold_text(self.path) == self.mine:
            lock.drop(self.path)
        self.path = None


# ---------------------------------------------------------------- gate slots and the gate line
# A whole gate (not `--only`) with a part that loads this machine (`loads`) runs in one of `gate_slots` (2) slots,
# `.work/ci/gate/slot<k>`, from its first part to its end. Why (the source project, 713 gates, UNVERIFIED): a whole
# gate took a median 31 min alone, 36 beside 1 other gate, 54 beside 2: 3 at once end no more gates an hour than 2,
# with more load reds. With `--queue` a gate waits in the first-come line `.work/ci/line/` (a ticket named by its
# start; a dead gate's ticket dropped), says its place when it changes, at most `gate_wait_minutes` (300); without
# it, all slots taken is `HELD`, exit 3, nothing run. 0 slots: off.

EXIT_HELD = 3  # `run` held (slots full, no --queue, or the line's limit) or stopped by a newer head


class Held(Exception):
    """Every gate slot taken and no `--queue`, or `gate_wait_minutes` in the line: no part ran."""


def needs_slot(plan: dict) -> bool:
    return plan["mode"] != "only" and any(loads(p) for p in plan["parts"])


class Line:
    """This gate's ticket in the gate line; `ahead` is the live tickets older than it, oldest first."""

    def __init__(self, config: dict, who: str):
        self.room = core.out_dir(config) / "line"
        self.path = self.room / f"{time.time_ns():020d}-{os.getpid()}"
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
def gate_turn(config: dict, sha: str, need: bool, queue: bool):
    """A gate slot held while the block runs (it answers the slot's path), None when not `need`ed or 0 slots. The
    ticket leaves and the slot is freed (only its own) on every way out."""
    limit = int(config["gate_slots"])
    if not need or limit <= 0:
        yield None
        return
    slot, start, told = Slot(config, "gate", limit, f"gate-{sha[:8]}", "gate"), time.monotonic(), None
    line, stop = Line(config, slot.who), threading.Event()
    slot.room.mkdir(parents=True, exist_ok=True)
    line.join()
    try:
        while True:
            others, before = slot.holders(), line.ahead()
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
        if told:
            say(f"gate slot taken after {(time.monotonic() - start) / 60:.1f} min")
        threading.Thread(target=touch, args=(slot.path, stop), daemon=True).start()
        yield slot.path
    finally:
        stop.set()
        line.leave()
        slot.release()


def gate_view(config: dict) -> str:
    """`status`'s last line: the gate slots' holders and the live tickets in the line, oldest first."""
    limit = int(config["gate_slots"])
    if limit <= 0:
        return "gate slots: off"
    held = Slot(config, "gate", limit, "", "gate").holders()
    room, waiting = core.out_dir(config) / "line", []
    for p in sorted(room.iterdir()) if room.is_dir() else []:
        if core.live(p, text := hold_text(p)):
            waiting.append(since(text))
    return (f"gate slots: {len(held)} of {limit} taken" + (f" ({', '.join(held)})" if held else "")
            + f"; line: {len(waiting)} waiting" + (f" ({', '.join(waiting)})" if waiting else ""))


# ---------------------------------------------------------------- stop-older
# A lane that commits a fix while its gate still waits or runs would else run two gates of one branch, the older
# one's verdict moot. `run` marks `gate.pid` with its sha and its tree's branch; a whole run then writes `stop` into
# the folder of each live whole gate of its branch whose sha is an ancestor of its own: never on `main` (the ship
# gate), never by or to an `--only` run. The older gate reads it (`check_stop`) in its waits and before each part,
# and ends `GATE <sha8> STOPPED`, exit 3.

SHA_LINE, BRANCH_LINE = re.compile(r"^sha (\S+)\s*$", re.M), re.compile(r"^branch (\S+)\s*$", re.M)


def branch() -> str:
    """The branch of the tree gate.py runs from; "" when detached."""
    return core.run(["git", "symbolic-ref", "--short", "-q", "HEAD"], cwd=core.HERE).stdout.strip()


def stop_older(config: dict, logs: Path, sha: str, name: str) -> list[str]:
    """`stop` written into each live whole gate's folder of branch `name` whose sha is a strict ancestor of `sha`;
    the sha8s stopped."""
    if not name or name == "main" or logs.name.endswith(".only"):
        return []
    done = []
    for pid in sorted(core.out_dir(config).glob("*/gate.pid")):
        folder, text = pid.parent, hold_text(pid)
        old, on = SHA_LINE.search(text), BRANCH_LINE.search(text)
        if folder == logs or folder.name.endswith(".only") or not old or not on or on.group(1) != name:
            continue
        if old.group(1) != sha and core.live(pid, text) and core.run(
                ["git", "merge-base", "--is-ancestor", old.group(1), sha], cwd=config["main"]).returncode == 0:
            (folder / "stop").write_text(f"{sha[:8]} {name}", encoding="utf-8")
            done.append(old.group(1)[:8])
    return done


# ---------------------------------------------------------------- gate-stale-head
# A gate waiting in the gate line whose branch moved on or is gone would gate a head no one merges. The team tier's
# watchdog (`tools/work/watchdog.py` `gates`) finds each one (`stale_queued`) and stops it (`stop_stale`): the
# `stop` file `stop_older` writes and `check_stop` reads, so it ends STOPPED in its next wait, nothing run. Never a
# gate holding a slot, an `--only` run or the ship gate on `main`.

def queued(config: dict) -> dict[str, tuple[str, str]]:
    """{run folder: (sha, branch)} of each live whole gate waiting in the line: its pid owns a live ticket in `line/`
    and holds no gate slot (`gate/slot*`; a seated gate keeps its ticket until it ends)."""
    out = core.out_dir(config)

    def pids(paths) -> set[int]:
        return {int(m.group(1)) for p in paths if core.live(p, text := hold_text(p)) and (m := core.PID.search(text))}
    waiting, found = pids((out / "line").glob("*")) - pids((out / "gate").glob("slot*")), {}
    for pid in sorted(out.glob("*/gate.pid")):
        text = hold_text(pid)
        own, sha, on = core.PID.search(text), SHA_LINE.search(text), BRANCH_LINE.search(text)
        if (own and sha and on and int(own.group(1)) in waiting and not pid.parent.name.endswith(".only")
                and core.live(pid, text)):
            found[pid.parent.name] = (sha.group(1), on.group(1))
    return found


def stale_queued(config: dict) -> list[tuple[str, str, str, str]]:
    """(run folder, sha, branch, its head now or "" when gone) of each queued gate whose sha is not its branch's head
    in the main tree (worktrees share the branches); never `main`. A failed git raises: an empty answer would read
    every branch as gone."""
    r = core.run(["git", "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads"], cwd=config["main"])
    if r.returncode != 0:
        raise RuntimeError(f"git for-each-ref: {r.stderr.strip()[:200]}")
    heads = {ref.removeprefix("refs/heads/"): sha for ref, sha in (ln.split()[:2] for ln in r.stdout.splitlines()
                                                                   if ln.strip())}
    return [(folder, sha, on, heads.get(on, "")) for folder, (sha, on) in sorted(queued(config).items())
            if on != "main" and heads.get(on) != sha]


def stop_stale(config: dict, folder: str, head: str, name: str) -> bool:
    """The queued gate of run `folder` stopped: `stop` holds `<head sha8> <branch> moved`, or `gone <branch>`, when it
    still waits in the line (looked at again here); False when it took a slot or ended since."""
    if folder not in queued(config):
        return False
    (core.out_dir(config) / folder / "stop").write_text(f"{head[:8]} {name} moved" if head else f"gone {name}",
                                                        encoding="utf-8")
    return True


# ---------------------------------------------------------------- the precheck
# Before a lane's whole gate queues: refused in seconds, not after a gate's minutes (`EXIT_PRECHECK`), when
# - `--base` is older than the sha's fork with local `main` (its plan holds main's own changes too; `origin/main` by
#   name passes: the ship gates from it);
# - ci.json's `precheck` command (a size or structure check of seconds) fails in this tree; skipped when the sha is
#   not this tree's HEAD or the tree has uncommitted changes (it tests the files on disk), or on a timeout;
# - the sha lacks the commit local `main`'s `tools/ci/floor.txt` names (its first word): it would gate with tools
#   main has outgrown.
# One `merge main` line, no refusal, when main has `tools/ci` commits the sha lacks. Skipped: `--only`, a sha in main.

EXIT_PRECHECK = 6
ORIGIN = "refs/remotes/origin/main"
GIT_LOOK_S = 45


def said(args: list[str], cwd) -> tuple[int, str]:
    done = core.run(["git", *args], cwd=str(cwd), timeout=GIT_LOOK_S)
    return done.returncode, done.stdout.strip()


def stale(sha: str, base: str, root: Path) -> str:
    """The fork `merge-base <sha> main` when the plan's start (`merge-base <base> <sha>`) is strictly older; ""
    for the fork itself, a stacked base past it, a base off main, `origin/main` by name, or git that cannot say."""
    code, fork = said(["merge-base", sha, "refs/heads/main"], root)
    code2, since = said(["merge-base", base, sha], root)
    if code or code2 or since == fork or said(["rev-parse", "--symbolic-full-name", base], root)[1] == ORIGIN:
        return ""
    return fork if said(["merge-base", "--is-ancestor", since, fork], root)[0] == 0 else ""


def floor(sha: str, root: Path) -> str:
    """`%h %s` of the commit main's `tools/ci/floor.txt` names that `sha` lacks; "" when none is set or held."""
    code, text = said(["show", "refs/heads/main:tools/ci/floor.txt"], root)
    first = next((ln.split()[0] for ln in text.splitlines() if ln.strip() and not ln.startswith("#")), "")
    if code or not first or said(["merge-base", "--is-ancestor", first, sha], root)[0] != 1:
        return ""
    return said(["log", "-1", "--format=%h %s", first], root)[1] or first


def caps(config: dict, sha: str, root: Path) -> tuple[bool, str]:
    """ci.json's `precheck` command in `root`: (refused, its lines)."""
    if not config.get("precheck"):
        return False, ""
    here, dirty = said(["rev-parse", "HEAD"], root)[1], said(["status", "--porcelain", "--untracked-files=all"], root)[1]
    if here != sha:
        return False, f"precheck: skipped, {sha[:8]} is not this tree's HEAD {here[:8]}"
    if dirty:
        return False, f"precheck: skipped, uncommitted changes in this tree ({dirty.splitlines()[0].strip()})"
    done = core.run(config["precheck"], cwd=str(root), shell=True, timeout=float(config["precheck_minutes"]) * 60)
    lines = [ln for ln in (done.stdout + "\n" + done.stderr).splitlines() if ln.strip()]
    if done.returncode == -9:
        return False, f"precheck: skipped, timed out after {config['precheck_minutes']:g} min"
    if done.returncode == 0:
        return False, f"precheck: {lines[-1] if lines else 'passed'}"
    return True, "\n".join([f"GATE {sha[:8]} PRECHECK - `{config['precheck']}` exit {done.returncode}; nothing queued. "
                            f"Fix it, commit, gate the new head", *lines[-10:]])


def precheck(config: dict, sha: str, base: str, only: bool, root: Path | None = None) -> tuple[bool, str]:
    """(refused, the lines to say) for `run <sha>` in `root` (this tree); `base` the one given (`--base` or
    ci.json's), "" for none."""
    root = root or core.HERE.parents[1]
    if only or said(["merge-base", "--is-ancestor", sha, "refs/heads/main"], root)[0] == 0:
        return False, ""
    if base and (fork := stale(sha, base, root)):
        return True, (f"GATE {sha[:8]} PRECHECK - --base {base} is older than {sha[:8]}'s fork with main {fork[:9]}: "
                      f"its plan would run main's own changes too; nothing queued. gate.py run {sha[:8]} --base {fork[:9]}")
    refused, lines = caps(config, sha, root)
    if lacks := floor(sha, root):
        return True, "\n".join(s for s in (f"GATE {sha[:8]} PRECHECK - {sha[:8]} lacks main's tools/ci floor "
                                           f"{lacks[:90]}: it would gate with tools main has outgrown; nothing "
                                           f"queued. merge main, then gate", lines) if s)
    code, newer = said(["log", "--no-merges", "--format=%h %s", f"{sha}..refs/heads/main", "--", "tools/ci"], root)
    note = (f"precheck: main has {len(newer.splitlines())} tools/ci commit(s) {sha[:8]} lacks (newest "
            f"{newer.splitlines()[0][:90]}): this gate runs the older tools; merge main, then gate") if newer and not code else ""
    return refused, "\n".join(s for s in (lines, note) if s)


PRECHECK = precheck  # the tests' seam


def busy(config: dict) -> str | None:
    """Why the machine is too busy for a `heavy` part (a perf or GPU suite), or None."""
    listed = {p.lower() for p in config["busy"].get("processes", [])}
    hit = sorted(core.processes() & listed) if listed else []
    return f"running: {', '.join(hit)}" if hit else None


# ---------------------------------------------------------------- one part

def export(sha: str, config: dict, name: str = "") -> Path:
    """The sha checked out alone (a detached worktree under `.work/ci/src/<name or sha8>`): no lane's tree is touched."""
    tree = core.out_dir(config) / "src" / (name or sha[:8])
    if tree.exists():
        remove(tree)
    core.git("worktree", "add", "-q", "--detach", str(tree), sha, cwd=config["main"])
    return tree


def remove(tree: Path) -> None:
    core.run(["git", "worktree", "remove", "--force", str(tree)], cwd=str(tree.parent))
    shutil.rmtree(tree, ignore_errors=True)
    core.run(["git", "worktree", "prune"], cwd=str(tree.parent))


def refused(logs: Path, sha: str) -> str:
    """The one line of a `run` refused by `take`: the live gate's pid and since when, and what to run instead."""
    pid = logs / "gate.pid"
    try:
        found, at = core.PID.search(pid.read_text(encoding="utf-8", errors="replace")), pid.stat().st_mtime
    except OSError:
        found, at = None, None
    since = time.strftime("%H:%M:%S", time.localtime(at)) if at is not None else "?"
    return (f"GATE {sha[:8]} RUNNING - a gate of this commit runs (pid {found.group(1) if found else '?'}, since "
            f"{since}): its logs are {logs}; its result: `gate.py wait {sha[:8]}"
            f"{' --only' if logs.name.endswith('.only') else ''}`")
