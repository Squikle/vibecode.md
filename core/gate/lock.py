#!/usr/bin/env python3
"""The machine lock: one run at a time of a shared test stack, an e2e or a perf suite (`REFERENCE.md`).

    kit gate lock <name> <who> [--dir <folder>] [--stale-min 50] -- <command...> [--then <command...>]

The lock is the file `.work/<name>.lock` of the main tree, holding `<who> <time>` then `pid <n>`, taken by one atomic
create, the same on every OS; the gate takes it with `Lock`. A hold whose process is gone, or that is older than
`--stale-min` minutes, is left by a dead run and taken over. With `CI_LOCK_HELD` naming the lock (the gate holds it for this run) it neither waits nor frees.
Each command is an argument list, never a shell string. A lone `--then` starts the next one, run only when the one
before exited 0: a failed stack runs no tests. It exits with the code of the command that stopped the chain.
`.work/lock-env.json` (names and values; this machine's, not tracked) joins the commands' environment."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import ctypes
import datetime
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

WINDOWS = os.name == "nt"
WAIT_S = 10  # between two tries at a held lock
TOUCH_S = 60  # how often a held lock's time is renewed: a run longer than the stale age is never taken as dead
STALE_MIN = 50

SAY_LOG: list[Path] = []  # the running gate's `gate.log` (its waits and each command's start)
STOP_AT: list[Path] = []  # the running gate's `stop` file, written by a newer head's gate of its branch (`check_stop`)
END_AT: list[float] = []  # the running gate's end at the latest (epoch seconds, as its mark's age is told: `time_up`)
PID = re.compile(r"^pid (\d+)\s*$", re.M)  # `\s*`: a file read as bytes keeps Windows' `\r`


class Stopped(Exception):
    """A gate a newer head of its branch stopped (gate.py `stop_older`), or that ran as long as a gate may: no part runs
    after it, its verdict moot."""


def time_up() -> bool:
    return any(time.time() >= at for at in END_AT)


def too_long() -> Stopped:
    return Stopped("it ran as long as a gate may (`GATE_S`); see in its log what took the time, and run it again")


def check_stop() -> None:
    """In each of a gate's waits and before each part: `Stopped` once its `stop` file holds `<newer sha8> <branch>`.
    Read, never signalled: a part running then finishes first (a killed client would leave its container running).
    `Stopped` too once its time is up; `gate_core.run` ends a command that runs then."""
    if time_up():
        raise too_long()
    for path in STOP_AT:
        if words := hold_text(path).split():
            newer, name, how = (words + ["?", "?", ""])[:3]  # `how` "moved", `newer` "gone": gate_slots `stop_stale`
            raise Stopped(f"its branch {name} is gone" if newer == "gone" else f"{name} moved to {newer}: gate the "
                          f"new head" if how == "moved" else f"a newer head {newer} of {name} gates now")


def printable(text: str, stream=None) -> str:
    """`text` as the console can print it: a cp1252 console raises on a character it lacks (an arrow, a check mark)
    and the gate died mid-print. What it cannot show is replaced; the files keep the UTF-8."""
    enc = getattr(stream or sys.stdout, "encoding", None) or "utf-8"
    return text.encode(enc, "replace").decode(enc)


def say(text: str, console: bool = True) -> None:
    """A wait, live on the console (stderr: the gate's status line and a quiet run's 15 lines stay on stdout), and a
    line of the running gate's `gate.log`: `<part>: waiting for <what>`, then `$ <part>` once that part starts."""
    if console:
        print(printable(text, sys.stderr), file=sys.stderr, flush=True)
    for log in SAY_LOG:
        try:
            with open(log, "a", encoding="utf-8") as out:
                out.write(text + "\n")
        except OSError:
            pass


def stamp() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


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
    """When process `pid` started (epoch seconds), or None when unknown (no access, gone, no `ps`)."""
    if not WINDOWS:
        now = time.time()  # before `ps`: a slow one makes the process older, never younger than its hold
        try:
            said = subprocess.run(["ps", "-o", "etime=", "-p", str(pid)], capture_output=True, text=True, timeout=10).stdout
            days, _, clock = said.strip().rpartition("-")  # [[days-]hours:]minutes:seconds, in any language and time zone
            hours, minutes, seconds = [0, 0, *map(int, clock.split(":"))][-3:]
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
        return now - ((int(days or 0) * 24 + hours) * 60 + minutes) * 60 - seconds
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


ALIVE, STARTED = alive, started  # tests give their own


def gone(text: str, written: float) -> bool:
    """A hold's text names a process that is not there: it ended, or its number is another's, begun after the hold was
    last `written`. A text without a pid says nothing: False."""
    pid = PID.search(text)
    if not pid:
        return False
    if not ALIVE(int(pid[1])):
        return True
    born = STARTED(int(pid[1]))
    return born is not None and born > written + 2  # 2 s: the clocks' grain


def drop(path: Path, tries: int = 50, pause: float = 0.02) -> bool:
    """A hold's file deleted. A reader with it open can make the delete refused (PermissionError): it is tried again
    for about a second, then left (False); a file whose holder is gone is taken over by its pid or its age."""
    for _ in range(tries):
        try:
            path.unlink(missing_ok=True)
            return True
        except PermissionError:
            time.sleep(pause)
    return False


def hold_text(path: Path) -> str:
    """A lock's or slot's text (`<who> <time>` then `pid <n>`); "" when gone or unreadable."""
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def drop_if(path: Path, seen: str) -> bool:
    """Drops a lock or slot only while it is the hold judged stale (`seen`, its text): renamed away first and read
    there, so a hold another caller took since is never the one dropped; such a hold is put back. Two waiters that
    judged one stale hold: the first drops it and takes the place, the late one leaves the new hold alone."""
    away = path.with_name(f"{path.name}.drop-{os.getpid()}-{threading.get_ident()}")
    try:
        os.rename(path, away)
    except OSError:
        return False
    if hold_text(away) == seen:
        away.unlink(missing_ok=True)
        return True
    try:  # put back, never over a hold taken since (Windows' rename fails onto a file; elsewhere a hard link does)
        if WINDOWS:
            os.rename(away, path)
        else:
            os.link(away, path)
            away.unlink()
    except OSError:
        away.unlink(missing_ok=True)  # a newer hold is in its place already
    return False


def since(text: str) -> str:
    """`<who> since <time>` from a hold's text."""
    who, _, at = (text.splitlines() or [""])[0].strip().partition(" ")
    return f"{who} since {at}" if at else who or "someone"


class Lock:
    """The machine lock (`.work/<name>.lock`, holding `<who> <time>` then `pid <n>`: `kit gate cancel` frees a killed
    gate's by that pid; a gate's parts take it in the gate's own process, threads). `names` are the stacks it may take,
    the first tried first: it holds the first free one, taken by trying (never by looking first). A hold whose process is
    `gone`, or that is older than `lock_minutes`, is stale and taken over (only that very hold: `drop_if`; Windows may
    refuse while a program has the file open: then it is held, and the wait goes on to its limit); its own hold is kept fresh; it frees only
    its own (a timeout too). The wait has its own limit, `wait_minutes` (the gate's WAITED past it)."""

    def __init__(self, config: dict, names: list[str], who: str, tag: str = ""):
        work = Path(config.get("home") or config["main"]) / ".work"
        work.mkdir(parents=True, exist_ok=True)
        self.names = list(names)
        self.paths = [work / f"{n}.lock" for n in self.names]
        self.who, self.stale, self.wait_s = who, config["lock_minutes"] * 60, config["wait_minutes"] * 60
        self.tag, self.name, self.path, self.moved, self.mine = tag, None, None, "", ""
        self.stop, self.toucher = threading.Event(), None

    def try_take(self, path: Path) -> bool:
        while True:
            mine = f"{self.who} {stamp()}\npid {os.getpid()}"
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, mine.encode())
                os.close(fd)
                self.mine = mine
                return True
            except FileExistsError:
                seen = hold_text(path)  # read before its age: a hold taken since is then too young to drop
                try:
                    written = path.stat().st_mtime
                    if (time.time() - written > self.stale or gone(seen, written)) and drop_if(path, seen):
                        continue
                except FileNotFoundError:
                    continue
                return False

    @staticmethod
    def holder(path: Path) -> str:
        """`<who> since <time>`, read from a held lock."""
        return since(hold_text(path))

    def held_by(self) -> str:
        """`e2e or e2e2, held by <who> since <time> and <who> since <time>`."""
        return f"{' or '.join(self.names)}, held by " + " and ".join(self.holder(p) for p in self.paths)

    def take(self, end: float | None = None) -> str | None:
        """None once it holds a lock; past `end` (`wait_minutes` from now: a part's slots share it), the wait's text
        (WAITED). Each new holder is said once, and once a folder lock left by the old shell script beside it."""
        end, seen, first = end or time.monotonic() + self.wait_s, None, ""
        for path in self.paths:
            old = path.with_name(path.name + ".d")
            if old.is_dir():
                say(f"{self.tag}: {old} is a lock of the old format, not honoured: delete it once no run of the older kit is at work (the owner does this)")
        while True:
            for i, path in enumerate(self.paths):
                if self.try_take(path):
                    self.name, self.path = self.names[i], path
                    if i:
                        self.moved = f"{self.names[0]} held by {first}: ran on {self.name}"
                        say(f"{self.tag}: {self.moved}")
                    self.toucher = threading.Thread(target=self.fresh, daemon=True)
                    self.toucher.start()
                    return None
                if i == 0:
                    first = self.holder(path)
            held = self.held_by()
            if held != seen:
                say(f"{self.tag}: waiting for {held}")
                seen = held
            left = end - time.monotonic()
            if left <= 0:
                return f"{self.wait_s / 60:g} min for {held}"
            check_stop()
            time.sleep(min(WAIT_S, left))  # a lock wait inside one foreground call, not a session polling

    def fresh(self) -> None:
        while not self.stop.wait(TOUCH_S):
            try:
                os.utime(self.path)
            except OSError:
                pass

    def release(self) -> None:
        if self.path:
            self.stop.set()
            if self.toucher:
                self.toucher.join()
            if hold_text(self.path) == self.mine:  # only its own hold: one taken over since stays
                drop(self.path)
            self.path = None


# ---------------------------------------------------------------- by hand

def main_tree() -> Path:
    """The main tree (every worktree shares its `.work`): the folder of git's common directory, found from here."""
    out = subprocess.run(["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "--path-format=absolute",
                          "--git-common-dir"], capture_output=True, text=True, encoding="utf-8")
    if out.returncode:
        raise SystemExit(f"lock.py: not in a git checkout ({out.stderr.strip()})")
    return Path(out.stdout.strip()).parent


def chain(argv: list[str]) -> list[list[str]]:
    """The commands after `--`, split at each lone `--then`; an empty one is an error."""
    cmds = [[]]
    for word in argv:
        if word == "--then":
            cmds.append([])
        else:
            cmds[-1].append(word)
    return cmds


def run_chain(cmds: list[list[str]], cwd: str, env: dict) -> int:
    for cmd in cmds:
        exe = shutil.which(cmd[0], path=env.get("PATH"))  # Windows: `npx` is `npx.cmd`
        if not exe:
            print(f"lock.py: {cmd[0]}: not found", file=sys.stderr)
            return 127
        code = subprocess.run([exe, *cmd[1:]], cwd=cwd, env=env).returncode
        if code:
            return code
    return 0


def main(argv: list[str]) -> int:
    head, cmds = (argv[:argv.index("--")], chain(argv[argv.index("--") + 1:])) if "--" in argv else (argv, [[]])
    ap = argparse.ArgumentParser(prog="kit gate lock", description=__doc__.split("\n\n")[0])
    ap.add_argument("name")
    ap.add_argument("who")
    ap.add_argument("--dir", default=os.getcwd(), help="where the commands run (default: here)")
    ap.add_argument("--stale-min", type=float, default=STALE_MIN)
    a = ap.parse_args(head)
    if not all(cmds):
        ap.error("a command after `--`, and one after each `--then`")
    root = main_tree()
    env = dict(os.environ)
    extra = root / ".work" / "lock-env.json"
    if extra.is_file():
        env.update({k: str(v) for k, v in json.loads(extra.read_text(encoding="utf-8")).items()})
    if os.environ.get("CI_LOCK_HELD") == a.name:  # a held lock is its caller's to free
        return run_chain(cmds, a.dir, env)
    held = Lock({"main": str(root), "lock_minutes": a.stale_min, "wait_minutes": float("inf")}, [a.name], a.who, a.name)
    held.take()
    try:
        return run_chain(cmds, a.dir, env)
    finally:
        held.release()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
