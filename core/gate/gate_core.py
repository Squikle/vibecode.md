"""The gate's shared ground (`gate.py`): its constants and config, `run` and `git`, the changed files, a
pid's liveness (`runs`, `live`: the slots' and `gate.pid`'s one rule), a part's command
line and environment, the listed reds. Imports no other gate file."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import ctypes
import fnmatch
import json
import os
import platform
import re
import subprocess
import threading
import time
from pathlib import Path

from lock import END_AT, PID, alive, hold_text, since, started, time_up, too_long

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent))  # last: under this name a file of the gate wins over the kit's
import common as kit  # noqa: E402
from common import _kill_tree as kill_tree, write  # noqa: E402, F401 - `write`: a result file, whole or not at all

WINDOWS = os.name == "nt"
NO_WINDOW = 0x08000000 if WINDOWS else 0
POLL_S = 0.5  # Windows wakes no wait for a command on Ctrl+C: `run` looks up this often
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

class Command(subprocess.Popen):
    """Python 3.10 on Windows: after Ctrl+C it waits for the time left, which may be just under 0, and Windows takes
    that as endless."""
    def _wait(self, timeout):
        return super()._wait(None if timeout is None else max(0, timeout))


def run(args, cwd=None, env=None, timeout=None, log=None, shell=False, stdin=None, errors=None) -> subprocess.CompletedProcess:
    """A command; its output captured (or written to `log`, its errors with it or to `errors`). On timeout, Ctrl+C or any
    other end of the wait the whole process tree is killed. Without a `timeout` it has `GIT_S`, and past that raises SystemExit: most callers read a
    failure as "no", and no answer is not that. A gate whose time is up (`END_AT`) ends it by `Stopped`, but not a git
    command: those are short, and its clearing up needs them."""
    if ENDED and threading.current_thread() is not threading.main_thread():
        raise KeyboardInterrupt  # a line of parts beside the one that was stopped starts nothing more
    out, p, git = open(log, "wb") if log else subprocess.PIPE, None, isinstance(args, (list, tuple)) and args[0] == "git"
    err = open(errors, "wb") if errors else subprocess.STDOUT if log else subprocess.PIPE
    end = time.monotonic() + (GIT_S if timeout is None else timeout)
    try:
        p = Command(args, cwd=cwd, env=env, shell=shell, stdin=stdin, stdout=out,
                    stderr=err, creationflags=NO_WINDOW,
                    start_new_session=not WINDOWS)
        LIVE.add(p)
        while True:
            try:
                so, se = p.communicate(timeout=max(0, min(POLL_S, end - time.monotonic())))
                break
            except subprocess.TimeoutExpired:
                over = time_up() and not git
                if time.monotonic() < end and not over:
                    continue
            kill_tree(p)
            try:  # closes the dead tree's pipes; a grandchild still holding them is waited for DRAIN_S at most
                p.communicate(timeout=DRAIN_S)
            except (subprocess.TimeoutExpired, OSError, ValueError):
                pass
            if over:
                raise too_long()
            if timeout is None:
                raise SystemExit(f"{args if isinstance(args, str) else ' '.join(map(str, args))}: no end in {GIT_S / 60:g} min")
            return subprocess.CompletedProcess(args, -9, "", "timed out")
        if not WINDOWS and not git and in_group(p.pid):
            LEFT.append(p.pid)
        dec = lambda b: b.decode("utf-8", "replace") if isinstance(b, bytes) else (b or "")
        return subprocess.CompletedProcess(args, p.returncode, dec(so), dec(se))
    finally:
        LIVE.discard(p)
        if p and p.returncode is None:
            kill_tree(p)
        if log:
            out.close()
        if errors:
            err.close()


LIVE, ENDED = set(), []  # the commands `run` waits for, in every thread; whether the gate was stopped


def end_started() -> None:
    """The gate is stopped (Ctrl+C): the commands of its other lines are ended too, and those lines start no more."""
    ENDED.append(True)
    for p in list(LIVE):
        kill_tree(p)


LEFT = []  # macOS, Linux: the process groups of ended commands in which something still ran


def in_group(group: int, signal: int = 0) -> bool:
    """Whether the process group has a process this gate may end; with `signal` 9 they are ended."""
    try:
        os.killpg(group, signal)
        return True
    except OSError:
        return False


def end_left() -> None:
    """What ended commands left running is ended at the gate's end, not before: a part may use a server that `setup`
    started. On Windows `gate_end.tie` does it. A process with the group's number is another's: the command that had it
    has ended, and the system gives a number again only once its group is empty."""
    while LEFT:
        if not alive(group := LEFT.pop()):
            in_group(group, 9)


GIT_S = 10 * 60  # the bound of `git()` and of a `run` that names none: plain git has none (a test's local `git clone` hung 28 min, 2026-12-18)


def git(*args, cwd=None, timeout=None) -> str:
    """`git <args>`' stdout, stripped; a failure, or no end in `timeout` s (default `GIT_S`), raises SystemExit."""
    done = run(["git", *args], cwd=cwd, timeout=timeout or GIT_S)
    if done.returncode != 0:
        raise SystemExit(f"git {' '.join(args)}: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


TRUNKS = ("main", "master")


def trunk(cwd) -> str:
    """The branch that merges land on and `ship` publishes: `main`, or `master` where there is that one and no `main`.
    Wherever a text here says `main`, it means this branch."""
    have = run(["git", "for-each-ref", "--format=%(refname)"], cwd=cwd).stdout.split()
    return next((b for at in ("refs/heads/", "refs/remotes/origin/") for b in TRUNKS if at + b in have), "main")


def checkout() -> Path:
    """The top of the project, or of the hidden folder for a job on vibecode (`--of`); for a kit that lies in neither the worktree
    this code lies in. git is asked there. In a folder below, files that came with a pull (`HEAD`, `objects/`, `refs/`) may look to
    git like a repository of their own."""
    return next((p for p in (kit.HOME and kit.place(kit.OF) or HERE, *HERE.parents) if (p / ".git").exists()), HERE)


def default_base(cwd=None) -> str:
    """What a diff is measured from when neither `--base` nor ci.json's `base` says: the local `main`, which merges
    land on and which may be pushed late (a lane's diff from `origin/main` would hold the merged, unpushed batches);
    `origin/main` only where the repository has no `main`. Where `origin/main` holds commits `main` lacks, the diff
    from `main` only grows: a plan is never too small."""
    name = trunk(cwd or checkout())
    ok = run(["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{name}"], cwd=cwd or checkout()).returncode == 0
    return name if ok else f"origin/{name}"


def caller(repo: Path | None = None) -> Path:
    """The worktree the current folder is in when it is one of `repo`'s (default: the tree kit gate runs from), else
    `repo`: main's `kit gate run` from a lane's folder takes the lane's `HEAD`, never another repository's."""
    repo = repo or checkout()

    def common(where) -> str:
        return os.path.normcase(str(Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=where))
                                    .resolve()))
    try:
        top = Path(git("rev-parse", "--show-toplevel", cwd=Path.cwd()))
        return top if common(top) == common(repo) else repo
    except (SystemExit, OSError):
        return repo


def stand() -> None:
    """git is asked in the current folder: a chat and the tick stand in the hidden one, whose commits are not the project's."""
    if kit.HOME:
        try:
            here = kit.main_tree(os.getcwd())
        except kit.Refused:
            here = None
        if here != kit.main_tree(main := main_tree()):
            os.chdir(main)


def git_dir() -> Path:
    """The repository's own git folder, one for all its worktrees."""
    return Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=checkout()))


def main_tree() -> Path:
    """The main checkout: the folder that holds the shared `.git`."""
    return git_dir().parent


def main_checkout(cwd) -> Path | None:
    """The worktree with `main` checked out, or None. Not always `main_tree()`: that folder may hold another branch."""
    tree, name = None, trunk(cwd)
    for line in git("worktree", "list", "--porcelain", cwd=cwd).splitlines():
        if line.startswith("worktree "):
            tree = line[9:]
        elif line.strip() == f"branch refs/heads/{name}" and tree:
            return Path(tree)
    return None


def data(name: str) -> str:
    """`found`'s text, "" when there is no such file."""
    return found(name) or ""


def found(name: str) -> str | None:
    """The text of `.kit/<name>` in the hidden folder, else in the main checkout, so no branch judges itself by its own copy; `main`'s committed
    one when no worktree has `main` checked out; None when there is none. A sparse checkout only hides a file: git's
    index has it then, marked `S`."""
    if tree := kit.HOME or main_checkout(checkout()):
        path = tree / ".kit" / name
        if path.exists():
            return path.read_text(encoding="utf-8")
        hidden = git("ls-files", "-t", "--", f".kit/{name}", cwd=tree).startswith("S ")
        return git("show", f":.kit/{name}", cwd=tree) if hidden else None
    shown = run(["git", "show", f"{default_base()}:.kit/{name}"], cwd=checkout())
    return shown.stdout if shown.returncode == 0 else None


def load(path: str | None) -> dict:
    """The main checkout's `.kit/ci.json` with this machine's own file (`PLACE`, or `--config`) merged over it; only that
    one names another machine (`THIS_COMPUTERS`). A new project has none yet, or one that is no object: the batch that adds it brings its own
    (`of_commit`), and a `ship` refuses one that is no object (`_unread`): its deploy is not known. Refused here only
    when `main` has a good one committed."""
    if kit.OF:
        import own  # noqa: PLC0415 - it imports this module
        return {**DEFAULTS, **own.config(), "name": platform.node().split(".")[0].lower() or "this", "main": str(kit.HOME), "home": str(kit.HOME)}
    text, broken = found("ci.json"), {}
    if (own := an_object(text or "")) is None:
        at = kit.HOME or checkout()
        shown = run(["git", "show", f"{default_base(at)}:.kit/ci.json"], cwd=at)
        if an_object(shown.stdout if shown.returncode == 0 else "") is not None:
            print("gate: .kit/ci.json is gone from main's checkout, or no JSON object there, though main has a good one "
                  "committed; fix: whoever changed it corrects it; if it is gone, or nobody wants that change, the owner asks in their own `build` chat: `git stash push -- .kit/ci.json` there (it brings the committed one back and keeps the change in the stash)", file=sys.stderr)
            raise SystemExit(2)
        if text is not None or shown.returncode == 0:
            broken = {"_unread": "main's .kit/ci.json is no JSON object"}
            print(f"gate: {broken['_unread']}: a gate counts it as none, and `ship` refuses until it is corrected", file=sys.stderr)
    if named := [k for k in THIS_COMPUTERS if (own or {}).get(k)]:
        own = {k: v for k, v in own.items() if k not in named}
        print(f"gate: {' and '.join(f'`{k}`' for k in named)} in .kit/ci.json counts for nothing: a pull can bring that file, "
              f"and where the code is sent is this computer's to say; fix: the owner moves it to {PLACE}, if it is theirs", file=sys.stderr)
    if not path and (main_tree() / BEFORE).exists():
        print(f"gate: {BEFORE} is not read: a pull can bring a file to that place; `kit gate take-over` shows it, and its owner "
              f"moves it to {PLACE} with --yes, or deletes it", file=sys.stderr)
    config = {**over({**DEFAULTS, **(own or {})}, machine(path)), **broken}
    config.setdefault("name", platform.node().split(".")[0].lower() or "this")
    config["main"] = str(main_tree())
    config["home"] = str(kit.HOME or config["main"])
    return config


def an_object(text: str) -> dict | None:
    try:
        said = json.loads(text)
    except ValueError:
        return None
    return said if isinstance(said, dict) else None


# This computer's own settings lie in git's own folder: no pull, merge or checkout writes there, also not one that breaks
# off. `BEFORE`: where they lay, which is never read (`gate_place.py` moves it).
PLACE, BEFORE = ".git/vibecode/machine.json", ".work/ci/machine.json"
THIS_COMPUTERS = ("hosts", "remote")  # to which other machines the tree is sent: no file of the project says it


def machine_file() -> Path:
    return (kit.HOME / ".git" if kit.HOME else git_dir()) / "vibecode" / "machine.json"


def machine(path: str | None) -> dict:
    local = Path(path) if path else machine_file()
    return json.loads(local.read_text(encoding="utf-8")) if local.exists() else {}


def over(config: dict, top: dict) -> dict:
    """`top` over `config`, a dict in both merged one level deep."""
    return {**config, **{k: {**config[k], **v} if isinstance(v, dict) and isinstance(config.get(k), dict) else v
                         for k, v in top.items()}}


# What a commit says itself: a batch may move a folder or rename its test command. Every other key is a limit or a
# setting all lanes share, so it stays main's.
COMMITS_OWN = ("parts", "docs_only", "precheck", "precheck_minutes", "setup", "setup_timeout", "stop_reds", "docker")


NO_PARTS = ('it names no test command, so nothing would be tested. The test commands are a setting of vibecode and land before the code: tell the coordinator, '
            'who puts them in with `kit own` (a project that has no tests yet: a check that can fail as `cmd`, a lint for example, and `"no_tests": true` beside it); '
            'the shortest .kit/ci.json: {"parts": [{"name": "tests", "cmd": "<the command that runs the tests>"}]}')


def of_commit(config: dict, sha: str, path: str | None) -> dict:
    """`load(path)`'s config with `COMMITS_OWN` from the sha's own `.kit/ci.json` (a key it lacks: the default), the
    machine's file over both. A commit without the file gets main's, said on stderr. ValueError: it does not parse, or
    has no `parts` list while main names parts; when main names none either, it counts as an empty list (`NO_PARTS`). With a
    hidden folder no commit of the project says anything: a test setting lands there, before the code it tests."""
    if kit.HOME:
        return config
    shown = run(["git", "show", f"{sha}:.kit/ci.json"], cwd=config["main"], timeout=GIT_S)
    if shown.returncode == -9:
        raise SystemExit(f"git show {sha[:8]}:.kit/ci.json: {shown.stderr}")
    if shown.returncode != 0:
        if config.get("parts"):  # else nothing to say it of: `NO_PARTS`
            print(f"gate: {sha[:8]} has no .kit/ci.json: main's is used", file=sys.stderr)
        return config
    own = json.loads(shown.stdout.strip() or "null")
    if not isinstance(own, dict) or not isinstance(own.get("parts"), list):
        if config.get("parts"):
            raise ValueError(f"not an object with a `parts` list: {NO_PARTS}")
        own = {**(own if isinstance(own, dict) else {}), "parts": []}
    kept = {k: v for k, v in config.items() if k not in COMMITS_OWN}
    said = {k: own.get(k, DEFAULTS.get(k)) for k in COMMITS_OWN if k in own or k in DEFAULTS}
    return over({**kept, **said, "mains_docs": config.get("docs_only", DEFAULTS["docs_only"])}, {k: v for k, v in machine(path).items() if k in COMMITS_OWN})


def home(config: dict) -> Path:
    """The folder with `.work/`: results, logs and locks. A log is named from there on."""
    return Path(config.get("home") or config["main"])


def out_dir(config: dict) -> Path:
    return home(config) / ".work" / "ci"


def matches(path: str, globs: list[str]) -> bool:
    """fnmatch on the posix path: `*` crosses folders, so `web/*` is everything under web/."""
    return any(g == "*" or fnmatch.fnmatch(path, g) for g in globs)


def strays(files, config: dict, owned: list[list[str]]) -> list[str]:
    """The `files` that no part answers for: in none of the globs `owned` (a list per part), nor in `docs_only`. A change
    of one may break any part, so a reused part ran on the same ones, and `ship` wants a gate of every part. A document is
    what `main`'s own list calls one too (`mains_docs`): no commit calls its code that, and so needs no test."""
    docs = config.get("docs_only", DEFAULTS["docs_only"]) or []
    mains, known = config.get("mains_docs", docs) or [], [g for globs in owned for g in globs]
    return [f for f in files if not matches(f, known) and not (matches(f, docs) and matches(f, mains))]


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
    """Without renames: a file moved out of a part's folder shows its old path too, which that part must see."""
    return paths(git("diff", "--name-only", "-z", "--no-renames", since, sha, cwd=cwd))


UNTOUCHED = "no file of its paths changed"  # the plan's reason to skip a part; `ship` takes no other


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
GATE_S = SLOT_STALE_S - 30 * 60  # a whole gate ends itself before its own mark and slot read as dead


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


CPU, ALIVE, STARTED = cpu_percent, alive, started  # tests give their own


def runs(text: str, written: float, now: float, alive=None, started=None) -> bool:
    """The one liveness rule for a pid file (a CPU slot, a run's `gate.pid`; `merge_gate.py` reads it too):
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


RUN = re.compile(r"^run (\S+)\s*$", re.M)  # `gate.pid`'s name of its run; the run's result holds the same under `run`


def ended(folder: Path, path: Path) -> bool:
    """Whether the result `path` is the last word on its commit: of the newest run in `folder` (`named`), and no red of
    the commit, an `--only` run's too, came after it began or is still open (`outdone`)."""
    return named(folder, path) and not outdone(path)


def reds(path: Path) -> list[dict]:
    """The reds that the runs of one commit found, in `<sha8>.red` beside the results: a line per part (a split part by
    its own name) with the test files that were red, null for all. A result is written over by the next run; this file
    only grows (`gate_cache.note`). A red is `open` until a line says that it closes its `line`: a later run of the
    commit ran that part, those files in it, and it passed. An `old` one is red at the base too. A line that cannot be
    read is a red of every part."""
    unknown = {"sha": path.name[:8], "part": None, "files": None, "old": False}
    try:
        lines, at = path.read_bytes().decode("utf-8", "replace").split("\n"), path.stat().st_mtime
    except FileNotFoundError:
        return []
    except OSError:
        return [{**unknown, "at": time.time(), "line": None, "open": True}]
    out, closed = [], set()
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            said = json.loads(line)
        except ValueError:
            said = None
        if isinstance(said, dict) and isinstance(said.get("closes"), list):
            closed.update(n for n in said["closes"] if isinstance(n, int))
        else:
            out.append({**unknown, "at": at, **(said if isinstance(said, dict) and "part" in said else {}), "line": i})
    return [{**e, "open": e["line"] not in closed} for e in out]


def opened(config: dict, sha: str) -> list[dict]:
    return [e for e in reds(out_dir(config) / f"{sha[:8]}.red") if e["open"]]


def opened_below(config: dict, sha: str, since: str, cwd=None) -> list[dict]:
    """The open reds of the commits below `sha`, from `since` on: what ships is that range, and `kit merge` makes a new
    commit above a red one. git runs in `cwd`, else in the main checkout."""
    files = {p.stem: p for p in out_dir(config).glob("*.red")}
    if not files or since == EMPTY_TREE:
        return []
    below = git("rev-list", f"{since}..{sha}", cwd=cwd or config["main"]).split()
    return [e for s in below if s != sha and s[:8] in files for e in reds(files[s[:8]]) if e["open"]]


def against(found: list[dict]) -> list[dict]:
    """The open reds that let no gate of their commit count. An old one does: each gate runs its part, so it is in that
    gate's own result, with the base it was judged at."""
    return [e for e in found if e["open"] and not e["old"]]


def outdone(path: Path) -> bool:
    """Whether the passed result `path` is not the commit's last word: a red of the commit is open (`against`), or one,
    an old one too, was found after the result's gate was planned, by the count of the reds it knew (`reds_before`, its own
    old ones in it): a clock may be set back, and the count never stands still, as closed ones count too. False
    for a result that did not pass: it says so itself."""
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # its reader says so
        return False
    if not isinstance(result, dict) or result.get("verdict") not in SHIPPABLE:
        return False
    found = reds(path.with_name(f"{path.name[:8]}.red"))
    return bool(against(found)) or len(found) > result.get("reds_before", 0)


def named(folder: Path, path: Path) -> bool:
    """Whether the result `path` is that of the newest run in `folder`: it names the run that `gate.pid` names. False:
    that run goes on, was killed, or could not write its result, and what `path` says is an older run's. By name, not
    by time: `ship` writes into a result later, and a clock may be set back. A mark without a name: by the times."""
    pid = folder / "gate.pid"
    try:
        done = path.stat().st_mtime
        marked = pid.stat().st_mtime
    except OSError:
        return path.exists()  # no mark: the result is all there is
    name = RUN.search(hold_text(pid))
    try:
        said = json.loads(path.read_text(encoding="utf-8")) if name else {}
    except (OSError, ValueError):  # its reader says so
        return done >= marked
    return isinstance(said, dict) and said.get("run") == name[1] if name else done >= marked


def fill(cmd: str, got: dict) -> str:
    """`{lock}` and `{stack}` in a command: the lock the part holds and its place (from 1) in the part's `lock` list."""
    return cmd.replace("{lock}", got.get("lock", "")).replace("{stack}", str(got.get("stack", "")))


def held_env(got: dict) -> dict | None:
    """The part's environment: `CI_LOCK` and `CI_STACK` (as `fill`), and `CI_LOCK_HELD`, so a `core/gate/lock.py` in its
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
# A push of the one ref it names, whatever git's settings add (`push.followTags`, `push.recurseSubmodules`).
PUSH = ("git", "push", "-q", "--no-follow-tags", "--recurse-submodules=no")
# The ship's git steps that can hang (a push waits on a prompt or the network).
GIT_STEP_S = {"push": 180, "remote-push": 180}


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
        import hosts  # noqa: PLC0415 - it imports this module
        return hosts.remote_cmd(hosts.named(config, part["host"]), config["_sha"], part, cmd), False, str(tree)
    if part.get("remote"):
        r = config["remote"]
        repo, src = r.get("repo", "."), f".work/ci/src/{config['_sha'][:8]}{part.get('run', '')}"
        script = (f"cd {repo} && git worktree add -q --detach {src} {config['_sha']} && cd {src} && {{ {cmd}; }}; rc=$?; "
                  f"cd {repo} && git worktree remove --force {src}; git branch -q -D ci/{config['_sha'][:8]}; exit $rc")
        return (["ssh", *SSH_OPTS, r["ssh"], script], False, str(tree))
    return (cmd, True, str(tree))


def tail(path: Path, n: int) -> str:
    from find.mask import log_end  # noqa: PLC0415 - only after a red
    return " | ".join(log_end(path, n))[:200]


def hide(text: str) -> str:
    """Without what looks like a password or a key, for what goes into a result and from there into a chat. Before it is cut."""
    from find.mask import mask  # noqa: PLC0415
    return mask(text)


def entries(name: str, text: str, kind: str, key: str) -> list[dict]:
    """The entries `kind` of `.kit/<name>`, whose text is `text`, each with its `key`. A mistake in that file is said at once, not
    after every part has run."""
    try:
        out = json.loads(text.strip() or "{}").get(kind, [])
        odd = next((n for n, e in enumerate(out, 1) if not isinstance(e.get(key), str)), None)
    except (ValueError, TypeError, AttributeError) as e:
        raise SystemExit(f"gate: .kit/{name} cannot be read ({e}), and nothing ran; fix: correct it by `kit own`")
    if odd:
        raise SystemExit(f"gate: entry {odd} of `{kind}` in .kit/{name} has no `{key}`, and nothing ran; fix: give it the right one, by `kit own`")
    return out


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
        if item["id"] == (f"{e['test']}::{e['title']}" if e.get("title") else e["test"]):  # the whole id, never a piece
            return e
    return None
