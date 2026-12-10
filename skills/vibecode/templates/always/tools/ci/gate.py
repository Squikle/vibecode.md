#!/usr/bin/env python3
"""The local CI gate (`tools/ci/README.md`): one call per sha, one status line. Stack-agnostic: `tools/ci/ci.json`
names the parts (test kinds), their commands, the paths that trigger each and where its JUnit report lands.

    python3 tools/ci/gate.py plan [sha] [--base main] [--parts a b] [--no-remote]   what would run, and why
    python3 tools/ci/gate.py run [sha] [same options] [--keep]       the gate: `.work/ci/<sha8>.json` + one line
    python3 tools/ci/gate.py run [sha] --only unit tests/test_x.py   quiet (<= 15 lines), never shippable
    python3 tools/ci/gate.py run [sha] ... --stack 2                 each locked part on its 2nd lock (a `lock` list)
    python3 tools/ci/gate.py run [sha] --queue                       all gate slots taken: wait in the line, not HELD
    python3 tools/ci/gate.py status [sha]                            the last run's line again, the gate slots, the line
    python3 tools/ci/gate.py wait [sha] [--only]                     silent while its gate lives, then its lines and exit
    python3 tools/ci/gate.py ship <sha> --batch <id> --what .. [--try ..] [--up ..] [--no-roadmap] [--dry-run]

Verdicts: GREEN, KNOWN-RED (every red listed in known-reds.json, or green alone 2 of 2; 3 of 3 for a listed flake),
NEW-RED, BUSY (a heavy part skipped: the machine is busy), WAITED (a lock or a CPU slot stayed taken `wait_minutes`:
nothing ran), ERROR (the gate or a runner broke), STOPPED (a newer head of its branch gates now). Exit 0 only for the
first two. `run` while a gate of the same commit and mode lives: one RUNNING line, exit 4, its logs left whole. Every
gate slot taken (no `--queue`), or STOPPED: exit 3. The precheck refused: exit 6, nothing queued. Stdlib only;
Windows, macOS and Linux. Unknown arguments are an error (argparse), never guessed."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import ctypes
import datetime
import fnmatch
import glob
import json
import math
import os
import platform
import re
import shutil
import signal
import subprocess
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
from lock import (SAY_LOG, STOP_AT, TOUCH_S, WAIT_S, Lock, Stopped, check_stop, drop_if, hold_text,  # noqa: E402
                  printable, say, since, stamp)

WINDOWS = os.name == "nt"
NO_WINDOW = 0x08000000 if WINDOWS else 0
DRAIN_S = 10  # after a timeout's kill, the longest wait for the dead tree's pipes to close
QUIET_LINES = 15
SHIPPABLE = ("GREEN", "KNOWN-RED")
EXIT_LIVE = 4  # `run` while a gate of its folder lives: refused, nothing made, wiped or written
VERDICTS = ("GREEN", "KNOWN-RED", "BUSY", "WAITED", "NEW-RED", "ERROR")  # the worst found wins
DEFAULTS = {"base": "", "lock_minutes": 50, "wait_minutes": 180, "parts": [], "busy": {"processes": []},
            "docs_only": ["docs/*", "*.md"], "ship": {}, "cpu_slots": 3, "cpu_max": 90, "software_slots": 1,
            "gate_slots": 2, "gate_wait_minutes": 300, "precheck": "", "precheck_minutes": 2,
            "wide_least": 20, "wide_share": 0.05, "quiet_cpu": 60, "quiet_minutes": 20, "stop_reds": 5}
LOG_TAIL = 40  # lines of a failed part's log kept in its error


# ---------------------------------------------------------------- git, config, processes

def run(args, cwd=None, env=None, timeout=None, log=None, shell=False, stdin=None) -> subprocess.CompletedProcess:
    """A command; its output captured (or written to `log`). On timeout the whole process tree is killed."""
    out = open(log, "wb") if log else subprocess.PIPE
    try:
        p = subprocess.Popen(args, cwd=cwd, env=env, shell=shell, stdin=stdin, stdout=out,
                             stderr=subprocess.STDOUT if log else subprocess.PIPE, creationflags=NO_WINDOW,
                             start_new_session=timeout is not None and not WINDOWS)  # an untimed run keeps the terminal
        try:
            so, se = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_tree(p)
            try:  # closes the dead tree's pipes; a grandchild still holding them is waited for DRAIN_S at most
                p.communicate(timeout=DRAIN_S)
            except (subprocess.TimeoutExpired, OSError, ValueError):
                pass
            return subprocess.CompletedProcess(args, -9, "", "timed out")
        dec = lambda b: b.decode("utf-8", "replace") if isinstance(b, bytes) else (b or "")
        return subprocess.CompletedProcess(args, p.returncode, dec(so), dec(se))
    finally:
        if log:
            out.close()


def kill_tree(p) -> None:
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            p.kill()


def git(*args, cwd=None) -> str:
    done = run(["git", *args], cwd=cwd)
    if done.returncode != 0:
        raise SystemExit(f"git {' '.join(args)}: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


def default_base(cwd=None) -> str:
    """What a diff is measured from when neither `--base` nor ci.json's `base` says: the local `main`, which merges
    land on and which may be pushed late (a lane's diff from `origin/main` would hold the merged, unpushed batches);
    `origin/main` only where the repository has no `main`. Where `origin/main` holds commits `main` lacks, the diff
    from `main` only grows: a plan is never too small."""
    ok = run(["git", "rev-parse", "--verify", "--quiet", "refs/heads/main"], cwd=cwd or HERE).returncode == 0
    return "main" if ok else "origin/main"


def main_tree() -> Path:
    """The main checkout: the folder that holds the shared `.git` (its `.work/` holds results, logs and locks)."""
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=HERE)
    return Path(common).parent


def load(path: str | None) -> dict:
    """`tools/ci/ci.json` with this machine's `.work/ci/machine.json` (git-ignored, or `--config`) merged over it."""
    config = {**DEFAULTS, **json.loads((HERE / "ci.json").read_text(encoding="utf-8"))}
    local = Path(path) if path else main_tree() / ".work" / "ci" / "machine.json"
    if local.exists():
        for k, v in json.loads(local.read_text(encoding="utf-8")).items():
            config[k] = {**config[k], **v} if isinstance(v, dict) and isinstance(config.get(k), dict) else v
    config.setdefault("name", platform.node().split(".")[0].lower() or "this")
    config["main"] = str(main_tree())
    return config


def out_dir(config: dict) -> Path:
    return Path(config["main"]) / ".work" / "ci"


def matches(path: str, globs: list[str]) -> bool:
    """fnmatch on the posix path: `*` crosses folders, so `web/*` is everything under web/."""
    return any(g == "*" or fnmatch.fnmatch(path, g) for g in globs)


# ---------------------------------------------------------------- plan

def merge_base(sha: str, base: str, cwd=None) -> str:
    """What `sha`'s diff is measured from: its merge base with `base`; a sha already in `base` (a merge on `main`, the
    default base) from its first parent, as the integrator's `git diff --name-only <merge>^1 <merge>`."""
    since = git("merge-base", base, sha, cwd=cwd)
    if since != git("rev-parse", sha, cwd=cwd):
        return since
    parent = run(["git", "rev-parse", "--verify", "--quiet", f"{sha}^1"], cwd=cwd)
    return parent.stdout.strip() if parent.returncode == 0 else EMPTY_TREE  # a root commit: all its files


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # git's empty tree


def changed_files(sha: str, since: str) -> list[str]:
    return git("diff", "--name-only", since, sha).split()


def build_plan(config: dict, sha: str, base: str, picked: list[str] | None, only: list[str] | None,
               stack: int | None = None) -> dict:
    """The parts the diff (or `--parts`, `--only`) runs. A locked part's `try_locks`: `--stack N` its Nth lock (a part
    with fewer keeps its first); else all of them, the first free taken (a full gate too: a free stack never idles
    while a gate waits for a busy one)."""
    parts, skipped, why = [], [], {}
    known = {p["name"]: p for p in config["parts"]}
    if only:
        files: dict[str, list[str]] = {}
        for item in only:
            if item in known:
                files.setdefault(item, [])
                continue
            item = item.replace("\\", "/")
            bare = re.sub(r":\d+$", "", item)  # `tests/x.spec.ts:115` (one test by its line): match the file, pass as given
            owner = next((p for p in config["parts"] if p.get("files_cmd") and matches(bare, p.get("match", []))), None)
            if not owner:
                raise SystemExit(f"--only: not a part and no part's `match` takes this file: {item} "
                                 f"(parts: {', '.join(known)})")
            files.setdefault(owner["name"], []).append(item)
        for name, fs in files.items():
            parts.append({**known[name], "files": fs})
            why[name] = "--only"
        mode, changed, since = "only", [], ""
    else:
        since = merge_base(sha, base)
        changed = changed_files(sha, since)
        for p in config["parts"]:
            if picked is not None:
                if p["name"] in picked:
                    parts.append(dict(p))
                    why[p["name"]] = "--parts"
                continue
            hit = [f for f in changed if matches(f, p.get("paths", ["*"]))]
            if hit:
                parts.append(dict(p))
                why[p["name"]] = f"{len(hit)} file(s), e.g. {hit[0]}"
            else:
                skipped.append({"name": p["name"], "off": True, "reason": "no file of its paths changed"})
        if picked:
            unknown = sorted(set(picked) - set(known))
            if unknown:
                raise SystemExit(f"--parts: unknown part(s) {', '.join(unknown)} (parts: {', '.join(known)})")
        mode = "parts" if picked is not None else "auto"
    for p in list(parts):
        if p.get("remote") and (config.get("no_remote") or not config.get("remote")):
            parts.remove(p)
            skipped.append({"name": p["name"], "off": True, "reason": "--no-remote" if config.get("no_remote") else "no remote in the config"})
    for p in parts:
        if p.get("lock"):
            p["locks"] = [p["lock"]] if isinstance(p["lock"], str) else list(p["lock"])
            n = len(p["locks"])
            p["try_locks"] = [p["locks"][stack - 1]] if stack and n >= stack else p["locks"][:1] if stack else p["locks"]
    if stack and not any(len(p.get("locks", [])) >= stack for p in parts):
        raise SystemExit(f"--stack {stack}: no part of this run has a lock {stack} (a `lock` list in tools/ci/ci.json); "
                         "run without --stack")
    for p in parts:
        if mode == "only" or p.get("order") is not True:
            continue
        if not ordered(p):
            p["ordered"] = "not ordered: `order` needs `files_cmd`, `match` and `junit`, and a part on this machine"
            continue
        try:
            order_part(p, config, sha, changed)
        except (SystemExit, OSError, KeyError, TypeError, ValueError) as e:  # never fails the plan: runs whole
            p["ordered"] = f"not ordered: {str(e)[:120]}"
    return {"sha": sha, "base": base, "since": since, "mode": mode, "files": len(changed), "parts": parts, "why": why, "skipped": skipped,
            "options": {"no_remote": bool(config.get("no_remote")), **({"stack": stack} if stack else {})}}


def describe(plan: dict) -> str:
    lines = [f"PLAN {plan['sha'][:8]} ({plan['mode']}, {plan['files']} files since {(plan.get('since') or '-')[:8]} ({plan['base'] or '-'}))"]
    for p in plan["parts"]:
        where = "remote" if p.get("remote") else "docker" if p.get("docker") else "host"
        extra = f" files={' '.join(p['files'])}" if p.get("files") else ""
        extra += f" lock={' or '.join(p['try_locks'])}" if p.get("try_locks") else ""
        extra += f" stop={p['stop']}" if p.get("stop") else ""
        runs = f"; {' then '.join(str(len(r)) for r in p['runs'])} files" if p.get("runs") else ""
        extra += f" order=({p['ordered']}{runs})" if p.get("ordered") else ""
        lines.append(f"  run  {p['name']} [{where}]{extra}: {plan['why'].get(p['name'], '')}")
    for s in plan["skipped"]:
        lines.append(f"  skip {s['name']}: {s['reason']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- locks and the busy guard

# The machine lock (`Lock`) and the helpers a slot shares with it are `lock.py`'s: a hand run takes the same lock.


# ---------------------------------------------------------------- CPU admission
# A part that loads this machine (any local part but a `light` one) runs only in one of `cpu_slots` (3) slots, and
# while another such run goes on, only with the CPU under `cpu_max` (90) percent. A part whose browser draws in
# software (`renderer` "software": WebGL on the CPU, as in a container) first takes one of `software_slots` (1), so it
# waits holding nothing. Why (the source project, measured): one software browser run took ~10 of 16 cores; two at once
# took 34-35 min with 37-41 load reds against 14.2 min alone, and its unit part's median grew 132/143/154 s with 0/1/2
# other gates beside it, then 261 s with 3. `cpu_max` 90 is a guess. A remote part (another machine) takes no slot; nor
# does the first run (the load is then not a gate's, and waiting would not end it). 0 slots: admission off.
# A slot is `.work/ci/<cpu|software>/slot<k>` holding `<who> <time>` then `pid <n>`, taken by creating it; a slot whose
# gate is dead (pid gone, or the pid reused: its process started after the slot was written) is taken over.

CPU_S = 3.0  # the CPU's sample
SLOT_STALE_S = 6 * 3600  # a slot older than this is dead even if its pid lives
PID = re.compile(r"^pid (\d+)\s*$", re.M)  # `\s*`: a file read as bytes keeps Windows' `\r`


def cpu_percent(seconds: float = CPU_S) -> float:
    """The machine's busy CPU over `seconds`, 0-100 (Windows: `GetSystemTimes`; else the 1-min load per core)."""
    if not WINDOWS:
        return min(100.0, os.getloadavg()[0] / (os.cpu_count() or 1) * 100)
    from ctypes import wintypes

    def times():
        idle, kernel, user = (wintypes.FILETIME() for _ in range(3))
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
        value = [(t.dwHighDateTime << 32) | t.dwLowDateTime for t in (idle, kernel, user)]
        return value[0], value[1] + value[2]  # kernel time includes the idle time
    idle0, all0 = times()
    time.sleep(seconds)
    idle1, all1 = times()
    return round(100.0 * (1 - (idle1 - idle0) / max(1, all1 - all0)), 1)


def alive(pid: int) -> bool:
    """Whether process `pid` runs (never signalled: `os.kill(pid, 0)` would end it on Windows)."""
    if not WINDOWS:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        try:  # a killed orphan stays a zombie (`Z`) while its new parent, a container's `sh` as PID 1, never reaps it
            return Path(f"/proc/{pid}/stat").read_text().rpartition(") ")[2][:1] != "Z"
        except OSError:  # no /proc (macOS): launchd reaps orphans
            return True
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5  # access denied: it is there
    code = ctypes.c_ulong()
    try:
        k32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
    finally:
        k32.CloseHandle(ctypes.c_void_p(handle))
    return code.value == 259  # STILL_ACTIVE


def started(pid: int) -> float | None:
    """When process `pid` started (epoch seconds), or None when unknown (not Windows, no access, gone)."""
    if not WINDOWS:
        return None
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    handle = k32.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    times = [wintypes.FILETIME() for _ in range(4)]  # creation, exit, kernel, user
    try:
        if not k32.GetProcessTimes(ctypes.c_void_p(handle), *(ctypes.byref(t) for t in times)):
            return None
    finally:
        k32.CloseHandle(ctypes.c_void_p(handle))
    return ((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime) / 1e7 - 11644473600  # from 1601, 100 ns


CPU, ALIVE, STARTED = cpu_percent, alive, started  # tests give their own


def runs(text: str, written: float, now: float, alive=None, started=None) -> bool:
    """The one liveness rule for a pid file (a CPU slot, a run's `gate.pid`; `tools/vault/vault_now.py` reads it too):
    its pid lives, started before the file was written (else the pid is another process's now: pids are reused), and
    the file is under `SLOT_STALE_S` old (one with no pid yet is being written, unless it is older than a minute).
    `alive` and `started` are the callers' test seams."""
    age = now - written
    if age > SLOT_STALE_S:
        return False
    pid = PID.search(text)
    if not pid:
        return age < 60
    if not (alive or ALIVE)(int(pid.group(1))):
        return False
    born = (started or STARTED)(int(pid.group(1)))
    return born is None or born <= written + 2  # 2 s: the clocks' grain


def live(path: Path, text: str) -> bool:
    """A slot's gate still runs (`runs`)."""
    try:
        written = path.stat().st_mtime
    except OSError:
        return False
    return runs(text, written, time.time())


def loads(part: dict) -> bool:
    """Whether a part loads this machine: any local part not marked `light` (a type check, a lint)."""
    return not part.get("remote") and not part.get("light")


def software(part: dict) -> bool:
    return not part.get("remote") and part.get("renderer") == "software"


class Slot:
    """One of `limit` slots in `.work/ci/<room>/` (the CPU admission above), held while a part runs. Held back (all
    taken, or the CPU at `top` while another runs), it tries again each `WAIT_S` until `end` (WAITED)."""

    def __init__(self, config: dict, room: str, limit: int, who: str, tag: str, top: float | None = None):
        self.room, self.what, self.limit, self.top = out_dir(config) / room, room, int(limit), top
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
            if live(path, text):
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
            elif self.top is not None and others and (cpu := CPU()) >= self.top:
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
            time.sleep(min(WAIT_S, left))  # inside one foreground call, not a session polling

    def release(self) -> None:
        if self.path and hold_text(self.path) == self.mine:
            self.path.unlink(missing_ok=True)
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
        self.room = out_dir(config) / "line"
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
            if live(p, text):
                out.append(since(text))
            elif text:
                drop_if(p, text)
        return out

    def leave(self) -> None:
        self.path.unlink(missing_ok=True)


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
            waited = (time.monotonic() - start) / 60
            if waited >= float(config["gate_wait_minutes"]):
                raise Held(f"{waited:.0f} min in the gate line, {held}")
            if (now := f"queued: place {len(before) + 1} in the gate line, {held}") != told:
                say(now)
                told = now
            check_stop()
            time.sleep(WAIT_S)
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
    room, waiting = out_dir(config) / "line", []
    for p in sorted(room.iterdir()) if room.is_dir() else []:
        if live(p, text := hold_text(p)):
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
    return run(["git", "symbolic-ref", "--short", "-q", "HEAD"], cwd=HERE).stdout.strip()


def stop_older(config: dict, logs: Path, sha: str, name: str) -> list[str]:
    """`stop` written into each live whole gate's folder of branch `name` whose sha is a strict ancestor of `sha`;
    the sha8s stopped."""
    if not name or name == "main" or logs.name.endswith(".only"):
        return []
    done = []
    for pid in sorted(out_dir(config).glob("*/gate.pid")):
        folder, text = pid.parent, hold_text(pid)
        old, on = SHA_LINE.search(text), BRANCH_LINE.search(text)
        if folder == logs or folder.name.endswith(".only") or not old or not on or on.group(1) != name:
            continue
        if old.group(1) != sha and live(pid, text) and run(["git", "merge-base", "--is-ancestor", old.group(1), sha],
                                                           cwd=config["main"]).returncode == 0:
            (folder / "stop").write_text(f"{sha[:8]} {name}", encoding="utf-8")
            done.append(old.group(1)[:8])
    return done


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
    done = run(["git", *args], cwd=str(cwd), timeout=GIT_LOOK_S)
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
    done = run(config["precheck"], cwd=str(root), shell=True, timeout=float(config["precheck_minutes"]) * 60)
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
    root = root or HERE.parents[1]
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


def fill(cmd: str, got: dict) -> str:
    """`{lock}` and `{stack}` in a command: the lock the part holds and its place (from 1) in the part's `lock` list."""
    return cmd.replace("{lock}", got.get("lock", "")).replace("{stack}", str(got.get("stack", "")))


def held_env(got: dict) -> dict | None:
    """The part's environment: `CI_LOCK` and `CI_STACK` (as `fill`), and `CI_LOCK_HELD`, so a `tools/ci/lock.py` in its
    command neither waits for the lock the gate holds nor frees it."""
    if not got.get("lock"):
        return None
    return {**os.environ, "CI_LOCK": got["lock"], "CI_LOCK_HELD": got["lock"], "CI_STACK": str(got["stack"])}


def processes() -> set[str]:
    if WINDOWS:
        out = run(["tasklist", "/fo", "csv", "/nh"]).stdout
        return {line.split('","')[0].strip('"').lower() for line in out.splitlines() if line}
    return {line.strip().lower() for line in run(["ps", "-axco", "comm="]).stdout.splitlines() if line.strip()}


def busy(config: dict) -> str | None:
    """Why the machine is too busy for a `heavy` part (a perf or GPU suite), or None."""
    listed = {p.lower() for p in config["busy"].get("processes", [])}
    hit = sorted(processes() & listed) if listed else []
    return f"running: {', '.join(hit)}" if hit else None


# ---------------------------------------------------------------- one part

def export(sha: str, config: dict, name: str = "") -> Path:
    """The sha checked out alone (a detached worktree under `.work/ci/src/<name or sha8>`): no lane's tree is touched."""
    tree = out_dir(config) / "src" / (name or sha[:8])
    if tree.exists():
        remove(tree)
    git("worktree", "add", "-q", "--detach", str(tree), sha, cwd=config["main"])
    return tree


def remove(tree: Path) -> None:
    run(["git", "worktree", "remove", "--force", str(tree)], cwd=str(tree.parent))
    shutil.rmtree(tree, ignore_errors=True)
    run(["git", "worktree", "prune"], cwd=str(tree.parent))


# ssh never asks (no prompt to hang on) and is bounded: an unreachable remote fails in 20 s, a dead link in ~2 min,
# not at the part's `timeout`.
SSH_OPTS = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=20", "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=4")
GIT_NET_S = 10 * 60  # a push or fetch that has not finished in this long is killed
# The ship's git steps that can hang (a commit's hooks build the vault; a push waits on a prompt or the network).
GIT_STEP_S = {"commit": 300, "push": 180, "remote-push": 180}


def git_env(env=None) -> dict:
    """git's own ssh (a push or fetch over ssh) bounded like `SSH_OPTS`: plain git has no timeout and waits forever on
    a host that stopped answering. An owner's own `GIT_SSH_COMMAND` is kept."""
    e = dict(os.environ if env is None else env)
    e.setdefault("GIT_SSH_COMMAND", "ssh " + " ".join(SSH_OPTS))
    return e


def command(part: dict, config: dict, tree: Path, cmd: str) -> tuple[list[str] | str, bool, str]:
    """`(args, shell, cwd)` of a part's command: on the host, in the compose service (`docker`) or over ssh (`remote`)."""
    if part.get("docker"):
        d = config.get("docker") or {}
        compose = str(tree / d.get("compose", "docker-compose.ci.yml"))
        # TMPDIR: temp files in the container's own /tmp, never on the bind mount or a host path passed through (the
        # source project: a fixture test took 117-186 s with TMPDIR elsewhere, 2 s with /tmp).
        return (["docker", "compose", "-f", compose, "run", "--rm", "-T", "-v", f"{tree}:/src", "-w", "/src",
                 "-e", "TMPDIR=/tmp", d.get("service", "ci"), "sh", "-c", cmd], False, str(tree))
    if part.get("remote"):
        r = config["remote"]
        repo, src = r.get("repo", "."), f".work/ci/src/{config['_sha'][:8]}"
        script = (f"cd {repo} && git worktree add -q --detach {src} {config['_sha']} && cd {src} && {{ {cmd}; }}; rc=$?; "
                  f"cd {repo} && git worktree remove --force {src}; git branch -q -D ci/{config['_sha'][:8]}; exit $rc")
        return (["ssh", *SSH_OPTS, r["ssh"], script], False, str(tree))
    return (cmd, True, str(tree))


def fold(reds: list[dict], item: dict) -> None:
    """`item` appended to `reds`, or, when a red of its id is there, counted into it (`tests`): one id failing twice
    (two projects or browsers, a loop) is one red, judged and rerun once, its failed tests all counted."""
    for red in reds:
        if red["id"] == item["id"]:
            red["tests"] = tests(red) + 1
            return
    reds.append(item)


def tests(item: dict) -> int:
    """The failed tests one red stands for."""
    return item.get("tests", 1)


def count(items: list[dict]) -> int:
    """The failed tests of a class of reds: the status line's `known + alone + waited + new` is the part's `failed`."""
    return sum(tests(i) for i in items)


AT = re.compile(r"([\w.\\/-]+\.\w+):(\d+)")  # a `<path>:<line>` in a failure's text


def at_of(text: str, file: str, classname: str) -> str:
    """A red's `at`, `<basename>:<line>`: the last `<path>:<line>` of its failure text in the test's own file (the
    report's `file`, else the classname as a path or a dotted module: `tests.test_x.C` is `test_x.py`); "" when none.
    The base check compares it (`classify`); a known red with `at` matches only there (`listed`)."""
    own = ({re.split(r"[\\/]", file)[-1]} if file else
           {re.split(r"[\\/]", classname)[-1]} | {s + ".py" for s in classname.split(".") if s})
    hits = [f"{name}:{line}" for path, line in AT.findall(text) if (name := re.split(r"[\\/]", path)[-1]) in own]
    return hits[-1] if hits else ""


def parse_junit(paths: list[Path]) -> dict:
    """Passed / failed / skipped and each red (`id` = `<classname>::<name>`, `file` when the report has one, `at`:
    `at_of`); a second failed test of one id folds into its red (`fold`)."""
    out = {"passed": 0, "failed": 0, "skipped": 0, "reds": []}
    for path in paths:
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError) as e:
            out.setdefault("errors", []).append(f"{path.name}: {e}")
            continue
        for case in root.iter("testcase"):
            bad = case.find("failure") if case.find("failure") is not None else case.find("error")
            if bad is not None:
                text = (bad.get("message") or bad.text or "").strip().splitlines()
                out["failed"] += 1
                red = {"id": f"{case.get('classname', '')}::{case.get('name', '')}", "name": case.get("name", ""),
                       "classname": case.get("classname", ""), "file": case.get("file", ""),
                       "error": (text[0] if text else "failed")[:200]}
                if at := at_of(f"{bad.get('message') or ''}\n{bad.text or ''}", red["file"], red["classname"]):
                    red["at"] = at
                fold(out["reds"], red)
            elif case.find("skipped") is not None:
                out["skipped"] += 1
            else:
                out["passed"] += 1
    return out


def add_run(got: dict, one: dict) -> None:
    """One run's report (`parse_junit`) added to the part's: an ordered part's runs make one count and one red list."""
    for key in ("passed", "failed", "skipped"):
        got[key] = got.get(key, 0) + one[key]
    reds = got.setdefault("reds", [])
    for item in one["reds"]:
        before = next((r for r in reds if r["id"] == item["id"]), None)
        if before:
            before["tests"] = tests(before) + tests(item)
        else:
            reds.append(item)
    if one.get("errors"):
        got.setdefault("errors", []).extend(one["errors"])


def run_part(part: dict, config: dict, tree: Path, logs: Path, sha: str) -> dict:
    config["_sha"] = sha
    name, started = part["name"], time.monotonic()
    got = {"name": name, "machine": config["remote"]["name"] if part.get("remote") else config["name"],
           "where": "remote" if part.get("remote") else "docker" if part.get("docker") else "host",
           "log": str((logs / f"{name}.log").relative_to(config["main"])).replace("\\", "/")}
    got["renderer"] = part.get("renderer", "any")
    if part.get("heavy") and (why := busy(config)):
        return {**got, "busy": True, "reason": why}
    cmd = part.get("cmd", "").strip()
    if not cmd:
        return {**got, "error": "no cmd in tools/ci/ci.json (docs/BACKLOG.md's first batch sets it)"}
    who, slots = f"gate-{sha[:8]}", []
    lock = Lock(config, part["try_locks"], who, tag=name) if part.get("try_locks") else None
    end = time.monotonic() + config["wait_minutes"] * 60  # one wait clock: software slot, then lock, then CPU slot
    try:
        # nothing ran on a WAITED: no red, and no time off the part's own `timeout`
        if software(part) and config["software_slots"] > 0:
            slots.append(Slot(config, "software", config["software_slots"], who, name))
            if waited := slots[-1].take(end):
                return {**got, "waited": waited}
        if lock:
            if waited := lock.take(end):
                return {**got, "waited": waited}
            got.update(lock=lock.name, stack=part["locks"].index(lock.name) + 1, **({"moved": lock.moved} if lock.moved else {}))
        if loads(part) and config["cpu_slots"] > 0:
            slots.append(Slot(config, "cpu", config["cpu_slots"], who, name, top=float(config["cpu_max"])))
            if waited := slots[-1].take(end):
                return {**got, "waited": waited}
        started = time.monotonic()
        say(f"$ {name}", console=False)  # its wait is over (coord-beat's `waiting:` line drops it)
        if part.get("files"):
            cmd = part["files_cmd"].replace("{files}", " ".join(part["files"]))
        if part.get("remote"):  # the remote cannot fetch the lane's commit: push it there first
            r = config["remote"]
            pushed = run(["git", "push", "-q", "-f", r["git"], f"{sha}:refs/heads/ci/{sha[:8]}"], cwd=config["main"],
                         env=git_env(), timeout=GIT_NET_S)
            if pushed.returncode != 0:
                return {**got, "error": f"push to the remote failed: {(pushed.stderr or '').strip()[:150]}", "rc": pushed.returncode}
        # an ordered part (`order_part`): one run per group of files, the likeliest red first; else the one `cmd`
        cmds = ([part["files_cmd"].replace("{files}", " ".join(fs)) for fs in part["runs"]]
                if part.get("runs") and not part.get("files") else [cmd])
        if len(cmds) > 1:
            got["ordered"] = part["ordered"]
        end_by = time.monotonic() + part.get("timeout", 30) * 60  # the part's `timeout` is for all its runs
        for k, one in enumerate(cmds):
            if part.get("stop"):  # a lane's first pass (`mark_stop`): the cap left after the runs before
                one = f"{one} {part['stop_flag'].replace('{n}', str(part['stop'] - got.get('failed', 0)))}"
            if part.get("junit"):
                for j in glob.glob(str(tree / part["junit"])):
                    Path(j).unlink(missing_ok=True)  # a report from an earlier run is not this run's
            log = logs / (f"{name}.log" if k == 0 else f"{name}.run{k + 1}.log")
            args, shell, cwd = command(part, config, tree, fill(one, got))
            done = run(args, cwd=cwd, shell=shell, env=held_env(got), timeout=max(1.0, end_by - time.monotonic()),
                       log=log)
            got["rc"] = done.returncode if not got.get("rc") else got["rc"]  # the first run that failed says it
            where = f" (run {k + 1} of {len(cmds)}, log {log.name})" if len(cmds) > 1 else ""
            if done.returncode == -9:
                got["error"] = f"timed out after {part.get('timeout', 30)} min{where}"
                break
            if not (part.get("junit") and not part.get("remote")):
                break  # one run (ordered parts have a report): judged below
            reports = [Path(p) for p in sorted(glob.glob(str(tree / part["junit"])))]
            one_run = parse_junit(reports)
            add_run(got, one_run)
            if not reports:
                got["error"] = f"exit {done.returncode} and no JUnit report at {part['junit']}{where}"
                break
            if done.returncode != 0 and not one_run["reds"]:
                got["error"] = f"exit {done.returncode} with no red test{where}"
                break
            if part.get("stop") and got["failed"] >= part["stop"]:
                got["stopped"] = part["stop"]  # the runner may have left tests unrun: `uncapped` judges that
                break
        if not got.get("error") and not (part.get("junit") and not part.get("remote")):  # no per-test report: one test
            ok = done.returncode == 0
            got.update({"single": True, "passed": int(ok), "failed": int(not ok), "skipped": 0,
                        "reds": [] if ok else [{"id": name, "name": name, "classname": "", "file": "",
                                                "error": tail(logs / f"{name}.log", 1)}]})
        if got.get("errors") and not got.get("error"):
            got["error"] = got["errors"][0]
    finally:
        for slot in slots:
            slot.release()
        if lock:
            lock.release()
    got["seconds"] = round(time.monotonic() - started)
    return got


def tail(path: Path, n: int) -> str:
    try:
        lines = [l for l in path.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    except OSError:
        return ""
    return " | ".join(lines[-n:])[:200]


# ---------------------------------------------------------------- known reds and the verdict

def load_known() -> list[dict]:
    path = HERE / "known-reds.json"
    return json.loads(path.read_text(encoding="utf-8")).get("reds", []) if path.exists() else []


def listed(item: dict, part: dict, known: list[dict]) -> dict | None:
    for e in known:
        if e.get("part") not in (None, "any", part["name"]):
            continue
        if not {part["machine"], "any"} & set(e.get("machines", ["any"])):
            continue
        if e.get("renderer", "any") not in ("any", part.get("renderer", "any")):
            continue
        if e.get("at") and e["at"] != item.get("at"):  # an old red's entry: failing at another line it is not known
            continue
        if e.get("title"):
            if e["test"] in (item["file"], item["classname"]) and e["title"] in item["name"]:
                return e
        elif e["test"] == item["id"]:
            return e
    return None


def needed(entry: dict | None) -> int:
    """Green runs alone that make a red known: none for a listed red, 3 for a listed flake, 2 for one not listed."""
    return 2 if entry is None else 3 if entry.get("kind") == "flake" else 0


def rerun(parts: list[dict], plan_parts: list[dict], config: dict, tree: Path, logs: Path, sha: str, known: list[dict]) -> None:
    """Each red alone, as often as `needed`, then judged: listed, green alone, or new (new-flaky when green alone
    2 of 2 and not listed: the ship names it so it gets listed). A locked part's runs alone hold the lock it ran under;
    a wait for it past `wait_minutes` leaves the reds that needed them `unjudged` (the part is WAITED, never NEW)."""
    by_name = {p["name"]: p for p in plan_parts}
    for part in parts:
        part.update({"known": 0, "green_alone": 0, "new": [], "new_flaky": []})
        if part.get("error") or part.get("busy") or part.get("waited"):
            continue
        spec = by_name[part["name"]]
        if wide(part, spec, config, tree, logs, sha, known):
            continue
        lock = waited = None
        if part.get("lock") and spec.get("rerun") and any(needed(listed(r, part, known)) for r in part.get("reds", [])):
            lock = Lock(config, [part["lock"]], f"gate-{sha[:8]}", tag=part["name"])
            if waited := lock.take():
                part["waited"], part["unjudged"], lock = "rerun alone: " + waited, 0, None
        try:
            judge_reds(part, spec, config, tree, logs, known, waited)
        finally:
            if lock:
                lock.release()


def judge_reds(part: dict, spec: dict, config: dict, tree: Path, logs: Path, known: list[dict], waited) -> None:
    for i, item in enumerate(part.get("reds", [])):
        entry = listed(item, part, known)
        need = needed(entry)
        green = runs = 0
        began = time.monotonic()
        if need and waited:
            part["unjudged"] += tests(item)
            item.update(alone="", why="unjudged: its runs alone waited for the lock")
            continue
        if need and spec.get("rerun"):
            cmd = spec["rerun"]
            for k in ("id", "name", "classname", "file"):
                cmd = cmd.replace("{" + k + "}", item[k])
            for n in range(need):
                args, shell, cwd = command(spec, config, tree, fill(cmd, part))
                done = run(args, cwd=cwd, shell=shell, env=held_env(part), timeout=spec.get("timeout", 30) * 60,
                           log=logs / f"{part['name']}.alone{i}.{n}.log")
                runs += 1
                green += done.returncode == 0
                if done.returncode != 0:
                    break
        item["alone"] = f"{green}/{runs}" if runs else ""
        if runs:  # one run alone's seconds: what the base check costs (`base_cost`)
            item["alone_s"] = round((time.monotonic() - began) / runs, 1)
        if need == 0:
            part["known"] += tests(item)
            item["why"] = "listed"
        elif runs >= need and green == runs:
            part["green_alone"] += tests(item)
            item["why"] = f"green alone {green} of {runs}"
            if entry is None:
                part["new_flaky"].append(item["id"])
        else:
            part["new"].append(item)


# The mass-red guard: a first pass with more new reds than `threshold` (max(`wide_least` 20, `wide_share` 5% of the
# part's tests)) is not rerun alone red by red; the whole part runs once more on a quiet machine (no other gate's CPU
# or software slot, CPU under `quiet_cpu` 60%, waited at most `quiet_minutes` 20, then retried anyway). Still over:
# NEW-RED `wide break`, none rerun alone. Under: its reds go on to their runs alone. Why (the source project): a
# CPU-starved browser suite gave 40-129 "new" reds a run, each rerun alone, 110-180 min a gate; a count that large is
# load or a wide break, never 129 separate reds, and a quiet rerun tells which. The first pass's log stays as
# `<part>-first.log`; both runs' counts in `attempts`.

# ---------------------------------------------------------------- the lane's stop cap
# A lane's first pass of a part with `stop_flag` (pytest `--maxfail={n}`, Playwright `--max-failures={n}`) stops at
# `stop_reds` (5) reds plus the known-reds entries that part may meet, so a broken lane hears it in minutes, not after
# the whole suite; a cap of 5 alone stopped a part with 5 or more listed reds on every gate. Never on `main` (or a
# detached tree), a sha already in the base, a remote part, runs alone or the whole rerun. A part stopped with no new
# red runs whole once more without the cap, in the same gate (`uncapped`): its known or green-alone reds say nothing of
# the tests it never ran. (The source project ERRORs it and asks for another gate.)

def mark_stop(plan: dict, config: dict, name: str, known: list[dict]) -> None:
    """`stop` on each part a lane's first pass caps."""
    n = int(config.get("stop_reds", 0))
    if n <= 0 or name in ("", "main") or plan.get("since") == plan["sha"]:
        return
    for p in plan["parts"]:
        if p.get("stop_flag") and p.get("junit") and not p.get("remote"):
            p["stop"] = n + sum(1 for e in known if e.get("part") in (None, "any", p["name"]))


def uncapped(parts: list[dict], plan_parts: list[dict], config: dict, tree: Path, logs: Path, sha: str,
             known: list[dict]) -> list[str]:
    """Each part stopped at its cap with no new red, run whole once more without it and judged again; the capped
    log kept as `<part>-capped.log`, its flakes and its old reds (the base check's, same id and `at`) carried into
    the whole run. Answers the names of the parts it ran."""
    by_name, ran = {p["name"]: p for p in plan_parts}, []
    for k, part in enumerate(parts):
        if not part.get("stopped") or part.get("new") or any(part.get(x) for x in ("error", "waited", "busy", "wide")):
            continue
        check_stop()
        log = logs / f"{part['name']}.log"
        capped = {"stopped": part["stopped"], "failed": part.get("failed", 0), "log": part.get("log", "")}
        if log.exists():
            capped["log"] = capped["log"][:-len(".log")] + "-capped.log"
            shutil.copyfile(log, log.with_name(f"{part['name']}-capped.log"))
        say(f"{part['name']}: stopped at {part['stopped']} reds, none new: runs whole once more, no cap")
        spec = {key: v for key, v in by_name[part["name"]].items() if key != "stop"}
        got = run_part(spec, config, tree, logs, sha)
        rerun([got], [spec], config, tree, logs, sha, known)
        old = {(i["id"], i.get("at")): i for i in part.get("old", [])}
        if carried := [i for i in got.get("new", []) if (i["id"], i.get("at")) in old]:
            got["new"] = [i for i in got["new"] if i not in carried]
            got["old"] = [old[i["id"], i.get("at")] for i in carried]
        got["new_flaky"] = list(dict.fromkeys(part.get("new_flaky", []) + got.get("new_flaky", [])))
        parts[k] = {**got, "capped": capped}
        ran.append(part["name"])
    return ran


def judged(parts: list[dict], plan_parts: list[dict], config: dict, tree: Path, logs: Path, sha: str,
           known: list[dict], minutes, setup_s: float) -> dict:
    """The reds of a gate's parts judged: alone (`rerun`), at the base (`old_reds`), then each part stopped at its
    cap and left with no NEW red run whole (`uncapped`): a cap stopped by reds the base check made old must not ship
    the tests it never ran (review r2, `5fb89980`). The whole runs' new reds get their own base check. Answers the
    result's `base_run`."""
    rerun(parts, plan_parts, config, tree, logs, sha, known)
    first = old_reds(parts, plan_parts, config, logs, sha, minutes(), setup_s)
    if not (ran := uncapped(parts, plan_parts, config, tree, logs, sha, known)):
        return first
    return joined(first, old_reds(parts, plan_parts, config, logs, sha, minutes(), setup_s, names=ran))


def joined(a: dict, b: dict) -> dict:
    """Two base checks' `base_run`s as one: counts summed when both ran; one that did not run adds its why as `also`."""
    if not a or not b:
        return a or b
    if "reds" in a and "reds" in b:
        return {"base": a["base"], "reds": a["reds"] + b["reds"], "old": a["old"] + b["old"],
                "faults": a["faults"] + b["faults"]}
    ran, other = (a, b) if "reds" in a else (b, a)
    return {**ran, "also": other["why"]} if "reds" in ran else {"why": f"{a['why']}; then {b['why']}"}


# ---------------------------------------------------------------- old reds: the base check
# A NEW red is old when it is red at the base too (`base_of`: where the sha left local `main`), in `OLD_RUNS` 2 of 2
# runs alone there, on this machine, at the same `at` with the same first error line: not the branch's, so it moves
# from `new` to the part's `old` with a ready `known-reds.json` entry and its `docs/QUESTIONS.md` row (`listing`), and
# no re-gate is needed. Anything less stays NEW with its `base` words: green once there, red at another line or with
# another error, a bare test timeout, a red with no `at`. Why (the source project): 65 of 83 NEW reds of three parts
# in whole gates were old, found again at each retry of 100-160 min. It runs only where it can spare a re-gate and
# costs less (`unfit`). All or nothing: every verdict is in before any red moves. A head on `main` is judged at its
# merge-base with `origin/main`, what shipped; `ship` refuses old reds judged anywhere else.

OLD_MAX = 3  # NEW reds a gate checks at the base, at most: more is the branch's own break
WORTH = 3  # the gate's own minutes (a re-gate) at least this many times the base runs' (`base_cost`)
OLD_RUNS = 2  # red at the base this many times of this many
TIMEOUT_RED = re.compile(r"Test timeout of \d+ms exceeded|^Failed: Timeout")  # a first line that names no failure


def base_of(config: dict, sha: str) -> str:
    """The sha's merge-base with local `main`, else (a head on `main`) with `origin/main`; "" when each is the sha
    itself or missing."""
    for ref in ("refs/heads/main", "refs/remotes/origin/main"):
        done = run(["git", "merge-base", sha, ref], cwd=config["main"])
        if done.returncode == 0 and (base := done.stdout.strip()) and base != sha:
            return base
    return ""


def base_cost(news: list[tuple[dict, dict]], setup_s: float) -> float:
    """Minutes the base runs take: the setup once, `OLD_RUNS` runs per red at its own time alone (`alone_s`)."""
    return (setup_s + OLD_RUNS * sum(item.get("alone_s", 0) for _, item in news)) / 60


def unfit(news: list[tuple[dict, dict]], parts: list[dict], specs: dict, minutes: float, cost: float) -> str:
    """Why the base check cannot spare a re-gate, "" when it may run: the result's `base_run.why`."""
    if len(news) > OLD_MAX:
        return f"{len(news)} NEW reds, more than {OLD_MAX}"
    if bad := next((p["name"] for p in parts if p.get("error") or p.get("wide")), None):
        return f"a part's ERROR or wide break ({bad})"
    if lost := next((item["id"] for _, item in news if not item.get("at")), None):
        return f"a red with no `at` line to compare ({lost})"
    if far := next((p["name"] for p, _ in news if not specs[p["name"]].get("rerun") or not specs[p["name"]].get("junit")
                    or specs[p["name"]].get("remote")), None):
        return f"part {far} has no `rerun` and `junit` on this machine"
    if minutes < WORTH * cost:
        return f"base runs of {spent(cost)} dearer than 1/{WORTH} of the gate's {spent(minutes)}"
    return ""


def spent(minutes: float) -> str:
    """`2 min`, or `40 s` under a minute (a 3 s gate never reads `0 min`)."""
    return f"{minutes:.0f} min" if minutes >= 1 else f"{minutes * 60:.0f} s"


def at_base(part: dict, spec: dict, config: dict, tree: Path, logs: Path, item: dict, i: int) -> list[dict]:
    """`item` run alone `OLD_RUNS` times in the base's export `tree` by the part's `rerun`, each run read from its
    `junit` report: `{"red": <its red>}`, `{"green": True}`, or `{"error": ...}` (failed with its red not reported)."""
    cmd = spec["rerun"]
    for k in ("id", "name", "classname", "file"):
        cmd = cmd.replace("{" + k + "}", item[k])
    runs = []
    for n in range(OLD_RUNS):
        check_stop()
        for j in glob.glob(str(tree / spec["junit"])):
            Path(j).unlink(missing_ok=True)
        args, shell, cwd = command(spec, config, tree, fill(cmd, part))
        done = run(args, cwd=cwd, shell=shell, env=held_env(part), timeout=spec.get("timeout", 30) * 60,
                   log=logs / f"{part['name']}.base{i}.{n}.log")
        got = parse_junit([Path(p) for p in sorted(glob.glob(str(tree / spec["junit"])))])
        red = next((r for r in got["reds"] if r["id"] == item["id"]), None)
        runs.append({"red": red} if red else {"green": True} if done.returncode == 0 else
                    {"error": f"exit {done.returncode}, its red not in the report"})
    return runs


def classify(item: dict, runs: list[dict], base: str) -> dict:
    """`{"old": bool, "why": str}` for a NEW red, given its runs alone at `base` (`at_base`). The red's id has no line,
    so `at` is compared as it is: a test moved by an edit above it reads as NEW, never as old."""
    if not item.get("at"):
        return {"old": False, "why": "no `at` line to compare: stays new"}
    if TIMEOUT_RED.search(item.get("error", "")):
        return {"old": False, "why": "a bare test timeout names no failure to compare: stays new"}
    if len(runs) < OLD_RUNS:
        return {"old": False, "why": f"{len(runs)} of {OLD_RUNS} runs at the base {base[:8]}: stays new"}
    for k, one in enumerate(runs, 1):
        red = one.get("red")
        why = (f"did not run: {one['error']}" if one.get("error") else "green" if not red
               else f"red at {red.get('at') or 'no line'}, not {item['at']}" if red.get("at") != item["at"]
               else f"red with another error: {red.get('error', '')}" if red.get("error") != item.get("error") else "")
        if why:
            return {"old": False, "why": f"at the base {base[:8]} run {k}: {why}: new"}
    return {"old": True, "why": f"red at the base {base[:8]} {len(runs)} of {len(runs)} alone, at {item['at']}, "
                                f"same error"}


def listing(part: dict, item: dict, base: str, day: str) -> dict:
    """An old red's `known-reds.json` entry and its `docs/QUESTIONS.md` row, both or neither, for whoever ships."""
    entry = {"part": part["name"], "test": item["id"], "at": item["at"], "kind": "red", "machines": [part["machine"]],
             "renderer": part.get("renderer", "any"), "why": f"red at the base {base[:8]} too: not the branch's",
             "source": f"gate.py old red: red at the base {base[:8]} {OLD_RUNS} of {OLD_RUNS} alone ({day})"}
    row = (f"- old red `{item['id']}` at {base[:8]} ({part['name']} on {part['machine']}): red at the base "
           f"{OLD_RUNS} of {OLD_RUNS} alone at `{item['at']}`, first error `{item.get('error', '')}`. Listed {day}; "
           "the fix is open.")
    return {"entry": entry, "row": row}


def old_reds(parts: list[dict], plan_parts: list[dict], config: dict, logs: Path, sha: str, minutes: float,
             setup_s: float, names: list[str] | None = None) -> dict:
    """The gate's NEW reds (of the parts `names`, else all) judged at the base (the section's why); answers the
    result's `base_run`: `{}` with no NEW red, `{"why": ...}` when it did not run, else `base`, `reds`, `old`, `faults`."""
    news = [(p, item) for p in parts if names is None or p["name"] in names for item in p.get("new", [])]
    if not news:
        return {}
    specs = {p["name"]: p for p in plan_parts}
    if why := unfit(news, parts, specs, minutes, base_cost(news, setup_s)):
        return {"why": why}
    if not (base := base_of(config, sha)):
        return {"why": f"no base under {sha[:8]}"}
    say(f"old reds: {len(news)} NEW red(s) run at the base {base[:8]}")
    verdicts, faults = [], []
    try:
        tree = export(base, config, f"{base[:8]}-base-{sha[:8]}")  # two gates at one base never share a tree
    except (Exception, SystemExit) as e:
        return {"base": base, "why": f"export of {base[:8]}: {str(e).splitlines()[0] if str(e) else e!r}"}
    try:
        if config.get("setup"):
            done = run(config["setup"], cwd=str(tree), shell=True, timeout=config.get("setup_timeout", 20) * 60,
                       log=logs / "base-setup.log")
            if done.returncode != 0:
                return {"base": base, "why": f"setup at the base exit {done.returncode}: {tail(logs / 'base-setup.log', 1)}"}
        for p in {id(p): p for p, _ in news}.values():
            lock = Lock(config, [p["lock"]], f"gate-{sha[:8]}", tag=p["name"]) if p.get("lock") else None
            if lock and (waited := lock.take()):
                faults.append({"part": p["name"], "waited": waited})
                verdicts += [(p, item, {"old": False, "why": f"at the base {base[:8]}: did not run: {waited}: new"})
                             for item in p["new"]]
                continue
            try:
                for i, item in enumerate(p["new"]):
                    verdicts.append((p, item, classify(item, at_base(p, specs[p["name"]], config, tree, logs, item, i),
                                                       base)))
            finally:
                if lock:
                    lock.release()
    finally:
        remove(tree)
    day = time.strftime("%Y-%m-%d")
    for p, item, v in verdicts:  # nothing here raises: the reds move only once all are judged
        if v["old"]:
            p["new"].remove(item)
            p.setdefault("old", []).append({**item, "why": v["why"], "listing": listing(p, item, base, day)})
        else:
            item["base"] = v["why"]
    return {"base": base, "reds": len(news), "old": sum(v["old"] for *_, v in verdicts), "faults": faults}


def fresh(part: dict, known: list[dict]) -> list[dict]:
    """The part's reds that need runs alone (`needed`): not listed as plain reds."""
    return [r for r in part.get("reds", []) if needed(listed(r, part, known))]


def threshold(part: dict, config: dict) -> int:
    return max(int(config["wide_least"]), math.ceil(float(config["wide_share"]) * (part.get("passed", 0) + part.get("failed", 0))))


def attempt(part: dict, known: list[dict]) -> dict:
    out = {"passed": part.get("passed", 0), "failed": part.get("failed", 0), "new": len(fresh(part, known)),
           "ids": [r["id"] for r in fresh(part, known)][:5], "log": part.get("log", "")}
    return {**out, **{k: part[k] for k in ("error", "waited") if part.get(k)}}


def quiet(config: dict, sha: str) -> str:
    limit, top, start, told = float(config["quiet_minutes"]), float(config["quiet_cpu"]), time.monotonic(), None
    rooms = [Slot(config, room, int(config[f"{room}_slots"]), f"gate-{sha[:8]}", "quiet") for room in ("cpu", "software")]
    while True:
        busy, cpu, waited = sum(len(s.holders()) for s in rooms), CPU(), (time.monotonic() - start) / 60
        if not busy and cpu < top:
            return f"quiet after {waited:.0f} min (CPU {cpu:g}%)"
        if waited >= limit:
            return f"not quiet after {limit:g} min (CPU {cpu:g}%, {busy} other runs): retried anyway"
        if (now := f"waiting for a quiet machine to retry: CPU {cpu:g}%, {busy} other runs") != told:
            say(now)
            told = now
        check_stop()
        time.sleep(WAIT_S)


def wide(part: dict, spec: dict, config: dict, tree: Path, logs: Path, sha: str, known: list[dict]) -> bool:
    """The guard on one part (`rerun`'s, before any run alone): whether it judged the part here (the retry errored
    or waited: the first pass's reds stand, unjudged; or still over: `wide`). False: judge as any part."""
    if (n := len(fresh(part, known))) <= (limit := threshold(part, config)):
        return False
    first, log = attempt(part, known), logs / f"{part['name']}.log"
    if log.exists():
        first["log"] = first["log"][:-len(".log")] + "-first.log"
        shutil.copyfile(log, log.with_name(f"{part['name']}-first.log"))
    say(f"{part['name']}: {n} new reds, over {limit}: one whole quiet retry instead of {n} runs alone")
    calm = quiet(config, sha)
    got = run_part(spec, config, tree, logs, sha)
    second = {**attempt(got, known), "after": calm}
    if got.get("error") or got.get("waited"):  # no evidence: the first pass stands, never GREEN
        key = "error" if got.get("error") else "waited"
        part.update(attempts=[first, second], unjudged=n, **{key: "quiet retry: " + got[key]})
        return True
    keep = {k: part[k] for k in ("known", "green_alone", "new", "new_flaky")}
    part.clear()
    part.update(got, attempts=[first, second], **keep)
    if (n := len(fresh(part, known))) <= limit:
        return False
    judge_reds(part, {**spec, "rerun": ""}, config, tree, logs, known, None)  # no runs alone: each not listed is new
    part["wide"] = f"wide break: {n} new reds after a quiet retry ({first['new']} in the first pass; over {limit}, so none rerun alone)"
    return True


def verdict(parts: list[dict]) -> str:
    worst = 0
    for p in parts:
        worst = max(worst, 5 if p.get("error") else 4 if p.get("new") else 3 if p.get("waited") else 2 if p.get("busy")
                    else 1 if p.get("failed") else 0)
    return VERDICTS[worst]


def duration(s: float) -> str:
    m, s = divmod(int(round(s)), 60)
    return f"{m}m{s:02d}s"


def part_text(p: dict) -> str:
    if p.get("busy"):
        return f"{p['name']} BUSY ({p['reason']})"
    if p.get("error"):
        return f"{p['name']} ERROR"
    if p.get("waited") and "unjudged" not in p:  # nothing ran
        return f"{p['name']} WAITED"
    if p.get("single") and not p.get("failed"):
        return f"{p['name']} ok"
    text = f"{p['name']} {p.get('passed', 0)}/{p.get('failed', 0)}"
    if p.get("failed"):
        bits = ([f"known {p['known']}"] + ([f"alone {p['green_alone']}"] if p["green_alone"] else [])
                + ([f"waited {p['unjudged']}"] if "unjudged" in p else [])
                + ([f"old {count(p['old'])}"] if p.get("old") else []) + [f"new {count(p['new'])}"])
        text += f" ({', '.join(bits)})"
    return text


def status_line(r: dict) -> str:
    bits = [f"GATE {r['sha'][:8]} {r['verdict']} {duration(r['seconds'])}"] + [part_text(p) for p in r["parts"]]
    bits += [f"{s['name']} off ({s['reason']})" for s in r["skipped"]]
    if r.get("new_flaky"):
        bits.append(f"new-flaky {len(r['new_flaky'])} ({', '.join(f['part'] + ' ' + f['id'] for f in r['new_flaky'])})")
    if r.get("stopped"):
        bits.append(f"stopped: {r['stopped']}")
    bits.append("shipped: " + ((r.get("shipped") or {}).get("summary") or "no"))
    return " | ".join(bits)


def details(r: dict) -> list[str]:
    lines = []
    for p in r["parts"]:
        if p.get("error"):
            lines.append(f"  ERROR {p['name']}: {p['error']} (log {p['log']})")
        if p.get("waited"):
            done = f"{p['unjudged']} red(s) unjudged" if "unjudged" in p else "nothing ran"
            lines.append(f"  WAITED {p['name']}: {p['waited']}: {done}; run again when the holder is done")
        if p.get("moved"):
            lines.append(f"  MOVED {p['name']}: {p['moved']}")
        if p.get("wide"):
            lines.append(f"  WIDE {p['name']}: {p['wide']}; first pass {p['attempts'][0]['log']}")
        if p.get("stopped") and p.get("new"):
            lines.append(f"  CAP {p['name']}: stopped at {p['stopped']} reds (a lane's first pass); the tests after "
                         "them never ran")
        for item in p.get("new", []):
            alone = f", alone {item['alone']}" if item.get("alone") else ""
            before = f" [{item['seen']}]" if item.get("seen") else ""  # the red history (`mark_seen`)
            base = f"; {item['base']}" if item.get("base") else ""  # the base check (`old_reds`)
            lines.append(f"  NEW {p['name']} {item['id']}{alone}: {item['error']}{before}{base} (log {p['log']})")
        for item in p.get("old", []):
            lines.append(f"  OLD {p['name']} {item['id']}: {item['why']}; list it: its `listing` in the json")
    if b := r.get("base_run"):
        lines.append(f"  BASE {b['base'][:8]}: {b['reds']} NEW red(s) run there alone, {b['old']} old"
                     + "".join(f"; {f['part']} waited: {f['waited']}" for f in b["faults"])
                     + (f"; a second check not run: {b['also']}" if b.get("also") else "")
                     if "reds" in b else f"  BASE not run: {b['why']}")
    return lines


def show(r: dict, quiet: bool, note: str = "") -> str:
    lines = [*([note] if note else []), status_line(r), *details(r)]
    if quiet:
        if len(lines) > QUIET_LINES - 1:
            lines = lines[: QUIET_LINES - 2] + [f"  ... {len(lines) - QUIET_LINES + 2} more in the log"]
        lines.append(f"log: {r['logs']}")
    return "\n".join(lines)


def logs_of(config: dict, plan: dict) -> Path:
    """A run's folder: `.work/ci/<sha8>`, or `<sha8>.only` for a `--only` run."""
    return out_dir(config) / (plan["sha"][:8] + (".only" if plan["mode"] == "only" else ""))


def take(logs: Path, more: str = "") -> bool:
    """`run`'s mark of its folder: `gate.pid` with this pid (and `OPENCODE_SESSION_ID`: whose gate; coord-beat drops
    the waits of a gate whose pid is gone; `more`: its `sha` and `branch` lines, which `stop_older` reads), made
    exclusively, so of two runs of one commit one gets it. False while
    the mark's gate lives (`live`): nothing made, wiped or written. A dead gate's mark is replaced once, and only
    while it is the mark judged dead (`drop_if`): a run that took it in between wins."""
    pid = logs / "gate.pid"
    sid = os.environ.get("OPENCODE_SESSION_ID", "")
    logs.mkdir(parents=True, exist_ok=True)
    for attempt in range(2):
        try:
            fd = os.open(pid, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        except FileExistsError:
            try:
                text = pid.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return False
            if attempt or live(pid, text):
                return False
            drop_if(pid, text.strip())
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f"pid {os.getpid()}\n" + (f"session {sid}\n" if sid else "") + more)
        return True
    return False


def refused(logs: Path, sha: str) -> str:
    """The one line of a `run` refused by `take`: the live gate's pid and since when, and what to run instead."""
    pid = logs / "gate.pid"
    try:
        found, at = PID.search(pid.read_text(encoding="utf-8", errors="replace")), pid.stat().st_mtime
    except OSError:
        found, at = None, None
    since = time.strftime("%H:%M:%S", time.localtime(at)) if at is not None else "?"
    return (f"GATE {sha[:8]} RUNNING - a gate of this commit runs (pid {found.group(1) if found else '?'}, since "
            f"{since}): its logs are {logs}; its result: `gate.py wait {sha[:8]}"
            f"{' --only' if logs.name.endswith('.only') else ''}`")


def clear(logs: Path) -> None:
    """An earlier run's files go before this run writes; its own mark (`take`) stays."""
    for old in logs.iterdir():
        if old.name == "gate.pid":
            continue
        if old.is_dir() and not old.is_symlink():
            shutil.rmtree(old, ignore_errors=True)
        else:
            old.unlink(missing_ok=True)


LOOK_S = 5  # `wait`: a look at the run folder this often
READ_S = 20  # `wait`: a json that does not parse is read again for this long (being written)
START_S = 60  # `wait`: a gate started beside it marks its folder only after Python's start, the config and
# `git rev-parse`; until then no mark newer than `wait`'s start answers NONE or DEAD


def mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def running(folder: Path, path: Path) -> bool:
    """A gate of the run `folder` lives (its `gate.pid`, `live`) and wrote no json (`path`) as new as its mark."""
    pid = folder / "gate.pid"
    try:
        text = pid.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    marked, done = mtime(pid), mtime(path)
    return live(pid, text) and not (done is not None and marked is not None and done >= marked)


def later(out: Path, sha: str) -> str:
    """`wait` without `--only`: of `<sha8>` and `<sha8>.only`, the run whose mark or json is newer; `<sha8>` when
    neither is there."""
    def newest(name: str) -> float:
        return max([t for t in (mtime(out / name / "gate.pid"), mtime(out / f"{name}.json")) if t is not None] or [-1])
    return max((sha[:8], sha[:8] + ".only"), key=newest)  # a tie (neither there): the first


def wait(out: Path, sha: str, only: bool, sleep=time.sleep, clock=time.time) -> tuple[str, int]:
    """Silent while the run's gate lives (`running`), then its lines (`show`, quiet: at most `QUIET_LINES`) and
    `exit_of` its json: one call instead of a sleep loop and a read of the json. Without `only` the run is the later
    of `<sha8>` and `<sha8>.only` (`later`). A json older than `wait`'s own start gets the first line `no live gate:
    the result of <HH:MM:SS>, <n> min ago`. Its gate dead with no newer json: one `DEAD` line naming its folder; no
    gate and no json: `NONE`; both exit 1, once `wait` has looked for `START_S` with no mark newer than its start.
    A json that does not parse is looked at again, for `READ_S`."""
    name = sha[:8] + ".only" if only else later(out, sha)
    folder, path, since, unread = out / name, out / f"{name}.json", clock(), None
    while True:
        if running(folder, path):
            sleep(LOOK_S)
            continue
        marked, done = mtime(folder / "gate.pid"), mtime(path)
        if done is None or (marked is not None and done < marked):  # no result of the newest mark
            if clock() - since < START_S and (marked is None or marked < since):  # a gate starting: not marked yet
                sleep(LOOK_S)
                continue
            if marked is not None:
                return f"GATE {sha[:8]} DEAD: its gate ended with no result after it (logs: {folder})", 1
            return f"GATE {sha[:8]} NONE: no gate and no run ({path})", 1
        try:
            result = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:  # being written: looked at again
            unread = unread if unread is not None else clock()
            if clock() - unread >= READ_S:
                return f"GATE {sha[:8]} UNREADABLE: {path}: {str(exc).splitlines()[0] if str(exc) else exc!r}", 1
            sleep(LOOK_S)
            continue
        note = "" if done >= since else (f"no live gate: the result of {time.strftime('%H:%M:%S', time.localtime(done))}"
                                       f", {int((since - done) // 60)} min ago")
        return show(result, quiet=True, note=note), exit_of(result)


def exit_of(result: dict) -> int:
    return 0 if result["verdict"] in SHIPPABLE else EXIT_HELD if result["verdict"] == "STOPPED" else 1


def do_run(config: dict, plan: dict, keep: bool, queue: bool = False, name: str = "") -> dict:
    """The run itself, its folder's mark already taken (`take`): the older gates of branch `name` stopped
    (`stop_older`), a gate slot (`gate_turn`; `Held` raised from it), then the parts. A `stop` read in any wait or
    before a part ends it STOPPED, the parts run so far kept."""
    sha, started = plan["sha"], time.monotonic()
    logs = logs_of(config, plan)
    folder = logs.name
    logs.mkdir(parents=True, exist_ok=True)
    clear(logs)
    known = load_known()
    mark_stop(plan, config, name, known)
    (logs / "plan.txt").write_text(describe(plan) + "\n", encoding="utf-8")
    SAY_LOG[:], STOP_AT[:] = [logs / "gate.log"], [logs / "stop"]
    if older := stop_older(config, logs, sha, name):
        say(f"stopped the older gate(s) of {name}: {', '.join(older)}")
    parts, stopped, base_run, setup_s = [], "", {}, 0.0
    with gate_turn(config, sha, needs_slot(plan), queue):
        tree = export(sha, config)
        try:
            if config.get("setup"):
                began = time.monotonic()
                done = run(config["setup"], cwd=str(tree), shell=True, timeout=config.get("setup_timeout", 20) * 60,
                           log=logs / "setup.log")
                setup_s = time.monotonic() - began
                if done.returncode != 0:
                    parts.append({"name": "setup", "machine": config["name"], "where": "host", "rc": done.returncode,
                                  "error": f"setup exit {done.returncode}: {tail(logs / 'setup.log', 1)}",
                                  "log": str((logs / 'setup.log').relative_to(config["main"])).replace("\\", "/")})
            if not parts:
                for p in plan["parts"]:
                    check_stop()
                    parts.append(run_part(p, config, tree, logs, sha))
                base_run = judged(parts, plan["parts"], config, tree, logs, sha, known,
                                  lambda: (time.monotonic() - started) / 60, setup_s)
                mark_seen(config, sha, parts)
        except Stopped as e:
            stopped = str(e)
        finally:
            if not keep:
                remove(tree)
    flaky = [{"part": p["name"], "id": i} for p in parts for i in p.get("new_flaky", [])]
    result = {"sha": sha, "at": round(time.time()), "verdict": "STOPPED" if stopped else verdict(parts),
              "seconds": round(time.monotonic() - started), "mode": plan["mode"],
              "base": plan["base"], "options": plan["options"], "parts": parts, "skipped": plan["skipped"],
              "new_flaky": flaky, "shipped": {}, "logs": str(logs.relative_to(config["main"])).replace("\\", "/") + "/",
              **({"stopped": stopped} if stopped else {}), **({"base_run": base_run} if base_run else {}),
              **({"old_base": base_run["base"]} if base_run.get("old") else {})}
    result["line"] = status_line(result)
    data = json.dumps(result, indent=1)
    (out_dir(config) / f"{folder}.json").write_text(data, encoding="utf-8")
    (logs / "result.json").write_text(data, encoding="utf-8")
    history(config, result)
    return result


HISTORY = ("# Gate runs\n\nAppended by `tools/ci/gate.py`: one line per run, one per new red and new flaky test. Never "
           "read by an agent; the vault turns each line into a note (`tools/vault/README.md`, Logs).\n\n")


def history_lines(r: dict, stamp: str) -> list[str]:
    """The gate's history in the vault's log shape: `- date time TYPE key=value ...`."""
    q = lambda s: " ".join(str(s).replace('"', "'").split())[:160]
    parts = ", ".join(f"{p['name']} {p.get('passed', 0)}/{p.get('failed', 0)}" for p in r["parts"])
    new = sum(count(p.get("new", [])) for p in r["parts"])
    lines = [f'- {stamp} GATE verdict={r["verdict"]} sha={r["sha"][:8]} mode={r["mode"]} seconds={r["seconds"]} '
             f'new={new} flaky={len(r.get("new_flaky", []))} parts="{q(parts)}"']
    for p in r["parts"]:
        flaky = set(p.get("new_flaky", []))
        for kind, items in (("RED", p.get("new", [])), ("FLAKY", [i for i in p.get("reds", []) if i.get("id") in flaky])):
            for item in items:
                lines.append(f'- {stamp} {kind} test="{q(item.get("name") or item.get("id", "?"))}" part={p["name"]} '
                             f'machine={p.get("machine", "?")} sha={r["sha"][:8]}'
                             + (f' file="{q(item["file"])}"' if item.get("file") else ""))
    return lines


def history(config: dict, r: dict) -> None:
    """Append the run to `<main>/.work/log/gate.md` (red history by test and machine, gate times). Never fails the gate."""
    try:
        path = Path(config["main"]) / ".work" / "log" / "gate.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(history_lines(r, datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))) + "\n"
        with path.open("a", encoding="utf-8", newline="\n") as f:
            f.write((HISTORY if f.tell() == 0 else "") + text)
    except (OSError, KeyError, TypeError) as e:
        say(f"gate history not written: {e}")


# ---------------------------------------------------------------- the red history
# Per (part, test id): the gates it was red in and NEW in, the first sha it was NEW at, derived from the per-sha
# results `.work/ci/<sha8>.json` the gate already writes: no file of its own, none rewritten by many gates. A NEW
# line says `NEW in 5 gates since 3c5a6ad0`, so a red found again at every retry reads apart from a fresh one. Why
# (the source project): 65 of 83 NEW reds of three parts were NEW in an earlier gate too, and nothing said so. A sha
# counts once (a rerun overwrites its file); gates are ordered by the result's `at` (its end), never the file's
# time, which `ship` moves when it writes `shipped`. A reader: it judges nothing.

GATE_JSON = re.compile(r"^[0-9a-f]{8}\.json$")  # `<sha8>.json`: never `.only`, `machine.json` or the rest


def gates(folder: Path) -> list[dict]:
    """The gates' results in `folder`, oldest first by `at` (the file's time for a result with none); a file not read
    or not a gate's (no `sha` or `parts`) is left out."""
    out = []
    for path in Path(folder).glob("*.json"):
        if not GATE_JSON.match(path.name):
            continue
        try:
            data, written = json.loads(path.read_text(encoding="utf-8")), path.stat().st_mtime
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("sha") and isinstance(data.get("parts"), list):
            at = data.get("at")
            out.append({**data, "at": at if isinstance(at, (int, float)) and not isinstance(at, bool) else written})
    return sorted(out, key=lambda g: (g["at"], g["sha"]))


def red_history(results: list[dict], skip: str = "") -> dict[tuple[str, str], dict]:
    """Per `(part, id)`: `red` (the gates it was red in, known or not), `new` (those it was NEW in), `first` (the sha8
    of its first NEW gate, "" if never), `last`, `shas` (its red gates' sha8s, oldest first). `skip`: a sha (8
    characters at least) left out, the gate judged now."""
    if skip and len(skip) < 8:  # a shorter prefix would skip many gates
        raise ValueError(f"skip {skip!r}: give at least 8 characters of the sha")
    out: dict[tuple[str, str], dict] = {}
    for result in results:
        sha = result["sha"][:8]
        if skip and result["sha"].startswith(skip[:8]):
            continue
        for part in result["parts"]:
            new, old = ({i["id"] for i in part.get(k, []) if isinstance(i, dict) and i.get("id")} for k in ("new", "old"))
            items = {i["id"]: i for i in [*part.get("reds", []), *part.get("new", []), *part.get("old", [])]
                     if isinstance(i, dict) and i.get("id")}
            for test in sorted(items):
                h = out.setdefault((part["name"], test), {"part": part["name"], "id": test, "red": 0, "new": 0,
                                                          "old": 0, "first": "", "last": "", "shas": [],
                                                          "file": items[test].get("file", ""),
                                                          "classname": items[test].get("classname", "")})
                h.update(red=h["red"] + 1, last=sha, shas=[*h["shas"], sha])
                if test in new:
                    h.update(new=h["new"] + 1, first=h["first"] or sha)
                if test in old:
                    h["old"] += 1
    return out


def seen(hist: dict, part: str, test: str) -> str:
    """A NEW red's words: `NEW in 5 gates since 3c5a6ad0`, `old in 5 gates` (red at the base each time), `red in 2
    gates, never NEW` (known there, `, old in 1` when the base check judged it old in some), or "" for a red no earlier
    gate had."""
    h = hist.get((part, test))
    if not h:
        return ""
    if h["new"]:
        return f"NEW in {h['new']} gate{'s' if h['new'] > 1 else ''} since {h['first']}"
    if h.get("old", 0) == h["red"]:
        return f"old in {h['red']} gate{'s' if h['red'] > 1 else ''}"
    return f"red in {h['red']} gate{'s' if h['red'] > 1 else ''}, never NEW" + (f", old in {h['old']}" if h.get("old") else "")


def hot(hist: dict, part: str | None = None, least: int = 1, within: set[str] | None = None) -> list[str]:
    """The ids red in at least `least` gates (of `part`, or any), most gates first; `within`: only those red in one of
    these sha8s (`recent`)."""
    rows = [h for h in hist.values() if (part is None or h["part"] == part) and h["red"] >= least
            and (within is None or within & set(h["shas"]))]
    return [h["id"] for h in sorted(rows, key=lambda h: (-h["red"], -h["new"], h["id"]))]


def recent(results: list[dict], last: int) -> set[str]:
    """The sha8s of the last `last` gates (`gates` order: oldest first)."""
    return {g["sha"][:8] for g in results[-last:]} if last > 0 else set()


# ---------------------------------------------------------------- the fail-first order
# A part with `"order": true` (and `files_cmd`, `match`, `junit`) runs its test files the likeliest red first, so a
# real red shows in its log in minutes, not at the end of an hour: first the files of its tests red in the last
# `ORDER_GATES` gates (most gates first), then the files the diff changed, then the rest. Two runs of `files_cmd`, the
# first two groups, then the rest: a runner may sort the files it is given (Playwright walks its test folder by name and
# only filters by them), so only a run of their own keeps them first. Order only, no early stop: every file still
# runs, and the verdict is the same in any order (a stop with its one red green alone would say KNOWN-RED with the
# rest unrun). No red before and no changed file: the part runs its `cmd` whole, as without `order`.

ORDER_GATES = 20


def tracked(sha: str, root) -> list[str]:
    return git("ls-tree", "-r", "--name-only", sha, cwd=root).splitlines()


def file_of(red: dict, files: list[str]) -> str:
    """The test file of a red (its history entry): the report's `file`, else the file its classname names
    (`tests.test_x.TestY` is `tests/test_x.py`; Playwright's `login.spec.ts`); "" when none of `files` fits."""
    want, cls = (red.get("file") or "").replace("\\", "/"), red.get("classname") or red.get("id", "").split("::")[0]
    for f in files:
        dotted = f.rsplit(".", 1)[0].replace("/", ".")
        if want and (f == want or f.endswith("/" + want)):
            return f
        if not want and cls and (cls in (f, dotted) or f.endswith("/" + cls) or cls.startswith(dotted + ".")):
            return f
    return ""


def fail_first(files: list[str], red: list[str], changed: list[str]) -> list[list[str]]:
    """`files` as the runs that keep the order: those of `red` (most gates first) and `changed`, then the rest; the
    same files, each once. None when nothing goes first."""
    given = list(dict.fromkeys(files))
    have = set(given)
    first = [f for f in dict.fromkeys([*red, *changed]) if f in have]
    return [run for run in (first, [f for f in given if f not in first]) if run] if first else []


def order_part(part: dict, config: dict, sha: str, changed: list[str]) -> None:
    """`runs` (`fail_first`) and the plan's words on an ordered part."""
    files = [f for f in tracked(sha, config["main"]) if matches(f, part.get("match", []))]
    results = gates(out_dir(config))
    hist = red_history(results, skip=sha)
    ids = hot(hist, part["name"], within=recent(results, ORDER_GATES))
    red = [f for f in (file_of(hist[(part["name"], i)], files) for i in ids) if f]
    mine = [f for f in changed if f in set(files)]
    if runs := fail_first(files, red, mine):
        first = runs[0]
        part["runs"] = runs
        part["ordered"] = (f"{len(set(red) & set(first))} red before, {len(set(first) - set(red))} changed first "
                           f"of {len(files)} files")
    else:
        part["ordered"] = "nothing red before or changed: one run"


def ordered(part: dict) -> bool:
    """A part `order` applies to: `"order": true` with `files_cmd`, `match` and `junit`, on this machine."""
    return (part.get("order") is True and bool(part.get("files_cmd")) and bool(part.get("match"))
            and bool(part.get("junit")) and not part.get("remote"))


def mark_seen(config: dict, sha: str, parts: list[dict]) -> None:
    """Each NEW red's `seen` words from the earlier gates (this sha's own result left out). Never fails the gate."""
    if not any(p.get("new") for p in parts):
        return
    try:
        hist = red_history(gates(out_dir(config)), skip=sha)
    except (OSError, KeyError, TypeError, ValueError) as e:
        say(f"red history not read: {e}")
        return
    for p in parts:
        for item in p.get("new", []):
            if words := seen(hist, p["name"], item["id"]):
                item["seen"] = words


# ---------------------------------------------------------------- ship

class ShipError(Exception):
    def __init__(self, step: str, reason: str):
        super().__init__(step)
        self.step, self.reason = step, " ".join(reason.split())[:200]


def main_worktree(config: dict) -> Path:
    """The worktree with `main` checked out (`ship.tree` in the config overrides)."""
    if (config.get("ship") or {}).get("tree"):
        return Path(config["ship"]["tree"])
    tree = None
    for line in git("worktree", "list", "--porcelain", cwd=config["main"]).splitlines():
        if line.startswith("worktree "):
            tree = line[9:]
        elif line.strip() == "branch refs/heads/main" and tree:
            return Path(tree)
    raise SystemExit("no worktree has main checked out")


def ship(sha: str, a, config: dict) -> str:
    """Only after a GREEN or KNOWN-RED gate of this very sha, from the main worktree at that sha. In order: fetch
    (MOVED when origin/main is no longer under the sha), the ROADMAP check, the merge log and its commit, the push,
    the vault, the deploy (not for a docs-only diff) and its health check, the remote's fast-forward."""
    short, tree, steps = sha[:8], main_worktree(config), []
    path = out_dir(config) / f"{short}.json"
    result = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if git("rev-parse", "HEAD", cwd=tree) != sha and not a.dry_run:
        return f"SHIP {short} FAIL tree: {tree} is not at the gated sha"

    def step(name: str, args, check=True, shell=False, env=None) -> str:
        steps.append(name)
        if a.dry_run:
            print(f"  would run ({name}): {args if isinstance(args, str) else ' '.join(map(str, args))}")
            return ""
        wait = GIT_STEP_S.get(name)
        if wait:  # a hook, a credential prompt or a dead network held the ship for good: bounded, no stdin, no prompt
            env = {**(env or os.environ), "GIT_TERMINAL_PROMPT": "0"}
        done = run(args, cwd=str(tree), shell=shell, env=env, timeout=wait or 30 * 60,
                   stdin=subprocess.DEVNULL if wait else None)
        if wait and done.returncode == -9 and done.stderr == "timed out":
            raise ShipError(name, f"timed out after {wait}s (a hook, a prompt or the network)")
        if check and done.returncode != 0:
            raise ShipError(name, (done.stderr or done.stdout or f"exit {done.returncode}").strip().splitlines()[-1])
        return done.stdout

    if "origin" not in run(["git", "remote"], cwd=str(tree)).stdout.split():  # ship pushes there: nothing done yet
        return (f"SHIP {short} NO REMOTE: {tree} has no git remote `origin`, which ship fetches and pushes; add it "
                f"(`git remote add origin <url>`), then ship again")
    try:
        fetched = run(["git", "fetch", "-q", "origin"], cwd=str(tree), env=git_env(), timeout=GIT_NET_S)
        if fetched.returncode != 0:
            raise ShipError("fetch", "git fetch failed: " + ((fetched.stderr or "").strip().splitlines() or ["?"])[0])
        if not result or result.get("sha") != sha or result.get("mode") == "only":
            return f"SHIP {short} NOT-GATED: no full gate of this sha (run `gate.py run {short}` first)"
        if result["verdict"] not in SHIPPABLE:
            return f"SHIP {short} NOT-GREEN: the gate said {result['verdict']}"
        if run(["git", "merge-base", "--is-ancestor", "origin/main", sha], cwd=str(tree)).returncode != 0:
            return f"SHIP {short} MOVED: origin/main moved past the merge's base; merge it and gate again"
        # old reds judged at local main's tip (a gate before the fast-forward onto main) may be unshipped reds of other
        # branches: only those judged where origin/main as fetched meets the sha hold (`old_reds`)
        if n_old := sum(len(p.get("old") or []) for p in result.get("parts") or []):
            shipped = run(["git", "merge-base", sha, "origin/main"], cwd=str(tree)).stdout.strip()
            if result.get("old_base") != shipped:
                return (f"SHIP {short} NOT-GREEN: {n_old} old red(s) judged at {(result.get('old_base') or 'no base')[:8]}, "
                        f"not at origin/main's {shipped[:8] or '(none)'}: gate it again")
        files = git("diff", "--name-only", "origin/main", sha, cwd=tree).split()
        roadmap = run(["git", "show", f"{sha}:docs/ROADMAP.md"], cwd=str(tree)).stdout
        open_rows = [l for l in roadmap.splitlines() if l.startswith("|") and f"`{a.batch}`" in l and "✅" not in l]
        if open_rows and not a.no_roadmap:
            return f"SHIP {short} ROADMAP: `{a.batch}` has a docs/ROADMAP.md row not marked ✅ (or --no-roadmap)"
        code = [f for f in files if not matches(f, config["docs_only"])]
        cfg = config.get("ship") or {}
        up = a.up or ((f"yes, redeployed and healthy" if cfg.get("deploy") else "no deploy configured") if code else "no, docs only")
        if (tree / "tools/work/merge-log.py").exists() and (tree / "docs/MERGES.md").exists():
            cause = a.from_ or cause_of(a.batch, tree, config["main"])  # the spec, then the report's From: line
            if not cause:
                raise ShipError("cause", f"NO CAUSE: no --from, no docs/specs/{a.batch}.md, no From: line in its report")
            try_ = a.try_ or try_of(a.batch, tree, config["main"])  # the spec's Try, else the report's
            if not try_:
                raise ShipError("cause", f"NO TRY: no --try, no **Try:** in docs/specs/{a.batch}.md, no Try in "
                                         f".work/{a.batch}/'s reports")
            step("merge-log", [sys.executable, "-I", "tools/work/merge-log.py", "--batch", a.batch, "--sha", short,
                               "--what", a.what, "--up", up, "--try", try_, "--from", cause])
            step("commit", ["git", "commit", "-q", "-m", f"Merge log: {a.batch}", "--", "docs/MERGES.md"])
        pushed = sha if a.dry_run else git("rev-parse", "HEAD", cwd=tree)
        step("push", ["git", "push", "-q", "origin", "HEAD:main"], env=git_env())
        vault = "skip"
        if (tree / "tools/vault/vaultify.py").exists():
            out = step("vault", [sys.executable, "-I", "tools/vault/vaultify.py", "--rev", "origin/main"], check=False)
            try:
                v = json.loads(out.strip().splitlines()[-1])
                vault = f"{v['written']}/{v['misses']}"
            except (IndexError, ValueError, KeyError):
                vault = "dry" if a.dry_run else "?"
        deployed = "no"
        if code and cfg.get("deploy") and config.get("autodeploy") and not a.dry_run:
            import autodeploy                                # the app follows main: its runner and lock, no 2nd build
            steps.append("deploy")
            autodeploy.mark(config)
            if autodeploy.run(config, tree, wait=True):
                raise ShipError("deploy", (autodeploy.read_state(config).get("tail") or ["autodeploy: FAIL"])[-1])
            deployed = "yes"
        elif code and cfg.get("deploy"):
            step("deploy", cfg["deploy"], shell=True)
            deployed = "yes"
            if cfg.get("health") and not a.dry_run:
                healthy(cfg["health"])
        remote = remote_ff(config, step, short)
    except ShipError as e:
        line = f"SHIP {short} FAIL {e.step}: {e.reason}"
    else:
        flaky = result.get("new_flaky") or []
        old = [f"{p['name']}:{i['id']}" for p in result.get("parts") or [] for i in p.get("old") or []]
        line = (f"SHIP {short} OK pushed={pushed[:8]} deploy={deployed} vault={vault} remote={remote}"
                + (f" new-flaky={','.join(f['part'] + ':' + f['id'] for f in flaky)} (list it in tools/ci/known-reds.json)" if flaky else "")
                + (f" old={','.join(old)} (list each: its `listing` in .work/ci/{short}.json)" if old else "")
                + (" (dry run: nothing changed)" if a.dry_run else ""))
        if not a.dry_run:
            result["shipped"] = {"summary": f"{pushed[:8]} deploy={deployed}", "line": line, "steps": steps}
            result["line"] = status_line(result)
            path.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return line


def cause_of(batch: str, tree: Path, main) -> str:
    """The merge's default cause (tools/work/cause.py, `merge-cause`): the spec in `tree`, then the `From:` line of
    `<main>/.work/<id>/report.md`; "" when there is none or the tree has no cause.py."""
    sys.path.insert(0, str(Path(tree) / "tools" / "work"))
    try:
        from cause import cause_in
    except ImportError:
        return ""
    return cause_in(batch, Path(tree), Path(main))


def try_of(batch: str, tree: Path, main) -> str:
    """The ship's default `--try` (tools/work/cause.py `try_in`, merge-log.py's reader too): the spec's `**Try:**` in
    `tree`, else the Try of `<main>/.work/<id>/`'s newest report."""
    sys.path.insert(0, str(Path(tree) / "tools" / "work"))
    try:
        from cause import try_in
    except ImportError:
        return ""
    return try_in(batch, Path(tree), Path(main))


def healthy(url: str) -> None:
    for _ in range(10):
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                if r.status == 200:
                    return
        except OSError:
            time.sleep(3)
    raise ShipError("health", f"{url} did not answer 200")


def remote_ff(config: dict, step, short: str) -> str:
    """The remote machine's checkout fast-forwarded to the pushed main (a push of a temp branch, then `--ff-only`
    there). `skip` with no `remote.git`; a failure is reported, the ship stands."""
    r = config.get("remote") or {}
    if not r.get("git") or config.get("no_remote"):
        return "skip"
    tmp = f"ci/ship-{short}"
    try:
        step("remote-push", ["git", "push", "-q", "-f", r["git"], f"HEAD:refs/heads/{tmp}"], env=git_env())
        step("remote-ff", ["ssh", *SSH_OPTS, r["ssh"], f"cd {r.get('repo', '.')} && {{ git merge -q --ff-only {tmp}; rc=$?; git branch -q -D {tmp}; exit $rc; }}"])
    except ShipError as e:
        return f"fail({e.reason[:60]})"
    return "ok"


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="this machine's config (default: <main tree>/.work/ci/machine.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run"):
        p = sub.add_parser(name)
        p.add_argument("sha", nargs="?", default="HEAD")
        p.add_argument("--base", help="what the diff is measured against (default: ci.json's base, else local main, else origin/main)")
        group = p.add_mutually_exclusive_group()
        group.add_argument("--parts", nargs="+", help="these parts only, whatever the diff")
        group.add_argument("--all", action="store_true", help="every part")
        group.add_argument("--only", nargs="+", help="quiet: part names or test files (a part's `match`); never shippable")
        p.add_argument("--no-remote", action="store_true", help="this machine only: no part on the remote machine")
        p.add_argument("--stack", type=int, help="each locked part on the Nth lock of its `lock` list, never moved "
                                                  "(without it a --only run takes a free one by itself)")
        if name == "run":
            p.add_argument("--keep", action="store_true", help="keep the export (.work/ci/src/<sha8>)")
            p.add_argument("--queue", action="store_true", help="all gate slots taken: wait in the gate line "
                                                                 "(gate_wait_minutes), not HELD")
        else:
            p.add_argument("--json", action="store_true")
    p = sub.add_parser("status")
    p.add_argument("sha", nargs="?", default="HEAD")
    p = sub.add_parser("wait")
    p.add_argument("sha", nargs="?", default="HEAD")
    p.add_argument("--only", action="store_true", help="the --only run's result (default: the later of the two)")
    p = sub.add_parser("ship")
    p.add_argument("sha")
    p.add_argument("--batch", required=True)
    p.add_argument("--what", required=True)
    p.add_argument("--try", dest="try_", help="the merge log's Try (default: the spec's **Try:**, else the batch's report's)")
    p.add_argument("--up", help="the merge log's Up (default: from the diff and the deploy)")
    p.add_argument("--from", dest="from_", help="the merge log's From (default: the spec, the report's From: line)")
    p.add_argument("--no-roadmap", action="store_true", help="ship though the batch's ROADMAP row is not marked done")
    p.add_argument("--dry-run", action="store_true", help="print the steps, change nothing")
    a = ap.parse_args(argv)
    config = load(a.config)
    sha = git("rev-parse", f"{a.sha}^{{commit}}")
    if a.cmd == "ship":
        line = ship(sha, a, config)
        print(printable(line))
        return 0 if " OK " in f"{line} " else 1
    if a.cmd == "status":
        path = out_dir(config) / f"{sha[:8]}.json"
        if not path.exists():
            print(printable(f"GATE {sha[:8]} NONE: no run yet ({path})\n{gate_view(config)}"))
            return 1
        print(printable(show(json.loads(path.read_text(encoding="utf-8")), quiet=False) + "\n" + gate_view(config)))
        return 0
    if a.cmd == "wait":
        line, code = wait(out_dir(config), sha, a.only)
        print(printable(line))
        return code
    if a.no_remote:
        config = {**config, "no_remote": True}
    picked = [p["name"] for p in config["parts"]] if a.all else a.parts
    if a.stack is not None and a.stack < 1:
        raise SystemExit("--stack: 1 or more")
    plan = build_plan(config, sha, a.base or config["base"] or default_base(), picked, getattr(a, "only", None), a.stack)
    if a.all:  # every part: tools/work/merge_gate.py counts it beside auto
        plan["mode"] = "all"
    if a.cmd == "plan":
        print(json.dumps(plan, indent=1) if a.json else printable(describe(plan)))
        return 0
    refuse, said_lines = PRECHECK(config, sha, a.base or config["base"], plan["mode"] == "only")
    if said_lines:
        print(printable(said_lines))
    if refuse:
        return EXIT_PRECHECK
    logs, name = logs_of(config, plan), branch()
    if not take(logs, f"sha {sha}\n" + (f"branch {name}\n" if name else "")):  # a second run would wipe the live one's
        print(printable(refused(logs, sha)))                                       # logs and its mark
        return EXIT_LIVE
    try:
        result = do_run(config, plan, a.keep, a.queue, name)
    except Held as e:
        print(printable(f"GATE {sha[:8]} HELD - {e}; nothing ran"))
        return EXIT_HELD
    except Stopped as e:  # in the gate line, before any part
        print(printable(f"GATE {sha[:8]} STOPPED - {e}; nothing ran"))
        return EXIT_HELD
    print(printable(show(result, quiet=plan["mode"] == "only")))
    return exit_of(result)


if __name__ == "__main__":
    sys.exit(main())
