"""The projects `vibecode` offers at its start, as plain data: the folders that have the kit, found without a disk scan.

rows(cwd, deployed, last_env) -> a list of dicts, in the order a menu shows them; the first one is the default, unless
it is not `reachable` or has no `base`: then nothing is:
  name, path (absolute); kit (NEW: on the new core, else OLD; "" without one or not read); branch ("" when git
  names none); env (the CLI its seat names, "" when it has none);
  used (epoch seconds, None when nothing says); here (it is `cwd`); base (False only in the row that sets the kit up,
  None while `cwd` is too slow to tell: then it is the first row, may be picked, and nothing is the default);
  reachable (False: no answer within LOOK_S, or its drive is away; shown, never to be picked).
- `cwd` with the kit is first, else the project `cwd` lies in; the rest by last use, newest first.
- Then the ones not reachable; `others in <folder>`: a look into that folder was cut, what it found is listed.
- `cwd` without the kit is the last row, its `base` False: picking it sets the kit up there.
Where it looks: the list file, the folders beside `cwd` and beside each listed project, and in `cwd` itself when that
has no kit: one level each, all at once, LOOK_S in total. Left out: git worktrees (`.git` is a file; `cwd` itself and
the one it lies in stay), folders that are gone, hidden folders, and the home's own PERSONAL ones.
Last use: the newest of its last start here (the list file), its seat's last write, its last commit or checkout.
A project on the new core (CORE in it, whole or not; its git worktrees with it) is one of them, and this kit writes nothing into it: the caller's
`deployed` counts it in; core_root() is what deploy.py and `vibecode` refuse by.
The list file: `~/.vibecode-projects.json`, `[{"path", "used"}]`, KEEP at most, with `"wall": true` where the last start was on the new core. remember() writes it at each start in a
project. It is a memory, never a need: unreadable, broken or read-only, a start goes on without it.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import datetime, importlib.util, json, os, pathlib, re, shlex, threading, time

LIST = ".vibecode-projects.json"  # in the home folder
CORE = "tools/kit/manifest.json"  # the new core's record in a project, or in its HIDDEN
HIDDEN = ".vibecode"  # the folder in a project that holds all of the new core; an early one lies in the project itself
NEW, OLD = "new vibecode", "old vibecode"  # what a menu and core/guide call the two
KEEP = 50  # listed projects, the last used
LOOK_S = 1.0  # for the whole look; 50 folders take a few ms
LOCK_S = 3  # for another start to finish its write
PERSONAL = {"desktop", "documents", "downloads", "library", "movies", "music", "pictures", "public"}
# in the home folder only: macOS asks the owner before a terminal may look into some of these


def new_core(folder, doubt=False) -> bool:
    """`folder` holds CORE, readable or not; `doubt`: the answer when it cannot be looked at."""
    for at in (folder, os.path.join(folder, HIDDEN)):
        try:
            os.stat(os.path.join(at, CORE))
        except (FileNotFoundError, NotADirectoryError, ValueError):
            continue
        except OSError:
            return doubt
        return True
    return False


def core_home(project) -> pathlib.Path:
    """What holds the new core's folders and where its chats open: HIDDEN of `project`, else `project` itself."""
    at = pathlib.Path(project, HIDDEN)
    return at if os.path.isfile(at / CORE) else pathlib.Path(project)


def core_root(folder):
    """The new core's project `folder` is, lies in or is a git worktree of; None: none. In doubt it is one."""
    folder = pathlib.Path(folder).expanduser().resolve()
    if inside := next((at.parent for at in (folder, *folder.parents) if at.name == HIDDEN and new_core(at)), None):
        return inside  # HIDDEN has a git of its own, and so may a job in it
    for at in (folder, *folder.parents):
        if new_core(at, doubt=True):
            return at
        if os.path.exists(at / ".git"):
            return core_checkout(at)
    return None


def core_checkout(top):
    """For `top`, a checkout without CORE: the core's checkout it is a git worktree of, the one on `main` or the first
    one; None: none; `top` itself: in doubt. From git's own files: a git that hangs would hold the start."""
    if os.path.isdir(top / ".git"):
        return None
    try:
        to = (top / ".git").read_text(encoding="utf-8").partition("gitdir:")[2].strip()
        if not to or not (top / to).is_dir():
            return top
        gitdir = (top / to).resolve()
        if not (gitdir / "commondir").exists():  # a submodule's, or a git folder kept apart: `top` is its checkout
            return None
        common = (gitdir / (gitdir / "commondir").read_text(encoding="utf-8").strip()).resolve()
        config = (common / "config").read_text(encoding="utf-8", errors="replace")
        named = re.search(r'(?m)^\s*worktree\s*=\s*"?(.*?)"?\s*$', config)  # a submodule names its checkout here
        first = (common / named[1]).resolve() if named else common.parent if common.name == ".git" else None
        mains = [(at.parent / at.read_text(encoding="utf-8").strip()).parent for at in common.glob("worktrees/*/gitdir")
                 if (at.parent / "HEAD").read_text(encoding="utf-8").strip() == "ref: refs/heads/main"]
    except (OSError, ValueError):
        return top
    if found := next((at for at in (*mains, first) if at and new_core(at, doubt=True)), None):
        return found
    bare = re.search(r"(?m)^\s*bare\s*=\s*true\s*$", config)
    return None if first or mains or bare else top


def core_says(root) -> str:
    """The refusal, with a line that runs from any folder."""
    kit, said = str(core_home(root) / "tools" / "kit" / "kit.py"), "runs the new core"
    if not os.path.isfile(kit):
        return f"{root} counts as a project that {said}, with no tools/kit/kit.py to ask; this kit writes nothing there"
    line = shown([sys.executable, "-I", "-X", "utf8", kit, "status", root])
    return f"{root} {said}, and this kit writes nothing there; run: {line}"


def shown(cmd: list) -> str:
    """`cmd` as a line to paste in this OS's usual shell: sh's quoting off Windows; on Windows PowerShell's (`& ` first,
    so a quoted program runs; a part with anything but letters, digits and `-_.:\\/=` in single quotes, each quote
    in it doubled: PowerShell reads the curly ones as quotes too)."""
    if os.name != "nt":
        return shlex.join(map(str, cmd))
    quoted = lambda x: "'" + re.sub("(['\u2018-\u201b])", r"\1\1", x) + "'"
    return "& " + " ".join(x if re.fullmatch(r"[\w\-.:\\/=]+", x) else quoted(x) for x in map(str, cmd))


def list_file(home=None) -> pathlib.Path:
    return pathlib.Path(home or pathlib.Path.home()) / LIST


def listed(home=None, walled=True) -> dict:
    """{path: last start} from the list file; what is not a row of it is dropped. OSError: it is there, unreadable.
    `walled=False`: without those last opened on the new core, whose wall kept the project's own programs out."""
    try:
        data = json.loads(again(lambda: list_file(home).read_text(encoding="utf-8")))
    except (FileNotFoundError, ValueError, RecursionError):
        return {}
    return {r["path"]: r["used"] for r in (data if isinstance(data, list) else [])
            if isinstance(r, dict) and isinstance(r.get("path"), str) and os.path.isabs(r["path"])
            and "\0" not in r["path"] and type(r.get("used")) in (int, float) and 0 <= r["used"] < 1e11
            and (walled or r.get("wall") is not True)}


def behind(folders) -> set:
    """Those of `folders` that have their wall, HIDDEN with the new core in it. All looked at at once, LOOK_S in total: one on a dead network drive is none."""
    found, end = [], time.monotonic() + LOOK_S
    look = lambda at: core_home(at) != pathlib.Path(at) and found.append(at)
    looks = [threading.Thread(target=look, args=(at,), daemon=True) for at in folders]
    for one in looks:
        one.start()
    for one in looks:
        one.join(max(0, end - time.monotonic()))
    return set(found)


def remember(folder, home=None, now=None, wall=False) -> None:
    """`folder` was started now, `wall`: on the new core. Under the kit's file lock (`<list>.lock`), so starts at once lose no entry; swapped in
    whole, so a reader never sees half a file. The others that have their wall now are noted too: a pull may take it before their next start."""
    folder, tmp = os.path.realpath(folder), None
    if is_worktree(folder):
        return
    try:
        ledger = locks()
    except OSError:  # a copy of the kit without its lock
        return
    try:
        path = list_file(home)
        walls = behind({*listed(home, walled=False)} - {folder})
        with ledger.lock(path):
            have, bare = {**listed(home), folder: int(time.time() if now is None else now)}, {*listed(home, walled=False)} - {folder} - walls
            bare |= set() if wall else {folder}
            last = sorted(have.items(), key=lambda kv: -kv[1])[:KEEP]
            tmp = path.with_name(f"{path.name}.{os.getpid()}")
            tmp.write_text(json.dumps([{"path": p, "used": t, **({} if p in bare else {"wall": True})} for p, t in last], indent=1) + "\n", encoding="utf-8")
            again(lambda: os.replace(tmp, path))
    except (OSError, RuntimeError, ValueError, ledger.LedgerError):
        # RuntimeError: no home folder; ValueError: a name UTF-8 cannot hold; LedgerError: LOCK_S are over
        try:
            tmp and tmp.unlink(missing_ok=True)
        except OSError:
            pass


def locks():
    """The kit's file lock: `lock(path)` of the row ledger, freed by the system when its holder dies."""
    path = pathlib.Path(__file__).resolve().with_name("row_ledger.py")
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.WAIT_S = LOCK_S
    return mod


def again(act):
    """`act()`, tried again: on some systems the list cannot be read while another start swaps it in, nor swapped in while one reads it."""
    for left in range(4, -1, -1):
        try:
            return act()
        except PermissionError:
            if not left:
                raise
            time.sleep(0.02)


def is_worktree(folder) -> bool:
    return os.path.isfile(os.path.join(folder, ".git"))


def same_key(folder):
    """One value per folder, whatever its spelling (case, links)."""
    st = os.stat(folder)
    return (st.st_dev, st.st_ino) if st.st_ino else os.path.normcase(os.path.realpath(folder))


def inside(parent, home) -> list:
    """The folders right in `parent`, but hidden and PERSONAL ones; [] when it cannot be read."""
    skip = PERSONAL if home and os.path.normcase(parent) == os.path.normcase(home) else ()
    try:
        with os.scandir(parent) as it:
            return [e.path for e in it if not e.name.startswith((".", "$")) and e.name.lower() not in skip]
    except OSError:
        return []


def branch_of(folder) -> str:
    """The branch `.git` names, a short commit when detached; read from its files: a git process per row is slow."""
    git = os.path.join(folder, ".git")
    try:
        if os.path.isfile(git):  # a worktree's: `gitdir: <path>`
            git = os.path.join(folder, pathlib.Path(git).read_text(encoding="utf-8").partition("gitdir:")[2].strip())
        head = pathlib.Path(git, "HEAD").read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return ""
    return head.removeprefix("ref: refs/heads/") if head.startswith("ref:") else head[:7]


def last_use(folder, started=None):
    times = [started] if started is not None else []
    for rel in (".work/seat.json", ".git/logs/HEAD"):
        try:
            times.append(os.path.getmtime(os.path.join(folder, rel)))
        except OSError:
            pass
    return max(times, default=None)


def away(folder) -> bool:
    """A folder with no kit in it that is not simply gone: its drive or host does not answer."""
    drive = os.path.splitdrive(folder)[0]
    try:
        os.stat(drive + os.sep if drive else folder)
    except FileNotFoundError:
        return bool(drive)
    except OSError:
        return True
    return False


def rows(cwd, deployed, last_env, home=None) -> list:
    """The docstring above. `deployed(Path)`: it has the kit; `last_env(Path)`: its last CLI, or "".
    Each place is looked at on a daemon thread of its own: nothing can stop a file call to a dead host (21 s each)."""
    cwd, end, over = os.path.realpath(cwd), time.monotonic() + LOOK_S, threading.Event()
    try:
        home = os.path.realpath(home or pathlib.Path.home())
        known = listed(home)
    except (OSError, RuntimeError):
        known = {}
    beside = os.path.dirname(cwd)

    def safe(ask, folder, refused):
        try:
            return ask(pathlib.Path(folder))
        except OSError:
            return refused

    def has_kit(folder) -> bool:
        return safe(deployed, folder, False)

    def row(folder, base=True) -> dict:
        return {"name": os.path.basename(folder) or folder, "path": folder, "branch": branch_of(folder),
                "kit": (NEW if safe(core_root, folder, None) else OLD) if base else "",
                "env": safe(last_env, folder, "") if base else "",
                "used": last_use(folder, known.get(folder)) if base else None, "here": folder == cwd, "base": base,
                "reachable": True}

    def unreached(folder, others=False) -> dict:
        name = os.path.basename(folder) or folder
        return {"name": f"others in {name}" if others else name, "path": folder, "kit": "", "branch": "", "env": "",
                "used": None if others else known.get(folder), "here": folder == cwd and not others, "base": True,
                "reachable": False}

    def one(folder, got) -> None:
        if has_kit(folder) and (folder == cwd or not is_worktree(folder)):
            got.append(row(os.path.realpath(folder)))
        elif folder == cwd:
            got.append(row(cwd, base=False))
        elif not is_worktree(folder) and away(folder):
            got.append(unreached(folder))

    def around(_, got) -> None:
        """The project `cwd` lies in; a worktree only when `cwd` has no kit of its own."""
        p = next((str(p) for p in pathlib.Path(cwd).parents if has_kit(p)), None)
        if p and not (is_worktree(p) and has_kit(cwd)):
            got.append(row(p))

    def look_in(parent, got) -> None:
        if parent == cwd and has_kit(cwd):
            return
        # The one `cwd` lies in comes last, so a slow read of it cuts off no other: no system promises the entries' order.
        for folder in sorted(inside(parent, home), key=lambda f: cwd.startswith(os.path.join(f, ""))):
            if over.is_set():
                return
            if folder != cwd and folder not in known and has_kit(folder) and not is_worktree(folder):
                got.append(row(os.path.realpath(folder)))

    jobs = [(one, cwd), (around, beside), *((one, p) for p in known if p != cwd)]
    jobs += [(look_in, p) for p in dict.fromkeys([beside, cwd, *map(os.path.dirname, known)])]
    looks = []
    for fn, place in jobs:
        got = []
        looks.append((fn, place, got, threading.Thread(target=fn, args=(place, got), daemon=True)))
        looks[-1][-1].start()
    for *_, thread in looks:
        thread.join(max(0, end - time.monotonic()))
    # is_alive before got: a thread may end in between
    looks = [(fn, place, thread.is_alive(), list(got)) for fn, place, got, thread in looks]
    over.set()
    late = [(fn, place) for fn, place, alive, got in looks if alive and (fn is look_in or not got)]
    all_rows = [r for *_, got in looks for r in got] + [unreached(p) for fn, p in late if fn is one and p != cwd]
    lead = [{**unreached(cwd), "base": None, "reachable": True}] if (one, cwd) in late else []

    dead, found, last = {r["path"]: r for r in all_rows if not r["reachable"]}, {}, []
    for r in all_rows:
        if not r["base"]:
            last = [r]
        elif r["reachable"]:
            try:
                found.setdefault(same_key(r["path"]), r)
            except OSError:  # gone since
                pass
    silent = {*dead, *map(os.path.dirname, dead), *(r["path"] for r in lead)}  # its own row says it already
    cut = [unreached(p, others=True) for p in dict.fromkeys(p for fn, p in late if fn is not one) if p not in silent]
    if last and (around, beside) in late:  # `cwd` may lie in a project: no other one is the default
        lead, cut = [unreached(beside, others=True)], [r for r in cut if r["path"] != beside]
    first = cwd if not last else next((r["path"] for fn, *_, got in looks if fn is around for r in got), None)
    order = lambda r: (r["path"] != first, -(r["used"] or 0), r["name"].lower())
    return lead + sorted(found.values(), key=order) + sorted(dead.values(), key=order) + cut + last


def note(row) -> str:
    """What a menu says of a row instead of its kit, branch, CLI and last use; "" for a project read in full."""
    if row["base"] is False:
        return "no vibecode yet: set it up here"
    if row["base"] is None:
        return "slow, not read yet"
    if row["reachable"]:
        return ""
    return "not all read in time" if row["name"].startswith("others in ") else "not reachable"


def ago(used, now=None) -> str:
    """`used` for a reader: `5 min ago`, `3 h ago`, `2 days ago`, past 30 days the date; `-` for None."""
    if used is None:
        return "-"
    s = (time.time() if now is None else now) - used
    if s < 60:
        return "just now"
    for size, word, top in ((60, "min", 60), (3600, "h", 24), (86400, "day", 31)):
        if (n := int(s // size)) < top:
            return f"{n} {word}{'s' if word == 'day' and n > 1 else ''} ago"
    return datetime.date.fromtimestamp(used).isoformat()
