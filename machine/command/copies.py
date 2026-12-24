"""The kit's things that are installed in OpenCode's config folder: what is the kit's there, what is the owner's, and how
one is renewed. For `vibecode update`, `vibecode addons` and `deploy.py --install` / `--global`.

- Known is what the clone's history (its version tags too) has at the thing's path, or at the path it had before
  machine/ (before_of). Not known counts as the owner's: kept, and named. A link is the owner's too.
- An add-on is renewed whole or not at all: one changed file that the new version also has holds all of it back. The
  skill is renewed file by file, its changed ones kept, and put in place in one step like the rest.
- One step: the new state is built in SPARE, then two renames. A cut in between is put right by recover(), which each
  start of `vibecode` calls. Nothing of the owner's goes: files the kit never had move along, and the old copy is deleted
  only when the new one is in its place and nobody wrote in the old one meanwhile (stamp()).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import contextlib, hashlib, importlib.util, os, pathlib, shutil, tempfile, time

_spec = importlib.util.spec_from_file_location("where", pathlib.Path(__file__).with_name("home.py"))
where = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(where)
start = where.start()

SPARE, ASIDE = ".vibecode-next", ".vibecode-before"  # in the config folder: half-built things, and what was put aside
GLOBAL = "skills/vibecode/templates/opencode-global"  # where machine/ was before
PARTS = ("agents", "plugins", "tui-plugins", "scripts")  # the add-ons' folders, here and in the config folder
SKILL = (("skills/vibecode", ""), ("machine", "machine"), ("bin/start.py", "bin/start.py"))  # the clone's, the skill's
CHANGED = "you changed"  # how the reason of a held add-on begins
NOT_COPIED = shutil.ignore_patterns("__pycache__")


def before_of(path: str) -> str:
    """The path that this one of the clone had in the older kit."""
    folder, _, name = path.rpartition("/")
    if folder == "machine/command":
        return {"VERSION": "skills/vibecode/VERSION", "vibecode.md": "commands/vibecode.md"}.get(
            name, f"skills/vibecode/scripts/{name}")
    return GLOBAL + path[len("machine"):] if path.startswith("machine/") else path


def lines(clone, *args) -> list:
    return start.git(clone, *args).stdout.decode("utf-8", "replace").splitlines()


def tracked(clone, prefix: str) -> set:
    return {line.partition("\t")[2] for line in lines(clone, "ls-tree", "-r", "HEAD", "--", prefix)}


def history(clone, prefix: str) -> dict:
    """{path below `prefix`: {blob: [(commit, date)] that brought it}}, newest first, both places as one."""
    seen, commit, places = {}, None, dict.fromkeys((prefix, before_of(prefix)))
    for line in lines(clone, "log", "-m", "--format=%h%x09%cs", "--raw", "--no-abbrev", "--no-renames", "HEAD", "--tags",
                      "--", *places):
        if not line.startswith(":"):
            commit = tuple(line.split("\t")) if line else commit
            continue
        meta, _, path = line.partition("\t")
        place = next(p for p in places if path == p or path.startswith(p + "/"))
        old, new = meta.split()[2:4]
        had = seen.setdefault(path[len(place):].lstrip("/"), {})
        if new.strip("0"):
            had.setdefault(new, []).append(commit)
        if old.strip("0"):  # a merge's other side, or older than a shallow clone goes
            had.setdefault(old, [])
    return seen


def his_link(path: pathlib.Path) -> bool:
    """`path` itself points elsewhere (a link, a Windows junction); the config folder may."""
    same = lambda p: os.path.normcase(str(p))
    return same(os.path.realpath(path)) != same(pathlib.Path(os.path.realpath(path.parent)) / path.name)


def plan(clone, kit: str, root: pathlib.Path) -> list:
    """What the installed copy `root` of the clone's path `kit` lacks: rows (word, installed path, the kit's file or
    None). ADDED, UPDATED, REMOVED (the kit's own, dropped there), EDITED (the owner's)."""
    tree, hist, rows = {p[len(kit):].lstrip("/") for p in tracked(clone, kit)}, history(clone, kit), []
    blobs, place = start.blobs, lambda rel: root / rel if rel else root
    for rel in sorted(tree):
        src, dst = clone / kit / rel if rel else clone / kit, place(rel)
        if not src.is_file():
            continue
        if not os.path.lexists(dst):
            rows.append(("ADDED", dst, src))
        elif his_link(dst) or not dst.is_file():
            rows.append(("EDITED", dst, src))
        elif not (has := blobs(dst.read_bytes())) & blobs(src.read_bytes()):  # else equal, CRLF read as LF
            rows.append(("UPDATED" if has & set(hist.get(rel, ())) else "EDITED", dst, src))
    for f in [root] if root.is_file() else sorted(root.rglob("*")):
        rel = "" if f == root else f.relative_to(root).as_posix()
        if "__pycache__" in f.parts or rel in tree or rel not in hist or not f.is_file():
            continue  # the kit's today, or the owner's own file (never in the kit)
        known = not his_link(f) and blobs(f.read_bytes()) & set(hist[rel])
        rows.append(("REMOVED" if known else "EDITED", f, None))  # EDITED: the kit dropped it, the owner had changed it
    return rows


def stamp(root: pathlib.Path) -> dict:
    """The size and time of each file of `root`, Python's cache aside: equal means that nobody wrote there meanwhile."""
    out = {}
    for f in root.rglob("*") if root.is_dir() else [root]:
        with contextlib.suppress(FileNotFoundError):
            if "__pycache__" not in f.parts and (f.is_symlink() or not f.is_dir()):
                out[f.relative_to(root)] = (f.lstat().st_size, f.lstat().st_mtime_ns)
    return out


def recover(config: pathlib.Path) -> list:
    """Puts right what a cut left in SPARE: a thing whose new copy never took its place gets its old one back.
    [(the thing, None, or where its old copy is now because something else took the place)]."""
    spare, done = config / SPARE, []
    if not spare.is_dir():
        return done
    for old in sorted((spare / "old").glob("*/*")):
        rel = old.relative_to(spare / "old")
        at, waits = config / rel, os.path.lexists(spare / "new" / rel)
        if waits and at.is_dir() and not his_link(at) and not stamp(at):
            tidy(at)  # a program that was running made the folder anew, for Python's cache
        if not os.path.lexists(at):
            at.parent.mkdir(parents=True, exist_ok=True)
            os.rename(old, at)
            done.append((at, None))
        elif waits:
            done.append((at, aside(config, old)))
    shutil.rmtree(spare, ignore_errors=True)
    return done


@contextlib.contextmanager
def alone(config: pathlib.Path):
    """One `vibecode` at a time changes the installed things: the kit's file lock, freed when its holder dies."""
    name = hashlib.sha256(os.path.normcase(os.path.realpath(config)).encode()).hexdigest()[:12]
    ledger = where.load("row_ledger")
    try:
        with ledger.lock(pathlib.Path(tempfile.gettempdir()) / f"vibecode-copies-{name}"):
            yield
    except ledger.LedgerError:
        raise OSError(f"another vibecode is at work in {config}") from None


def put_back(config: pathlib.Path) -> list:
    """recover() before anything else looks at the copies: a line for each. Nothing to do costs one look."""
    if not (config / SPARE).is_dir():
        return []
    with alone(config):
        return [f"an update of {at.as_posix()} was cut off; the one before it is {f'in {to.as_posix()}' if to else 'back'},"
                " `vibecode update` goes on" for at, to in recover(config)]


def tidy(folder: pathlib.Path) -> None:
    shutil.rmtree(folder, ignore_errors=True) if folder.is_dir() else folder.unlink(missing_ok=True)


def switch(config: pathlib.Path, root: pathlib.Path, build, was=None) -> str:
    """`build(new)` makes the new copy of `root`, a file or folder two levels below `config`, beside it; then it takes
    its place. "" or why not: then the old one stands as it was. `was`: its stamp() when it was looked at."""
    rel = root.relative_to(config)
    new, old = config / SPARE / "new" / rel, config / SPARE / "old" / rel
    recover(config)
    was = stamp(root) if was is None else was
    for at in (new.parent, old.parent, root.parent):
        at.mkdir(parents=True, exist_ok=True)
    build(new)
    try:
        if os.path.lexists(root):
            os.rename(root, old)
            if stamp(old) != was:
                raise OSError(0, "a file there was changed just now")
        os.rename(new, root)
    except OSError as e:
        why = f"in use ({e.strerror}): end OpenCode, then `vibecode update` again"
        try:
            return why + "".join(f"; yours is in {to.as_posix()}" for _, to in recover(config) if to)
        except OSError:
            return why + "; the next start of `vibecode` puts yours back"
    tidy(config / SPARE)
    return ""


def put(src: pathlib.Path, dst: pathlib.Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(dst):  # a new file, never through a link
        dst.unlink()
    shutil.copy2(src, dst)


def fresh(src: pathlib.Path, new: pathlib.Path) -> None:
    shutil.copytree(src, new, ignore=NOT_COPIED) if src.is_dir() else put(src, new)


def apply(config: pathlib.Path, root: pathlib.Path, rows: list, was: dict) -> str:
    """The rows of plan() but the EDITED ones, in one step."""
    def build(new):
        if root.is_dir():
            shutil.copytree(root, new, symlinks=True, ignore=NOT_COPIED)
        for word, dst, src in rows:
            at = new if dst == root else new / dst.relative_to(root)
            if word in ("ADDED", "UPDATED"):
                put(src, at)
            elif word == "REMOVED":
                at.unlink(missing_ok=True)  # gone meanwhile
    return switch(config, root, build, was)


def renew(clone, config: pathlib.Path, root: pathlib.Path, parts, whole: bool) -> tuple:
    """Brings the installed copy `root` to the clone's HEAD. `parts`: (the clone's path, its place in `root`).
    (rows done or kept, why nothing was done or ""). `whole`: all or nothing."""
    if his_link(root):
        return [("EDITED", root, clone / parts[0][0])], f"it is a link to {os.path.realpath(root)}, which is yours"
    with alone(config):
        recover(config)
        was = stamp(root)
        rows = [row for kit, place in parts for row in plan(clone, kit, root / place if place else root)]
        if mine := changed(root, rows) if whole else "":
            return rows, f"{CHANGED} {mine}"
        todo = [r for r in rows if r[0] != "EDITED"]
        return rows, apply(config, root, todo, was) if todo else ""


def changed(root: pathlib.Path, rows: list) -> str:
    """The files of plan()'s `rows` that the owner changed and the kit still has."""
    return ", ".join(r[1].name if r[1] == root else r[1].relative_to(root).as_posix() for r in rows if r[0] == "EDITED" and r[2])


def strangers(clone, root: pathlib.Path, parts) -> list:
    """The files in `root` that no version of the kit had: what a replacement of the whole would lose."""
    know, out = {}, []
    for kit, place in parts:
        now = {rel: start.blobs((clone / kit / rel if rel else clone / kit).read_bytes())
               for p in tracked(clone, kit) if (clone / p).is_file() for rel in [p[len(kit):].lstrip("/")]}
        for rel, had in [*history(clone, kit).items(), *now.items()]:
            know.setdefault("/".join(x for x in (place, rel) if x), set()).update(had)
    for f in [root] if root.is_file() else sorted(root.rglob("*")):
        if "__pycache__" in f.parts or f.is_dir() and not his_link(f):
            continue
        rel = "" if f == root else f.relative_to(root).as_posix()
        if his_link(f) or not start.blobs(f.read_bytes()) & know.get(rel, set()):
            out.append(rel or f.name)
    return out


def keep(config: pathlib.Path, root: pathlib.Path) -> pathlib.Path:
    """A copy of `root` in ASIDE, before something takes its place."""
    to = spot(config, root)
    shutil.copytree(root, to, symlinks=True, ignore=NOT_COPIED) if root.is_dir() else shutil.copy2(root, to)
    return to


def aside(config: pathlib.Path, root: pathlib.Path) -> pathlib.Path:
    """Moves `root` out of the way, never deleted; its new place."""
    to = spot(config, root)
    os.rename(root, to)
    return to


def spot(config: pathlib.Path, root: pathlib.Path) -> pathlib.Path:
    """A free place in ASIDE."""
    to = config / ASIDE / f"{root.parent.name}-{root.name}-{time.strftime('%Y%m%d-%H%M%S')}"
    n = 1
    while os.path.lexists(to):
        n += 1
        to = to.with_name(f"{to.name.partition('~')[0]}~{n}")
    to.parent.mkdir(parents=True, exist_ok=True)
    return to
