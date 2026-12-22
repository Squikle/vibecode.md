"""What every part shares, and nothing else. The list is fixed; a helper with one user stays in its part."""
import contextlib
import functools
import importlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
WIN = sys.platform == "win32"
# A hidden console of its own, not DETACHED_PROCESS: a `.cmd` started without a console opens a window and hangs.
FLAGS = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
BREAKAWAY = 0x01000000  # out of the coding tool's job object, which may end its processes with itself
RETRY_S = 5  # a reader or a look may hold a file for a moment
DEFAULTS = {"engine": "opencode", "vault": ".work/vault", "builders": 4, "ship": "hand", "links": [], "gate": None,
            "docs": ["docs/", "*.md"], "fixed": [], "models": {}, "roles": {}}


class Refused(Exception):
    """A refusal, one line whatever a program said. `kit.py` prints it and exits with `code`."""

    def __init__(self, why, fix, code=1):
        super().__init__(" ".join(f"gate: {why}; fix: {fix}".split()))
        self.why, self.fix, self.code = why, fix, code


class Held(Refused):
    """Another process holds the lock: not a failure, ask again later (exit 3)."""


class Record(dict):
    """A JSON object from a file. An unknown key is ignored; a missing one read with `[]` names file and key."""

    def __init__(self, path, pairs):
        super().__init__(pairs)
        self.path = path

    def __missing__(self, key):
        raise KeyError(f"{self.path}: no key {key!r}")


def refuse(why, fix, code=1):
    raise Refused(why, fix, code)


def root(at=None):
    """The checkout that holds `at` (default: the current folder)."""
    at = Path(at or os.getcwd()).resolve()
    return next((folder for folder in (at, *at.parents) if (folder / ".git").exists()), None) or refuse(f"{at} is in no git repository", "run it inside the project")


def main_tree(at=None):
    """The first worktree. It holds `.work/`, for every lane."""
    top = root(at)
    if (top / ".git").is_dir():
        return top
    gitdir = top / (top / ".git").read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()
    if not (gitdir / "commondir").is_file():  # a submodule is a repository of its own
        return top
    common = (gitdir / (gitdir / "commondir").read_text(encoding="utf-8").strip()).resolve()
    return common.parent if common.name == ".git" else top


@functools.lru_cache(maxsize=None)
def _on_main(tree):
    said = git("worktree", "list", "--porcelain", cwd=tree)
    if there := [x for x in re.findall(r"^worktree (.+)\n(?:.+\n)*branch refs/heads/main$", said, re.M) if Path(x).is_dir()]:
        return Path(there[0]).resolve()
    have = git("branch", "--format=%(refname:short)", cwd=tree).split()  # the fix is to be pasted as it stands
    act = "switch main" if "main" in have else "branch -m master main" if "master" in have else "switch -c main"
    refuse(f"no worktree of {tree} has main checked out, the branch the kit works on" + act.startswith("branch") * (
        ". The fix renames only the local branch: a server with `master` needs its own rename first"), f'git -C "{tree.as_posix()}" {act}')


def main_checkout(at=None):
    """The worktree with `main` checked out: its kit code and its `.kit/` count."""
    return _on_main(main_tree(at))


def work():
    return main_tree() / ".work"


def _fits(key, value):
    return key != "builders" or type(value) is int and 1 <= value <= 20


def settings():
    """`.kit/kit.json` of the main checkout, over the defaults."""
    top = main_checkout()
    out = {"name": top.name, **DEFAULTS, **(read(top / ".kit" / "kit.json") or {})}
    if not _fits("builders", out["builders"]):
        out["builders"] = DEFAULTS["builders"]
    return out


def owner(key):
    """What holds for `key`: the owner's word in `owner.json`, else the setting, else None."""
    said = ((read(work() / "kit" / "owner.json") or {}).get("set") or {}).get(key)
    return said["value"] if said and _fits(key, said["value"]) else settings().get(key)


def _again(act, path):
    """`act`, tried again while Windows says that another process has the file open."""
    end = time.monotonic() + RETRY_S
    while True:
        try:
            return act()
        except PermissionError as e:
            if time.monotonic() > end:
                refuse(f"{path} cannot be opened: {e.strerror}", "close the program that holds it, or try later", 3)
            time.sleep(0.02)


def read(path):
    """A `.json` file as its object, any other file as text; None when there is none."""
    path = Path(path)
    try:
        text = _again(path.read_bytes, path).decode("utf-8-sig")
    except FileNotFoundError:
        return None
    if path.suffix != ".json":
        return text.replace("\r\n", "\n")
    try:
        return json.loads(text, object_pairs_hook=functools.partial(Record, path))
    except ValueError as e:
        refuse(f"{path} is not valid JSON: {e}", "correct that file")


def write(path, what):
    """A text as it is, anything else as JSON. A reader sees the old file or the new one, never half of one."""
    path = Path(path)
    text = what if isinstance(what, str) else json.dumps(what, ensure_ascii=False, indent=1) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(temp, "wb") as file:
            file.write(text.encode("utf-8"))
            file.flush(), os.fsync(file.fileno())  # else a power cut may leave an empty record, which stops every tick
        _again(lambda: os.replace(temp, path), path)
    finally:
        temp.unlink(missing_ok=True)


def _grab(file, take=True):
    """Takes the lock, or frees it. False: another process holds it."""
    file.seek(0)  # Windows locks from the current position on
    try:
        if WIN:
            import msvcrt
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK if take else msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB if take else fcntl.LOCK_UN)
        return True
    except OSError:
        return False


def _lock_file(name):
    return work() / "kit" / "locks" / f"{name}.lock"


@contextlib.contextmanager
def lock(name, wait=RETRY_S):
    """Held by another after `wait` seconds: `Held`. The system frees it when its holder dies; its file stays."""
    _lock_file(name).parent.mkdir(parents=True, exist_ok=True)
    end = time.monotonic() + max(wait, 0.3)  # else a mere look by `locked` would refuse `wait=0`
    with open(_lock_file(name), "ab") as file:
        while not _grab(file):
            if time.monotonic() >= end:
                raise Held(f"another process holds {name}", "try again later", 3)
            time.sleep(0.01)
        yield
        _grab(file, False)  # after an error the close frees it, on Windows a moment later


def locked(name):
    """Is it held now? A look takes the lock for a moment."""
    try:
        with open(_lock_file(name), "r+b") as file:
            return not (_grab(file) and _grab(file, False))
    except FileNotFoundError:
        return False


def git(*args, cwd=None):
    """What git prints. It fails: a refusal with git's own words. To read an exit code, use `run`."""
    done = run(["git", "-c", "core.quotepath=off", *args], 600, cwd=cwd)
    if done.returncode:
        refuse(f"git {' '.join(map(str, args))}: {(done.stderr or done.stdout).strip()}", "see git's message")
    return done.stdout.rstrip("\n")


def _kill_tree(proc):
    if WIN:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, creationflags=FLAGS)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, 9)
    proc.kill(), proc.wait()


def run(args, timeout, cwd=None, env=None):
    """`returncode`, `stdout`, `stderr` of a command. After `timeout` seconds its whole tree is killed: code 124."""
    args = [str(a) for a in args]
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:  # a pipe would wait for a grandchild too
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=out, stderr=err, cwd=cwd, env=env,
                                **({"creationflags": FLAGS} if WIN else {"start_new_session": True}))
        code, late = 124, f"stopped after {timeout:g} s"
        try:
            with contextlib.suppress(subprocess.TimeoutExpired):
                code, late = proc.wait(timeout), ""
        finally:
            if proc.poll() is None:
                _kill_tree(proc)
        out.seek(0), err.seek(0)
        texts = [f.read().decode("utf-8", "replace").replace("\r\n", "\n") for f in (out, err)]
    return subprocess.CompletedProcess(args, code, texts[0], texts[1] + late)


def detach(args, cwd=None, log=None):
    """Starts a command that outlives its caller, with no window: its pid. `log`: a file its output is added to."""
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in ("KIT_TICK", "VIBECODE_MAIN") and not k.upper().startswith("GIT_")}
    with open(log or os.devnull, "ab") as out:
        for flag in (BREAKAWAY, 0):
            with contextlib.suppress(PermissionError):  # the job forbids the breakaway
                return subprocess.Popen([str(a) for a in args], cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
                    stderr=out, **({"creationflags": FLAGS | flag} if WIN else {"start_new_session": True})).pid
    raise PermissionError(f"cannot start {args[0]}")


def kit_cmd():
    """The start of a `kit` command line. The main checkout's copy when it has one, else this one."""
    kit = HERE / "kit.py"
    with contextlib.suppress(Refused):
        main = main_checkout() / HERE.relative_to(root(HERE)) / "kit.py"
        kit = main if main.is_file() else kit
    return [sys.executable, "-I", "-X", "utf8", str(kit)]


def engine():
    """The coding tool of this project, as a module: `engine/<name>.py`."""
    name = settings()["engine"]
    if not re.fullmatch(r"\w+", str(name)) or not (HERE / "engine" / f"{name}.py").is_file():
        refuse(f"no engine {name!r}", 'set "engine" in .kit/kit.json to a file of engine/', 2)
    return importlib.import_module(f"engine.{name}")
