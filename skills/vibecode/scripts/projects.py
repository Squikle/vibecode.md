"""The projects `vibecode` offers at its start, as plain data: the folders that have the kit, found without a disk scan.

rows(cwd, deployed, last_env) -> a list of dicts, in the order a menu shows them; the first one is the default:
  name, path (absolute); branch ("" when git names none); env (the CLI its seat names, "" when it has none);
  used (epoch seconds, None when nothing says); here (it is `cwd`); base (it has the kit).
- `cwd` with the kit is first, else the project `cwd` lies in; the rest by last use, newest first.
- `cwd` without the kit is the last row, its `base` False: picking it sets the kit up there.
Where it looks: the list file, the folders beside `cwd` and beside each listed project, and in `cwd` itself when that
has no kit: one level each, LOOK_S at most. Left out: git worktrees (`.git` is a file; `cwd` itself stays), folders
that are gone, hidden folders, and the home's own PERSONAL ones.
Last use: the newest of its last start here (the list file), its seat's last write, its last commit or checkout.
The list file: `~/.vibecode-projects.json`, `[{"path", "used"}]`, KEEP at most. remember() writes it at each start in a
project. It is a memory, never a need: unreadable, broken or read-only, a start goes on without it.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import datetime, json, os, pathlib, time

LIST = ".vibecode-projects.json"  # in the home folder
KEEP = 50  # listed projects, the last used
LOOK_S = 1.0  # stops the look beside when a drive is slow; 50 folders take a few ms
PERSONAL = {"desktop", "documents", "downloads", "library", "movies", "music", "pictures", "public"}
# in the home folder only: macOS asks the owner before a terminal may look into some of these


def list_file(home=None) -> pathlib.Path:
    return pathlib.Path(home or pathlib.Path.home()) / LIST


def listed(home=None) -> dict:
    """{path: last start} from the list file; what is not a row of it is dropped. OSError: it is there, unreadable."""
    try:
        data = json.loads(list_file(home).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError, RecursionError):
        return {}
    return {r["path"]: r["used"] for r in (data if isinstance(data, list) else [])
            if isinstance(r, dict) and isinstance(r.get("path"), str) and os.path.isabs(r["path"])
            and "\0" not in r["path"] and type(r.get("used")) in (int, float) and 0 <= r["used"] < 1e11}


def remember(folder, home=None, now=None) -> None:
    """`folder` was started now. Swapped in whole, so two starts at once leave a readable file."""
    folder, tmp = os.path.realpath(folder), None
    if is_worktree(folder):
        return
    try:
        have = {**listed(home), folder: int(time.time() if now is None else now)}
        last = sorted(have.items(), key=lambda kv: -kv[1])[:KEEP]
        path = list_file(home)
        tmp = path.with_name(f"{path.name}.{os.getpid()}")
        tmp.write_text(json.dumps([{"path": p, "used": t} for p, t in last], indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except (OSError, RuntimeError, ValueError):  # RuntimeError: no home folder; ValueError: a name UTF-8 cannot hold
        try:
            tmp and tmp.unlink(missing_ok=True)
        except OSError:
            pass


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


def rows(cwd, deployed, last_env, home=None) -> list:
    """The docstring above. `deployed(Path)`: it has the kit; `last_env(Path)`: its last CLI, or ""."""
    cwd, end = os.path.realpath(cwd), time.monotonic() + LOOK_S
    try:
        home = os.path.realpath(home or pathlib.Path.home())
        known = listed(home)
    except (OSError, RuntimeError):
        known = {}

    def has_kit(folder) -> bool:
        try:
            return deployed(pathlib.Path(folder))
        except OSError:
            return False

    def row(folder, base=True) -> dict:
        return {"name": os.path.basename(folder) or folder, "path": folder, "branch": branch_of(folder),
                "env": last_env(pathlib.Path(folder)) if base else "",
                "used": last_use(folder, known.get(folder)) if base else None, "here": folder == cwd, "base": base}

    here = has_kit(cwd)
    around = next((str(p) for p in pathlib.Path(cwd).parents if has_kit(p) and not is_worktree(p)), None)
    first = cwd if here else around
    looks = dict.fromkeys([os.path.dirname(cwd), *([] if here else [cwd]), *map(os.path.dirname, known)])

    def candidates():
        yield from filter(None, (first, around))
        yield from known
        for parent in looks:
            for folder in inside(parent, home):
                if time.monotonic() > end:
                    return
                yield folder

    found, seen = [], set()
    for folder in candidates():
        if not has_kit(folder) or (is_worktree(folder) and folder != cwd):
            continue
        try:
            key = same_key(folder)
        except OSError:  # gone since
            continue
        if key not in seen:
            seen.add(key)
            found.append(row(os.path.realpath(folder)))
    found.sort(key=lambda r: (r["path"] != first, -(r["used"] or 0), r["name"].lower()))
    return found + ([] if here else [row(cwd, base=False)])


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
