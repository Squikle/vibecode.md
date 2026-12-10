"""The heartbeat's `waiting:` line (`coord-beat.py` imports it and stays under its 400 lines): each part of a running
gate whose last word in its run's `gate.log` is a `waiting for` line (`tools/ci/lock.py`), unless the gate is gone.
The standard library only."""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import os
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python -I` leaves it off
from beat_lines import ago  # noqa: E402

WAIT_MIN = 240  # a gate waits at most `wait_minutes` (180) per part: an older gate.log is no live wait
SAID = re.compile(r"([\w.-]+): waiting for (.+)")


def gone(run: Path) -> bool:
    """A run whose gate died: its `gate.pid` names a process that is gone, or one started after the file was written
    (the pid reused). A killed gate leaves its `waiting for` lines; they are no waits. No `gate.pid`: not known gone."""
    try:
        f = run / "gate.pid"
        pid, written = re.search(r"^pid (\d+)$", f.read_text(encoding="utf-8"), re.M), f.stat().st_mtime
    except OSError:
        return False
    if not pid:
        return False
    pid = int(pid[1])
    if os.name != "nt":
        try:
            os.kill(pid, 0)  # signal 0: a check, not a signal (on Windows it would end the process)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False
        return False
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() != 5  # access denied: it is there
    code, times = ctypes.c_ulong(), [wintypes.FILETIME() for _ in range(4)]
    try:
        k32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
        timed = k32.GetProcessTimes(ctypes.c_void_p(handle), *(ctypes.byref(t) for t in times))
    finally:
        k32.CloseHandle(ctypes.c_void_p(handle))
    born = ((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime) / 1e7 - 11644473600 if timed else None
    return code.value != 259 or (born is not None and born > written + 2)  # 259: STILL_ACTIVE; 2 s: the clocks' grain


def waits(ci: Path, now_ms: float) -> list[tuple[str, str, str, float]]:
    """(run, part, what, when said) for each part of a running gate whose last word is a `waiting for` line in its
    `gate.log`: no `$ <part>` (its command started) since, no verdict written since, the log under WAIT_MIN old. Only
    the gate's own log counts: a run on another machine, or a hand run, is no local waiter."""
    rows = []
    for d in sorted(ci.iterdir()) if ci.is_dir() else []:
        log = d / "gate.log"
        if not (d.is_dir() and re.fullmatch(r"[0-9a-f]{8}(\.only)?", d.name) and log.is_file()):
            continue
        t, verdict = log.stat().st_mtime, ci / f"{d.name}.json"
        if now_ms / 1000 - t > WAIT_MIN * 60 or (verdict.is_file() and verdict.stat().st_mtime >= t) or gone(d):
            continue
        said: dict[str, str] = {}
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            if m := SAID.fullmatch(line.strip()):
                said[m[1]] = re.sub(r" since \S+", "", m[2])
            elif line.startswith("$ "):
                said.pop(line[2:].strip(), None)
        rows += [(d.name, k, v, t) for k, v in said.items()]
    return rows


def waiting(ci: Path, now_ms: float) -> list[str]:
    """`waiting:` each waiting part (`waits`) with how long ago it said so; or `waiting: none`."""
    rows = [f"{run} {part}: {what} ({ago(t * 1000, now_ms)})" for run, part, what, t in waits(ci, now_ms)]
    return ["waiting: " + (" | ".join(rows) if rows else "none")]
