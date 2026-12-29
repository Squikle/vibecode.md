"""What every part shares, and nothing else. The list is fixed; a helper with one user stays in its part."""
import contextlib
import functools
import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
HIDDEN = ".vibecode"  # the folder in a project that holds all of ours: hidden, and a repository of its own
HOME = HERE.parent.parent if HERE.parent.parent.name == HIDDEN else None  # None: the kit's own source, or a job's copy of it
FOR = None  # in a dry run: the project itself, for which `HOME` is a stand-in in the temp folder
OF = None  # whose job this process works on, as its record says: "vibecode", one on the hidden folder itself; None, the project's
WIN = sys.platform == "win32"


def on_path(look):
    """`shutil.which` for Windows before Python 3.12, which looks into the current folder first and knows no switch against it: a project's own
    `opencode.cmd` would run. It is told to look there last, and what it finds there is none. `bin/start.py` has it too, for `vibecode`."""
    def which(cmd, mode=os.F_OK | os.X_OK, path=None):
        path = os.environ.get("PATH", os.defpath) if path is None else os.fsdecode(path)
        found = look(cmd, mode, os.pathsep.join([*(x for x in path.split(os.pathsep) if x not in ("", os.curdir)), os.curdir]))
        return None if found and not os.path.dirname(cmd) and os.path.dirname(found) == os.curdir else found
    return which


if WIN and sys.version_info < (3, 12):
    shutil.which = on_path(shutil.which)


# A hidden console of its own, not DETACHED_PROCESS: a `.cmd` started without a console opens a window and hangs.
FLAGS = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
BREAKAWAY = 0x01000000  # out of the coding tool's job object, which may end its processes with itself
RETRY_S = 5  # a reader or a look may hold a file for a moment
SHIP = ("hand", "auto", "request")
STATE = ".work/kit"  # what the owner said and what the kit wrote down, on this computer: nothing in it may come with git
CONTEXT = 350_000  # tokens of a role's chat until the owner's `context` is there: there the coding tool shortens a big Claude model too (`roles/models.json`)
SECRETS = "*.env", "*.env.*", ".credentials.json", "auth.json", ".netrc", "_netrc", ".git-credentials"  # names of files that `kit send` does not send; which no agent reads: `roles/login_files.json`
DEFAULTS = {"engine": "opencode", "vault": ".work/vault", "builders": 4, "ship": "hand", "links": [], "gate": None,
            "docs": ["docs/", "*.md"], "docs_folder": "docs/", "fixed": [], "models": {}, "roles": {}, "let_in": [], "keep_out": [],
            "stop_at": 95, "pace": "off", "context": CONTEXT, "warm": "on", "notice": "on", "mails": "any"}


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


def _hidden(at=None):
    """The hidden folder that this kit lies in, else the one that `at` (default: the current folder) lies in or beside. None: there is none."""
    here = Path(at or Path.cwd()).resolve()
    return HOME or next((x if x.name == HIDDEN else x / HIDDEN for x in (here, *here.parents) if x.name == HIDDEN or (x / HIDDEN / ".git").exists()), None)


_started = Path(getattr(sys.modules.get("__main__"), "__file__", None) or HERE).resolve()
if _started.is_relative_to(HERE) and "tests" in _started.relative_to(HERE).parts and not _started.name.startswith("test_") and (_hidden() or _hidden(HERE)):
    # a check that somebody starts by hand, such as `by_hand.py`: it would write its made-up roles over the project's, so it runs in a copy
    sys.exit(subprocess.call([sys.executable, "-I", "-X", "utf8", str(HERE / "selftest.py"), str(_started), *sys.argv[1:]]))
if any(Path(x.__file__).name.startswith("test_") and Path(x.__file__).resolve().is_relative_to(HERE) for x in [*sys.modules.values()] if getattr(x, "__file__", None)) and (_hidden() or _hidden(HERE)):
    # a test started by itself, or by another runner: `selftest.py` loads us before it, and in a project it runs a copy
    sys.exit(f"gate: a test of the kit is not started by itself in a project, for it would write its made-up settings over {_hidden() or _hidden(HERE)}; fix: python3 -I -X utf8 {HERE / 'selftest.py'} <the file> [<test> ...]")


def home():
    """What holds `.kit/`, `.work/`, the docs, the agents, the kit and the jobs."""
    return _hidden() or main_checkout()


def place(of=None):
    """The folder of the repository whose jobs are of `of`. None: no hidden folder, so the one of the current folder."""
    at = _hidden()
    return at and (at if of else at.parent)


def project():
    """The main checkout of the project itself, whosever job this process works on."""
    return main_checkout(place())


def desk(top=None):
    """The checkout whose docs, roles and settings count for `top` (default: the current folder): a job on vibecode has its own,
    any other folder those of the hidden one."""
    at = _hidden()
    if not at:
        return Path(top or root())
    try:
        top = Path(top or root())
        return top if main_tree(top) == at else at
    except Refused:  # it stands in no repository
        return at


def main_tree(at=None):
    """The first worktree, by default of the repository whose job this is."""
    top = root(at or place(OF))
    if (top / ".git").is_dir():
        return top
    gitdir = top / (top / ".git").read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()
    if not (gitdir / "commondir").is_file():  # a submodule is a repository of its own
        return top
    common = (gitdir / (gitdir / "commondir").read_text(encoding="utf-8").strip()).resolve()
    return common.parent if common.name == ".git" else top


@functools.lru_cache(maxsize=None)
def _on_main(tree):
    with contextlib.suppress(OSError):  # the usual case, without a call of git; a bare one, or a `main` that only names another branch, is git's to say
        head, config = ((tree / ".git" / f).read_text(encoding="utf-8", errors="replace") for f in ("HEAD", "config"))
        if head.strip() == "ref: refs/heads/main" and re.findall(r"(?i)\b(?:bare|worktree).*", config) == ["bare = false"] and not (
                (ref := tree / ".git/refs/heads/main").is_file() and ref.read_bytes().startswith(b"ref:")):
            return tree.resolve()
    said = git("worktree", "list", "--porcelain", cwd=tree)
    if there := [x for x in re.findall(r"^worktree (.+)\n(?:.+\n)*branch refs/heads/main$", said, re.M) if Path(x).is_dir()]:
        return Path(there[0]).resolve()
    have = git("branch", "--format=%(refname:short)", cwd=tree).split()  # the fix is to be pasted as it stands
    act = f"switch -c {new}" if "main" in have and (new := unnamed(tree)) else "switch main" if "main" in have else "branch -m master main" if "master" in have else "switch -c main"
    refuse(f"no worktree of {tree} has main checked out, the branch the kit works on" + act.startswith("branch") * (
        ". The fix renames only the local branch: a server with `master` is renamed first, by the owner"), f'git -C "{tree.as_posix()}" {act}')


def unnamed(tree):
    """A free name for a branch at the detached HEAD of `tree`, else None. No branch holds what he commits there, so one is made
    before a switch leaves it."""
    if run(["git", "symbolic-ref", "-q", "HEAD"], 60, cwd=tree).returncode != 1:
        return None
    have = git("branch", "--format=%(refname:short)", cwd=tree).split("\n")
    return next(x for x in ("was-detached", *(f"was-detached-{n}" for n in range(2, len(have) + 3))) if x not in have)


def main_checkout(at=None):
    """The worktree with `main` checked out, by default of the repository whose job this is: the project's code. Not where `.kit/`, `.work/`
    and the docs lie: that is `home()`."""
    return _on_main(main_tree(at))


def work():
    return (_hidden() or main_tree()) / ".work"


def notes():
    """The copy of this project's notes in the owner's home, a bare repository that `kit backup` fills. Two projects of one name have two:
    8 signs of the path stand in it."""
    top = project()
    word = re.sub(r"[^a-z0-9]+", "-", top.name.lower()).strip("-") or "project"
    return Path.home() / ".vibecode-notes" / f"{word}-{hashlib.sha256(os.fsencode(os.path.normcase(top))).hexdigest()[:8]}.git"


SWITCH = ("on", "off")
CHOICES = {"ship": SHIP, "pace": SWITCH, "warm": SWITCH, "notice": SWITCH}  # the words a setting may be
NUMBERS = {"builders": (1, 20), "stop_at": (1, 100), "context": (50_000, 1_000_000)}  # and the whole numbers


def _fits(key, value):
    if key == "links":  # one with a whole path makes no lane, and to look for it may ask another machine
        return isinstance(value, list) and not any(Path(str(x)).anchor for x in value)
    low, high = NUMBERS.get(key, (1, 0))
    return key not in CHOICES and key not in NUMBERS or value in CHOICES.get(key, ()) or type(value) is int and low <= value <= high


def _let_in(said):
    """(names, what is none). They go into patterns: a `*` would open everything. A package counts without its version, as OpenCode compares it."""
    if not isinstance(said, list):
        return [], [said]
    found = [(x, re.fullmatch(r"(@?\w[\w .-]*(?:/\w[\w.-]*)?)(?:@[\w.^~-]+)?", x) if isinstance(x, str) else None) for x in said]
    return [name[1] for _, name in found if name], [x for x, name in found if not name]


def only_his(key, value):
    """What sends something out by itself: a push, and the page with their words in a folder of the network. A pull can bring
    `.kit/kit.json`, so there it counts for nothing; the owner says it (`kit owner set`)."""
    return (key, value) == ("ship", "auto") or key == "vault" and str(value).replace("\\", "/").startswith("//")


def settings():
    """`.kit/kit.json` of `desk()`, over the defaults. `unfit`: what it says that cannot be, or that only the owner may say; the
    default counts."""
    top = desk() if _hidden() else main_checkout()
    out = {"name": (place() or top).name, **DEFAULTS, **(read(top / ".kit" / "kit.json") or {})}
    unfit = {key: out[key] for key in dict.fromkeys((*NUMBERS, *CHOICES, "vault", "links")) if not _fits(key, out[key]) or only_his(key, out[key])}
    if out["docs"] is DEFAULTS["docs"] and (at := _docs_in(out["docs_folder"])):  # what stands there is text
        out["docs"] = [x if x != "docs/" else f"{at}/" for x in out["docs"]]
    names, odd = _let_in(out["let_in"])  # one that is no name takes only itself out
    return {**out, **{key: DEFAULTS[key] for key in unfit}, "let_in": names, "unfit": {**unfit, **({"let_in": odd} if odd else {})}}


def docs(*name, top=None):
    """The path of the project's docs, or of one of them: `docs("specs", "a.md")`. Every part that keeps a backlog, decisions
    or specs asks here: `docs/` may be a website. `top`: the checkout, see `desk`. A folder under `.work/` is that of `home()`,
    for every lane. (`docs` in the settings is a list: what counts as text.)"""
    at = docs_folder()
    tree, edge = (work().parent, work()) if at.startswith(".work/") else [desk(top)] * 2
    if not (tree / at).resolve().is_relative_to(edge.resolve()):  # over a link
        refuse(*_no_docs(at))
    return tree.joinpath(at, *name)


def docs_folder():
    """`docs_folder` of the settings as `a/b`, with no `/` behind it."""
    said = settings()["docs_folder"]
    return _docs_in(said) or refuse(*_no_docs(said))


def _no_docs(said):
    return f"`docs_folder` in .kit/kit.json is {said!r}, no folder inside the project that docs may stand in", \
        'name one, as "docs/"; for docs that git never sees ".work/docs/"'


def _docs_in(said):
    """`a/b`, or None: outside the project, the whole of it, git's folder, or one that holds the kit and its rules: whoever may
    write the docs may write all that is in it. `docsFolder` of `guard/git_guard.mjs` reads it the same way."""
    raw = said.replace("\\", "/").split("/") if isinstance(said, str) else [""]
    parts = [x for x in raw if x not in ("", ".")]
    names = [x.rstrip(". ").lower() for x in parts]  # Windows drops them from a name
    if not raw[0] or not parts or parts[0][0] == "~" or ":" in "".join(parts) or {"", ".git"} & {*names} \
            or names[0] in (".kit", ".opencode") or names[:2] in (["tools"], [".work"], ["tools", "kit"], [".work", "kit"]):
        return None
    return "/".join([".work" if names[0] == ".work" else parts[0], *parts[1:]])


def has_git(at):
    """Has the hidden folder a git yet? No: there is none, or a `git init` was cut off; `kit deploy` ends it. One that git cannot read is refused."""
    if not all((at / ".git" / x).exists() for x in ("HEAD", "objects")):
        return False
    if (done := run(["git", "rev-parse", "--git-dir"], 60, cwd=at)).returncode:
        refuse(f"git cannot read {at / '.git'}: {(done.stderr.strip().splitlines() or ['no reason given'])[0]}",
               "delete nothing, the plans and jobs are in that folder. If its file HEAD is broken, it has to hold this one line: ref: refs/heads/main")
    return True


def _kept():
    """[(where git is asked, folder of the kit's own there)]: the project's git may hold nothing of the hidden folder, and that folder's own nothing of `STATE`."""
    return [(place(), HIDDEN)] * bool(_hidden()) + [(_hidden() or main_tree(), STATE)]


def planted(commit=None):
    """[(mode, folder, name)] of what git holds in the kit's own folder, or in the place of it or of one above: in the main tree, or in
    `commit`. The file system says whether two spellings are one folder: `WORK~1` is `.work` on NTFS, a Kelvin sign a `k` to macOS."""
    return [x for top, state in _kept() for x in _found(top, state, commit)]


def _found(top, state, commit):
    if commit and _hidden() and (state == HIDDEN) == bool(OF):  # it is one of the other repository
        return []
    places, known = state.split("/"), {}

    def ours(at):
        if at not in known:
            place = "/".join(places[:at.count("/") + 1])
            known[at] = unicodedata.normalize("NFKC", at).casefold() == place.casefold() or _one(top / at, top / place)
        return known[at]
    rows = git(*(("ls-tree", "-r", "-z", commit) if commit else ("ls-files", "-s", "-z")), cwd=top).split("\0")
    found = ((x[:6], x.split("\t", 1)[1].split("/")) for x in rows if x)
    return [(mode, at, "/".join(name)) for mode, name in found if ours(name[0]) and ours(at := "/".join(name[:len(places)]))]


def _one(path, other):
    """The same thing on the disk. A link is not what it leads to: one of the project may lead here."""
    try:
        one = os.lstat(path)
        return one.st_ino != 0 and os.path.samestat(one, os.lstat(other))
    except (OSError, ValueError):  # one of them is not there, or no such name can be
        return False


def refuse_planted(commit=None):
    """Before anything in that folder is read, and before a commit that brings something there comes in."""
    try:
        main_tree()
    except Refused:
        return  # outside a project nothing of it is read
    mine = _hidden()
    asked = [(top, state) for top, state in _kept() if top != mine or commit or has_git(mine)]
    top, state, found = next(((top, state, x) for top, state in asked if (x := _found(top, state, commit))), (None, "", []))
    if not found:
        return
    whole = any(mode == "160000" for mode, _, _ in found)  # `git rm` would delete the folder with all that is his in it
    by = run(["git", "log", "-1", "--format=%h", commit or "HEAD", "--", f":(top,literal){found[0][2]}"], 60, cwd=top).stdout.strip()
    aside = STATE if state == STATE else f"{state}/{STATE}"
    away = f"rm {'-rq --cached' if whole else '-rqf'} -- " + " ".join(f'"{x}"' for x in dict.fromkeys(at for _, at, _ in found))
    refuse(f"git holds {ascii(found[0][2])[1:-1][:120]}" + f" and {len(found) - 1} more" * (len(found) > 1) + (f", which commit {by} brought" if by else ", in no commit yet")
           + f": what comes with the project's files into {state} is not the owner's word and not the kit's record",
           f"whoever works on the branch it comes from runs there: git {away}, and commits that" if commit else
           f'look at who brought it, and tell the owner. They ask for it in their own `build` chat, or, where that refuses it, type it in a terminal: git -C "{top.as_posix()}" {away}, commit that (a `git reset` leaves the files, and they would count), '
           + f"rename {aside}, for the forged files are still in it, " * whole + "and say their settings again (kit owner)")


def machines():
    """{name: the owner's yes} of each machine that the coordinator may set up: `kit owner yes live.<name>`, and not taken back."""
    said = (read(work() / "kit" / "owner.json") or {}).get("yes") or {}
    return {} if planted() else {key[5:]: x for key, x in said.items() if key.startswith("live.") and not x.get("off")}


def word(key):
    """The owner's own entry for `key` in `owner.json`, or None."""
    said = ((read(work() / "kit" / "owner.json") or {}).get("set") or {}).get(key)
    return said if said and not planted() else None


def owner(key):
    """What holds for `key`: the owner's word, else the setting, else None."""
    said = word(key)
    return said["value"] if said and _fits(key, said["value"]) else settings().get(key)


def _again(act, path):
    """`act`, tried again while Windows says that another process has the file open."""
    end = time.monotonic() + RETRY_S
    while True:
        try:
            return act()
        except PermissionError as e:
            if time.monotonic() > end:
                refuse(f"{path} cannot be opened: {e.strerror}", "try later; if it stays, end the program that holds it if you started it, else tell the owner", 3)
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


def seen(text):
    """A stranger's text for the terminal: a letter that cannot be seen, or that moves the cursor over other lines, stands as its code."""
    return "".join(x if x.isprintable() else ascii(x)[1:-1] for x in str(text))


def yes(kind, word, now=False):
    """Did this computer say yes to it? `now`: it does. A line of `~/.vibecode-yes`: no project can bring that file along."""
    at, line = Path.home() / ".vibecode-yes", f"{kind} {word}"
    if now:
        with open(at, "a", encoding="utf-8") as file:
            file.write(f"{line}\n")
    return line in (read(at) or "").splitlines()


def event(kind, about, *, time=None, by=None, was=None, to=None, commit=None, why=None, saw=None, unseen=None):
    """One line for the trace, `.work/kit/events.jsonl`: what happened, for a program that shows how it all came about (`view/README.md`
    has the fields). `time`: when it happened, by default now. Gives None, or why it could not be written: that stops nothing."""
    try:
        import socket
        from find.mask import mask
        when = (datetime.fromisoformat(time) if time else datetime.now()).astimezone().isoformat(timespec="seconds")
        line = {"id": "e-" + hashlib.sha256(json.dumps([kind, about[0], to, when]).encode()).hexdigest()[:12], "time": when,  # written twice, it is one
                "device": socket.gethostname(), "project": main_tree(place()).name, "kind": kind, "about": about, "by": by, "from": was, "to": to,
                "commit": commit, "why": why and mask(why), **{k: x and [mask(y) for y in x] for k, x in (("saw", saw), ("unseen", unseen))}}
        with lock("events"), open(work() / "kit" / "events.jsonl", "a+b") as file:
            half = file.seek(0, 2) and file.seek(-1, 2) >= 0 and file.read(1) != b"\n"  # somebody was killed while writing
            file.write(b"\n" * half + json.dumps(line, ensure_ascii=False).encode("utf-8") + b"\n")
            file.flush(), os.fsync(file.fileno())
    except Exception as e:
        return f"the trace misses a line, {kind} of {about[0]}: {e}"


def window():
    """What the owner's window says in `.work/kit/window.json`, which the kit only reads: `picked`, the chats whose model the owner chose
    there, or None when that cannot be read: nobody knows then; `quiet`, until when the window itself tells what waits."""
    try:
        said = read(work() / "kit" / "window.json")
        said = {"form": 1} if said is None else said        # no such file: no window, and nothing was chosen in one
    except (Refused, OSError, ValueError):
        said = None
    said = said if isinstance(said, dict) and said.get("form") == 1 else {"picked": None}
    picked, quiet = said.get("picked", []), said.get("quiet")
    return {"picked": picked if isinstance(picked, list) else None,
            "quiet": quiet / 1000 if isinstance(quiet, (int, float)) and quiet > 1e11 else quiet}      # JavaScript counts in milliseconds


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


def git(*args, cwd=None, permit=False):
    """What git prints. It fails: a refusal with git's own words. To read an exit code, use `run`. `permit`: a commit of the kit's own
    on `main`, which `guard/main_hook.mjs` lets pass."""
    done = run(["git", "-c", "core.quotepath=off", *args], 600, cwd=cwd, env={**os.environ, "VIBECODE_MAIN": "1"} if permit else None)
    if done.returncode:
        refuse(f"git {' '.join(map(str, args))}: {(done.stderr or done.stdout).strip()}", "see git's message")
    return done.stdout.rstrip("\n")


@functools.cache
def one_job():
    """Windows only: from here on this process and all it starts are one job, whose processes the system ends with the job's last handle: with
    this process, also after a kill that lets it run no code. False: Windows gave none."""
    import ctypes

    class Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("times", ctypes.c_int64 * 2), ("flags", ctypes.c_uint32), ("set", ctypes.c_size_t * 2),
                    ("count", ctypes.c_uint32), ("affinity", ctypes.c_size_t), ("classes", ctypes.c_uint32 * 2),
                    ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = k32.GetCurrentProcess.restype = ctypes.c_void_p
    limits, handle = Limits(flags=0x2000), ctypes.c_void_p(k32.CreateJobObjectW(None, None))  # 0x2000: ends with its last handle
    return bool(handle and k32.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits))  # 9: the extended limits
                and k32.AssignProcessToJobObject(handle, ctypes.c_void_p(k32.GetCurrentProcess())))


def _kill_tree(proc):
    if WIN:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, creationflags=FLAGS)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, 9)
    proc.kill(), proc.wait()


def _under(cwd, env):
    """In the hidden folder git looks no higher: where its `.git` is broken, the project's would answer and take our commits."""
    at = Path(os.path.abspath(cwd or "."))
    top = next((x.parent for x in (at, *at.parents) if x.name == HIDDEN), None)
    return {**(os.environ if env is None else env), "GIT_CEILING_DIRECTORIES": str(top)} if top else env


def run(args, timeout, cwd=None, env=None):
    """`returncode`, `stdout`, `stderr` of a command. After `timeout` seconds its whole tree is killed: code 124."""
    args = [str(a) for a in args]
    env = _under(cwd, env) if args[0] == "git" else env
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


LEFT = []  # what `detach` started and still runs


def detach(args, cwd=None, log=None):
    """Starts a command that outlives its caller, with no window: its pid. `log`: a file its output is added to."""
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in ("KIT_TICK", "VIBECODE_MAIN") and not k.upper().startswith("GIT_")}
    with open(log or os.devnull, "ab") as out:
        for flag in (BREAKAWAY, 0):
            with contextlib.suppress(PermissionError):  # the job forbids the breakaway
                proc = subprocess.Popen([str(a) for a in args], cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
                    stderr=out, **({"creationflags": FLAGS | flag} if WIN else {"start_new_session": True}))
                LEFT[:] = [*(x for x in LEFT if x.poll() is None), proc]  # a dropped handle: Python warns, and nobody waits for the child
                return proc.pid
    raise PermissionError(f"cannot start {args[0]}")


def by_hand(kit):
    """The start of a `kit` command as somebody types it, with that `kit.py`. In quotes when it holds more than plain
    letters: bash drops each `\\` that stands in none."""
    return f"{'python' if WIN else 'python3'} -I -X utf8 " + (str(kit) if re.fullmatch(r"[\w./:~-]+", str(kit)) else f'"{kit}"')


def typed(command):
    """`kit ready x`, whole: `kit` is no program on the machine, and a small model that is told the short form looks for one and gives up."""
    return by_hand(kit_cmd()[-1]) + command.removeprefix("kit")


def kit_cmd():
    """The start of a `kit` command line. The copy in `home()` when it has one, else this one."""
    kit = HERE / "kit.py"
    with contextlib.suppress(Refused):
        main = home() / HERE.relative_to(root(HERE)) / "kit.py"
        kit = main if main.is_file() else kit
    return [sys.executable, "-I", "-X", "utf8", str(kit)]


def engine():
    """The coding tool of this project, as a module: `engine/<name>.py`."""
    name = settings()["engine"]
    if not re.fullmatch(r"\w+", str(name)) or not (HERE / "engine" / f"{name}.py").is_file():
        refuse(f"no engine {name!r}", 'if .kit/kit.json has a change that nobody committed, the coordinator runs kit settings back, which keeps a copy, and tells the owner; if not, the owner sets "engine" in it to a file of engine/', 2)
    return importlib.import_module(f"engine.{name}")
