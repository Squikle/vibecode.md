"""Where the project's docs stand, how one is made at its first use, and how a change to them is kept.

A command commits what it wrote and nothing else: an open edit in the main checkout holds up every merge that writes the
same file, and one of the roles that change a row here may not commit by hand."""
import contextlib
import hashlib
from pathlib import Path

import common

CUT = "kit/plan-cut.json"
FORMS = Path(__file__).resolve().parent / "forms"
COME_WITH = {"BACKLOG.md": "kit plan add", "specs": "kit plan add --spec", "DECISIONS.md": "kit decide",
             "QUESTIONS.md": "kit plan question", "log/order.md": "kit plan word", "VISION.md": "the first interview",
             "ROADMAP.md": "the first interview", "ARCHITECTURE.md": "the architect's first pass",
             "PREVIEWS.md": "the first plan that the owner shall read"}


def where(*name, top=None):
    """The one place that knows the folder of the docs."""
    if hasattr(common, "docs"):
        return common.docs(*name, top=top)
    return common.desk(top).joinpath("docs", *name)


def short(path, top=None):
    """As it is written in a doc or an answer: from the project's own folder on."""
    for base in (common.desk(top), common.home()):
        if Path(path).is_relative_to(base):
            return Path(path).relative_to(base).as_posix()
    return Path(path).as_posix()


def read(path):
    """The file with its own line ends, or None. `common.read` makes them all alike."""
    try:
        return common._again(Path(path).read_bytes, path).decode("utf-8", "surrogateescape")
    except FileNotFoundError:
        return None


@contextlib.contextmanager
def hold(top):
    """One change to the plan at a time, from the read to the commit. On `main` no merge lands in between either: a table that
    was read before it would bring its row back. Held for a minute by another: `NOT NOW`, and nothing is written."""
    with common.lock("plan", 60), common.lock("merge", 60) if Path(top) == common.main_checkout(top) else contextlib.nullcontext():
        yield


def form(name):
    return common.read(FORMS / name)


def refuse_foreign(path, text):
    """Not UTF-8: it can be read, but nobody writes it back over a guess."""
    for n, line in enumerate(text.split("\n"), 1):
        try:
            line.encode("utf-8")
        except UnicodeEncodeError:
            common.refuse(f"{path}, line {n}, is not UTF-8", "save that file as UTF-8, then run this again")


def _unchanged(path, was):
    if read(path) != was:
        common.refuse(f"{path} changed meanwhile, by another program", "run it again")


def write(files, moves=()):
    """{path: (the text it was read with or None, its new text)}, and each file of `moves` from its old path to its new one. The
    backlog comes last: a run that is cut leaves the row there, and the same command goes on from it."""
    for path, (was, text) in files.items():
        refuse_foreign(path, text)
        _unchanged(path, was)
    for path in sorted(files, key=lambda x: x.name == "BACKLOG.md"):
        if path.name == "BACKLOG.md":
            _move(moves)
            moves = ()
        _unchanged(path, files[path][0])  # once more, right before it: somebody may have saved it in an editor
        common.write(path, files[path][1])
    _move(moves)


def _move(moves):
    for old, new in moves:
        new.parent.mkdir(parents=True, exist_ok=True)
        common._again(lambda old=old, new=new: old.replace(new), old)


def _seen(top, paths):
    """Those of them that git does not ignore: only they can be committed. `check-ignore` refuses `--literal-pathspecs`, as `git` here has it."""
    names = {x: x.relative_to(top).as_posix() for x in paths}
    hidden = common.run(["git", "-c", "core.quotepath=off", "check-ignore", "--", *names.values()], 120, cwd=top).stdout.splitlines() if names else ()
    return [x for x in paths if names[x] not in hidden]


def save(files, says, moves=()):
    """`write`, and a commit of these files alone, with what a run that was cut left of its own. Gives the reason and the command
    when they are not committed."""
    top = common.desk()
    inside = _seen(top, [x for x in (*files, *(path for pair in moves for path in pair)) if x.is_relative_to(top)])
    if not inside:
        write(files, moves)
        return ""
    ours = _ours(top)[1]
    before = [x for x in _open(top, inside) if top / x not in ours]  # looked at first: afterwards nobody can tell whose edit it is
    if not before:
        after = {**{x: _hash(_bytes(x)) for x in ours}, **{x: _hash(text.encode("utf-8", "surrogateescape")) for x, (_, text) in files.items()},
                 **{new: _hash(_bytes(old)) for old, new in moves}, **{old: None for old, _ in moves}}
        _note(top, {"says": says, "files": {x.relative_to(top).as_posix(): what for x, what in after.items() if x.is_relative_to(top)}})
    write(files, moves)
    inside = [x for x in dict.fromkeys([*inside, *ours]) if x.exists() or git(top, "ls-files", "--", x).stdout]  # a new file that moved: git never knew its old path
    why = f"open edits stood there before ({before[0]}): read them first; if they are not yours, ask the owner whether they may go in too" if before else _commit(top, inside, says)
    return _not_committed(top, why, inside, says)


def keep(top, files, says):
    """A commit of files that are written already. Gives what `save` gives when they are not committed."""
    if not (files := _seen(top, files)):
        return ""
    _note(top, {"says": says, "files": {x.relative_to(top).as_posix(): _hash(_bytes(x)) for x in files}})
    return _not_committed(top, _commit(top, files, says), files, says)


def _not_committed(top, why, paths, says):
    if not why:
        _note(top, None)
        return ""
    names = " ".join(f'"{short(x, top)}"' for x in paths)
    return f'not committed: {why}; then: git add -A -- {names}; git commit -m "{says}" -- {names}'


def _open(top, paths):
    """The files among these, or below them, with an edit that is not committed."""
    out = git(top, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all", "--", *paths).stdout if paths else ""
    return [x[3:] for x in out.split("\0") if x]


def _bytes(path):
    try:
        return common._again(Path(path).read_bytes, path)
    except FileNotFoundError:
        return None


def _hash(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def _note(top, what):
    """What a run is about to write in this checkout, until it is committed."""
    path = common.work() / CUT
    have = {k: v for k, v in (common.read(path) or {}).items() if k != Path(top).as_posix()}
    common.write(path, {**have, Path(top).as_posix(): what} if what else have)


def _noted(top):
    return (common.read(common.work() / CUT) or {}).get(Path(top).as_posix()) or {"says": "", "files": {}}


def _ours(top):
    """(what the run was about that was cut, the files it left open). A file that somebody has changed since is not among them."""
    have = _noted(top)
    mine = [top / x for x, what in have["files"].items() if _hash(_bytes(top / x)) == what]
    left = _open(top, mine)
    return have["says"], [x for x in mine if x.relative_to(top).as_posix() in left]


def finish(top, says=None):
    """Commits what a run left open that was cut before its commit, when there is any; with `says` only when it was about that."""
    about, left = _ours(top)
    if not left or says not in (None, about):
        return ""
    return _not_committed(top, _commit(top, left, about), left, about) or f"committed what a run left that was cut: {', '.join(short(x, top) for x in left)}"


def _commit(top, paths, says):
    """Nothing when it went in, else git's words; then nothing is left staged."""
    noted = _noted(top)["files"]
    done = git(top, "add", "-A", "--", *paths)
    late = next((x for x in paths if _hash(_bytes(x)) != noted.get(x.relative_to(top).as_posix())), None)  # right before the commit
    if late:
        git(top, "reset", "-q", "--", *paths)
        return f"{short(late, top)} was changed right after the write, by another program, read it first"
    if not done.returncode:
        done = git(top, "commit", "-q", "-m", says, "--", *paths)
        if done.returncode:
            git(top, "reset", "-q", "--", *paths)
    return " ".join((done.stderr or done.stdout or "git gave no reason").split())[:200] if done.returncode else ""


def git(top, *args):
    return common.run(["git", "--literal-pathspecs", *args], 120, cwd=top)


def there():
    """The lines of `kit plan docs`."""
    paths = {where(*name.split("/")): by for name, by in COME_WITH.items()}
    return [f"there    {short(x)}" if x.exists() else f"not yet  {short(x)}: comes with {by}" for x, by in paths.items()]
