"""The gate's shared ground (`gate.py`): its constants and config, `run` and `git`, the changed files, a
pid's liveness (`runs`, `live`: the slots', `gate.pid`'s and `vault_now.py`'s one rule), a part's command
line and environment, the listed reds. Imports no other gate file."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import ctypes
import fnmatch
import hashlib
import json
import os
import platform
import re
import signal
import subprocess
import time
from pathlib import Path

from lock import since

HERE = Path(__file__).resolve().parent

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


GIT_S = 10 * 60  # a `git()` call's bound: plain git has none (a test's local `git clone` hung 28 min, 2026-12-18)


def git(*args, cwd=None, timeout=None) -> str:
    """`git <args>`' stdout, stripped; a failure, or no end in `timeout` s (default `GIT_S`), raises SystemExit."""
    done = run(["git", *args], cwd=cwd, timeout=timeout or GIT_S)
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


def caller(repo: Path | None = None) -> Path:
    """The worktree the current folder is in when it is one of `repo`'s (default: the tree gate.py runs from), else
    `repo`: main's `gate.py run` from a lane's folder takes the lane's `HEAD`, never another repository's."""
    repo = repo or HERE.parents[1]

    def common(where) -> str:
        return os.path.normcase(str(Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=where))
                                    .resolve()))
    try:
        top = Path(git("rev-parse", "--show-toplevel", cwd=Path.cwd()))
        return top if common(top) == common(repo) else repo
    except (SystemExit, OSError):
        return repo


def main_tree() -> Path:
    """The main checkout: the folder that holds the shared `.git` (its `.work/` holds results, logs and locks)."""
    return git_dir().parent


def git_dir() -> Path:
    """The repository's git folder, one for all worktrees. Asked at the checkout's top: in a folder below, files that came
    with a pull (`HEAD`, `objects/`, `refs/`) may look to git like a repository of their own."""
    return Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=HERE.parents[1]))


THIS_COMPUTERS = ("hosts", "remote", "lts")  # to which other computers the code goes: no file of the project says it
IDENT, LINE_END = re.compile(rb"\$Id: [^$\n]*\$"), re.compile(rb"\r?\n")


def machine_file() -> Path:
    """This machine's own settings: `.git/vibecode/machine.json`, where no pull, merge or checkout writes; without it
    `.work/ci/machine.json`, refused when it came with the project's files. That look asks git's history (about 1 s in a large
    repository), so the text it let pass is remembered beside `own`, where no pull writes: the same text says the same."""
    own, old = git_dir() / "vibecode" / "machine.json", main_tree() / ".work" / "ci" / "machine.json"
    local = own if own.exists() else old
    if local == own or not old.exists():
        return local
    looked, text = own.with_name("looked"), hashlib.sha256(old.read_bytes()).hexdigest()
    if looked.exists() and looked.read_text(encoding="utf-8") == text:
        return local
    if how := came(old):
        raise SystemExit(f"gate: {old} came with the project's files ({how}), so it is not used: it would say to which computer "
                         f"your code goes; fix: read it, write what is yours into {own}, and delete it")
    try:
        looked.parent.mkdir(exist_ok=True)
        looked.write_text(text, encoding="utf-8")
    except OSError:  # it is asked again the next time
        pass
    return local


def came(path: Path) -> str:
    """How git knows `.work/ci/machine.json`, "" when it does not: it is in the index; its content is an object of git's, as
    that of each file a checkout wrote is, one of a merge that broke off too; or a commit had its path, or a link or a
    repository where its folder belongs. What git cannot say: a commit fetched without a branch, thrown away since."""
    top, names = main_tree(), {".work/ci/machine.json", ".work/ci", ".work"}
    here = lambda out: any(p.casefold() in names for p in paths(out))
    if here(git("ls-files", "-z", "--", ":(top,icase).work", cwd=top)):
        return "git tracks it"
    data = path.read_bytes()
    forms = {f for d in (data, IDENT.sub(b"$Id$", data))  # the ways a checkout changes a text
             for f in (d, LINE_END.sub(b"\n", d), LINE_END.sub(b"\r\n", d))}
    ids = {h(b"blob %d\0" % len(f) + f).hexdigest() for f in forms for h in (hashlib.sha1, hashlib.sha256)}
    ids.add(git("hash-object", "--", str(path), cwd=top))  # by the filters that `.gitattributes` names
    asked = subprocess.run(["git", "cat-file", "--batch-check"], cwd=top, input="\n".join(ids) + "\n", text=True,
                           capture_output=True, creationflags=NO_WINDOW)
    if asked.returncode or " blob " in asked.stdout:
        return "git holds its content"
    fetched = run(["git", "rev-parse", "--verify", "--quiet", "FETCH_HEAD"], cwd=top).stdout.split()
    if here(git("log", "--all", "--reflog", *fetched, "--full-history", "-m", "--format=", "--name-only", "-z", "--",
                ":(top,icase).work", cwd=top)):
        return "a commit has it"
    return ""


def load(path: str | None) -> dict:
    """`tools/ci/ci.json` with this machine's own file (`machine_file`, or `--config`) merged over it."""
    config = {**DEFAULTS, **json.loads((HERE / "ci.json").read_text(encoding="utf-8"))}
    if named := [k for k in THIS_COMPUTERS if config.get(k)]:
        raise SystemExit(f"gate: {' and '.join(f'`{k}`' for k in named)} in tools/ci/ci.json came with the project's files, and to "
                         "which computer the code goes is this machine's to say; fix: move it to .git/vibecode/machine.json "
                         "in the main checkout")
    local = Path(path) if path else machine_file()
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


def paths(out: str) -> list[str]:
    """The paths of a git listing printed with `-z` (`diff --name-only -z`, `ls-tree -z`): one per NUL, as written.
    `.split()` cut a path with a space into words, and without `-z` git quotes a non-ASCII path
    (`"docs/a \\342\\200\\224 b.md"`), so the gate never saw either."""
    return [p for p in out.split("\0") if p]


def changed_files(sha: str, since: str, cwd=None) -> list[str]:
    return paths(git("diff", "--name-only", "-z", since, sha, cwd=cwd))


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
    """`(args, shell, cwd)` of a part's command: here, in the compose service (`docker`), or over ssh (a `host`,
    `hosts.py`; the old `remote`)."""
    if part.get("docker"):
        d = config.get("docker") or {}
        compose = str(tree / d.get("compose", "docker-compose.ci.yml"))
        # TMPDIR: temp files in the container's own /tmp, never on the bind mount or a host path passed through (the
        # source project: a fixture test took 117-186 s with TMPDIR elsewhere, 2 s with /tmp).
        return (["docker", "compose", "-f", compose, "run", "--rm", "-T", "-v", f"{tree}:/src", "-w", "/src",
                 "-e", "TMPDIR=/tmp", d.get("service", "ci"), "sh", "-c", cmd], False, str(tree))
    if part.get("host"):
        try:
            import hosts  # noqa: PLC0415 - it imports this module
        except ImportError:  # no ci-farm pack: gate.py's plan refused the part first
            raise SystemExit(f"part {part['name']}: a host's part needs the ci-farm pack (tools/ci/hosts.py)") from None
        return hosts.remote_cmd(hosts.named(config, part["host"]), config["_sha"], part, cmd), False, str(tree)
    if part.get("remote"):
        r = config["remote"]
        repo, src = r.get("repo", "."), f".work/ci/src/{config['_sha'][:8]}"
        script = (f"cd {repo} && git worktree add -q --detach {src} {config['_sha']} && cd {src} && {{ {cmd}; }}; rc=$?; "
                  f"cd {repo} && git worktree remove --force {src}; git branch -q -D ci/{config['_sha'][:8]}; exit $rc")
        return (["ssh", *SSH_OPTS, r["ssh"], script], False, str(tree))
    return (cmd, True, str(tree))


def tail(path: Path, n: int) -> str:
    try:
        lines = [l for l in path.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    except OSError:
        return ""
    return " | ".join(lines[-n:])[:200]


def listed(item: dict, part: dict, known: list[dict]) -> dict | None:
    for e in known:
        if e.get("part") not in (None, "any", part["name"], part.get("of")):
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
