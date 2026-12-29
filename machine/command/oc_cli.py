"""The `opencode` a tool runs, against the server of the session it runs in. A machine measured with a stale major line
first on PATH (a V1 package shadowing a newer link) while the server ran V2: the tools' `opencode session export`,
`session list`, `run` and `api` calls hit the same session database through another version. `which()` is the one way
the tools find `opencode`: on a major-line mismatch it stops with every `opencode` on PATH, instead of running it.

The server: the nearest ancestor process whose program is named `opencode*` (not `opencode-pty`, which hosts a
session's shell). None (a tool run outside a session, a scheduled job) or an unreadable version: nothing to compare,
so nothing refused. tools/work/machine_check.py prints `lines()`; scripts/tests/test_opencode_min.py holds every
kit script that runs `opencode` to `which()`, and the pacer's copy (beside pacer.py, which runs outside any
project) equal to this file.
"""
import functools
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
from urllib.parse import urlsplit

NAMES = ("opencode", "opencode.cmd", "opencode.exe", "opencode.bat") if os.name == "nt" else ("opencode",)
NOT_SERVER = ("opencode-pty",)  # a session's shell host: the server is above it
SERVER_ENV = "OC_CLI_SERVER"  # names the server instead ("" for none): a test with its own `opencode` on PATH
VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")
TIMEOUT = 30  # seconds for a `--version` or the process list
FIX = ("ask the owner, then put the server's version first on PATH (a small wrapper that execs the server's binary), or remove the other"
       " install")


def on_path(path=None) -> list[str]:
    """Every `opencode` on PATH, in its order: the first one is what a tool runs."""
    out = []
    for d in (os.environ.get("PATH", "") if path is None else path).split(os.pathsep):
        for name in NAMES:
            p = os.path.join(d, name)
            if d and p not in out and os.path.isfile(p) and os.access(p, os.X_OK):
                out.append(p)
    return out


@functools.lru_cache(maxsize=None)
def version(exe) -> str | None:
    """`exe --version`'s first three numbers (`v2.4.5`: 2.4.5), None when it fails or prints none."""
    try:
        done = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    found = VERSION.search(done.stdout) if done.returncode == 0 else None
    return found.group(0) if found else None


def proc_table() -> dict:
    """Linux: /proc, whose `exe` link is the program's path (its `ps` gives a short name)."""
    out = {}
    for d in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{d}/stat", encoding="utf-8", errors="replace") as f:
                parent = int(f.read().rsplit(")", 1)[1].split()[1])  # after `(comm)`, which may hold spaces
            out[int(d)] = (parent, os.readlink(f"/proc/{d}/exe"))
        except (OSError, ValueError, IndexError):  # gone, or another user's
            continue
    return out


def processes() -> dict:
    """{pid: (parent pid, program path)} of this machine's processes; {} where they cannot be read."""
    if os.path.isfile("/proc/self/stat"):
        return proc_table()
    if os.name == "nt":
        cmd = ["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | ForEach-Object "
               "{ \"$($_.ProcessId)`t$($_.ParentProcessId)`t$($_.ExecutablePath)\" }"]
    else:
        cmd = ["ps", "-A", "-o", "pid=,ppid=,comm="]  # macOS: `comm` is the program's path
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=TIMEOUT).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    rows = [l.strip().split("\t" if os.name == "nt" else None, 2) for l in out.splitlines()]
    return {int(r[0]): (int(r[1]), r[2].strip()) for r in rows if len(r) == 3 and r[0].isdigit() and r[1].isdigit()}


def server(table=None, pid=None) -> str | None:
    """The program of the nearest ancestor of `pid` (this process) named `opencode*` and not NOT_SERVER, or None;
    SERVER_ENV's program when it is set."""
    if table is None and SERVER_ENV in os.environ:
        return os.environ[SERVER_ENV] or None
    table = processes() if table is None else table
    cur, seen = os.getpid() if pid is None else pid, set()
    while cur in table and cur not in seen:
        seen.add(cur)
        cur = table[cur][0]
        prog = table.get(cur, (0, ""))[1]
        name = re.split(r"[\\/]", prog)[-1].lower()
        if name.startswith("opencode") and not name.startswith(NOT_SERVER):
            return prog
    return None


def mismatch(exe, srv=None) -> str | None:
    """The line that stops a tool: `exe` and the server differ in their major line. None when they match or either
    version is unknown."""
    srv = server() if srv is None else srv
    mine, theirs = version(exe) if exe else None, version(srv) if srv else None
    if not (mine and theirs) or mine.split(".")[0] == theirs.split(".")[0]:
        return None
    return (f"opencode on PATH is {mine} ({exe}) but this session's server is {theirs} ({srv}): another major line"
            f" reads the same session database. Every opencode on PATH: {', '.join(on_path()) or exe}. Fix: {FIX}")


def which() -> str | None:
    """The `opencode` a tool runs (PATH's; Windows: its `.cmd`, which a list without a shell misses), None when PATH
    has none; exits 2 with mismatch()'s line instead of returning one of another major line than the server."""
    found = shutil.which("opencode")
    line = mismatch(found) if found else None
    if line:
        raise SystemExit(f"refused: {line}")
    return found


def opencode() -> str | None:
    """`which()`, but on Windows the binary behind npm's `.cmd` shim, so a JSON body passed as an argument keeps its
    quotes; None when PATH has none."""
    exe = which()  # refused when of another major line than the server
    if exe and exe.lower().endswith(".cmd"):
        real = pathlib.Path(exe).parent / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
        exe = str(real) if real.is_file() else exe
    return exe


def api(exe, table=None) -> tuple[list[str], dict | None]:
    """How a tool starts `opencode api`: its first words and its environment (None: this one's). Without an address it
    ENDS a server that gives no answer three times in 2 s each, with every session there, and starts another. So one
    whose process lives is named by its address, and a slow one is only a call that failed. None lives: as before, it
    starts one. The password goes by the environment, and only to an address of this machine."""
    plain, state = ([exe, "api"], None), os.environ.get("XDG_STATE_HOME") or ""
    if table is None and os.environ.get(SERVER_ENV) == "":
        return plain
    home = pathlib.Path(state) if os.path.isabs(state) else pathlib.Path.home() / ".local/state"
    try:
        there = json.loads((home / "opencode/service.json").read_text(encoding="utf-8"))
        pid, at, word = int(there["pid"]), urlsplit(there["url"]), str(there.get("password") or "")
        host, port = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(at.hostname, at.hostname) or "?", int(at.port)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):  # no background server was started here
        return plain
    table = processes() if table is None else table
    if not table:
        raise SystemExit("refused: the processes of this machine cannot be read now, and `opencode api` ends a server"
                         " that is slow: try again")
    if not re.split(r"[\\/]", table.get(pid, (0, ""))[1])[-1].lower().startswith("opencode"):  # the file outlived it
        return plain
    try:
        with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET) as s:
            s.bind((host, 0))
    except OSError:
        raise SystemExit(f"refused: OpenCode's service.json names an address of another machine ({host})") from None
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
    url = f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}"
    return [exe, "api", "--server", url], {**env, "OPENCODE_PASSWORD": word}


def lines() -> list[str]:
    """machine_check.py's report: the PATH `opencode` and the server, with every `opencode` on PATH."""
    found, srv = shutil.which("opencode"), server()
    every = ", ".join(on_path()) or "none"
    if not found:
        return ["WARN machine: opencode: none on PATH: the tools that export, list or run sessions stop"]
    mine = version(found) or "unreadable"
    if not srv:
        return [f"machine: opencode on PATH {mine} ({found}); no OpenCode server above this process to compare (run"
                f" it in a session); on PATH: {every}"]
    theirs = version(srv) or "unreadable"
    line = f"opencode on PATH {mine} ({found}), this session's server {theirs} ({srv}); on PATH: {every}"
    if mine == theirs:
        return [f"machine: {line}"]
    if "unreadable" in (mine, theirs):  # which() lets it run: it fails open
        return [f"WARN machine: {line}: a version is unreadable, so nothing is compared (`--version` printed none)"]
    return [f"WARN machine: {line}: " + ("another major line: the tools refuse to run it; " if mismatch(found, srv)
                                          else "another version; ") + f"fix: {FIX}"]
