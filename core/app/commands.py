"""Commands and processes, for `follow.py`: start one that outlives this program, end one with all that it started."""
import contextlib
import ctypes
import os
import signal
import subprocess
import sys
import time

WIN = sys.platform == "win32"
STEP_S = 30


class Wrong(Exception):
    def __init__(self, why, fix):
        super().__init__(f"gate: {why}; fix: {fix}")
        self.why, self.fix = why, fix


def awake():
    """A call that tells the seconds since now. A jump between two calls is a machine that slept: it counts as no more than STEP_S."""
    last, sum_ = time.monotonic(), 0.0

    def spent():
        nonlocal last, sum_
        now = time.monotonic()
        last, sum_ = now, sum_ + min(now - last, STEP_S)
        return sum_
    return spent


def until(ready, seconds, good=bool):
    spent = awake()
    while not good(got := ready()) and spent() < seconds:
        time.sleep(0.2)
    return got


def env():
    """The caller's, without what a git hook or this kit put there for itself."""
    return {k: v for k, v in os.environ.items() if not k.upper().startswith(("GIT_", "KIT_", "VIBECODE_"))}


def start(command, cwd, log, **more):
    """A command that outlives this program, with no window. A text goes through the system's shell. `log`: a file it adds to. `more`: for its environment."""
    with open(log or os.devnull, "ab") as out:
        for flag in (0x01000000, 0):  # out of the caller's job object, which may end its processes with itself
            with contextlib.suppress(PermissionError):
                return subprocess.Popen(command, shell=isinstance(command, str), cwd=cwd, env={**env(), **more}, stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                                        **({"creationflags": 0x08000200 | flag} if WIN else {"start_new_session": True}))
    raise Wrong(f"cannot start {command}", "see whether this account may start it")


def born(pid):
    """When the process began, so that nobody takes a later one with its number for it. None: it is gone."""
    if not WIN:
        said = subprocess.run(["ps", "-o", "stat=,lstart=", "-p", str(pid)], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"}).stdout.split(None, 1)
        return said[1].strip() if len(said) == 2 and said[0][0] != "Z" else None
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    one = ctypes.c_void_p(kernel.OpenProcess(0x1000, False, int(pid)))
    if not one:
        return None
    code, times = ctypes.c_ulong(), [ctypes.c_ulonglong() for _ in range(4)]
    try:
        kernel.GetExitCodeProcess(one, ctypes.byref(code)), kernel.GetProcessTimes(one, *map(ctypes.byref, times))
        return str(times[0].value) if code.value == 259 else None  # STILL_ACTIVE
    finally:
        kernel.CloseHandle(one)


def stop(pid, when):
    """Ends the process that began at `when`, with all that it started; any other with that number is left alone."""
    if not pid or not when or born(pid) != when:
        return
    if WIN:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, creationflags=0x08000000)
        return
    for sign, seconds in ((signal.SIGTERM, 5), (signal.SIGKILL, 1)):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, sign)
        if until(lambda: _gone(pid), seconds):
            return


def _gone(group):
    with contextlib.suppress(ChildProcessError):
        os.waitpid(group, os.WNOHANG)  # else a child of this program stays in the list
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return True
    except PermissionError:  # macOS says so of a group that only waits to be cleared
        return born(group) is None
    return False


def side(command, cwd, log, seconds):
    """A command that has to end: "" when it went well, else why not."""
    proc = start(command, cwd, log)
    when = born(proc.pid)
    if not until(lambda: proc.poll() is not None, seconds):
        stop(proc.pid, when)
        return f"no end in {seconds / 60:g} min"
    return f"ended with {proc.returncode}" if proc.returncode else ""


def tail(path, lines=12):
    return _mask().log_end(path, lines)


def hide(text):
    """Without what looks like a password or a key: what stands in the state goes into a chat."""
    return _mask().mask(text)


def _mask():
    top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if top not in sys.path:
        sys.path.append(top)  # `follow.py` runs by itself too
    from find import mask
    return mask
