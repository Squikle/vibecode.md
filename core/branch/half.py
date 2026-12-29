"""Half a merge is taken out of the main checkout with no write over what the owner may save there meanwhile.

A half-written file is moved aside, in one step, and only then compared with what git was writing: what he saves after
that step is a new file, and git writes only what is missing. In `kit-half/`, beside git's own files of the main
checkout:

    <n>/new/   what git was writing, whole
    <n>/was/   what was moved aside. The next `kit merge` looks at it once more before it goes: this process may be
               killed before it compares, and a program that had the file open still writes into it here
    kept/<n>/  his words whose place was taken: `file.txt`, by a short name that every program can open, and its real
               one in `name`. Only he removes them, and what he puts beside them stays too
    <n>/held/  while git writes a merge: a second name for each file it replaces or deletes (`hold`)"""
import contextlib
import itertools
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from pathlib import Path

import common
from branch import shared

ARGS = 25_000  # signs in the names of one command: Windows ends a line at 32,767
WRITE_S = 600  # seconds for git to write files
HELD = "held.json"  # [[file, its sha, when it was written, its size]], in the order of `held/`


def own_git() -> Path:
    """git's folder for the main checkout. By no git call, as each merge asks."""
    main = common.main_checkout()
    own = main / ".git"
    return main / own.read_text("utf-8").split("gitdir:", 1)[1].strip() if own.is_file() else own


def shares() -> Path:
    """git's folder for all worktrees."""
    own = own_git()
    more = own / "commondir"
    return Path(os.path.normpath(own / more.read_text("utf-8").strip())) if more.is_file() else own


def folder() -> Path:
    """Nothing can be moved to another drive: it is in the checkout then."""
    main, own = common.main_checkout(), own_git()
    return (own if own.stat().st_dev == main.stat().st_dev else main) / "kit-half"


def look() -> None:
    """At the start of a merge: what an earlier one moved aside goes, but for what turns out to be his."""
    here, words = long(folder()), []
    if not here.exists():
        return
    for one in _numbered(here):
        if (one / HELD).exists():  # its git may still be at work: `let_go`
            continue
        for moved in _files(one / "was"):
            name = moved.relative_to(one / "was").as_posix()
            if not _known(moved, one / "new" / name):
                words += do(lambda: _his(one, name)) or []
        shutil.rmtree(one / "was", ignore_errors=True)
        if not (one / "was").exists():  # without `new/` the rest would look like his
            shutil.rmtree(one, ignore_errors=True)
    if words:
        tell(words)
    if left := waits():
        print(f"kit: {left}", file=sys.stderr)
    _tidy(here)


def waits() -> str:
    """The line on his words that are kept here and that he has not taken yet, or ""."""
    here = long(folder())
    return _line(kept) if here.exists() and (kept := _kept(here)) else ""


def _numbered(here: Path) -> list[Path]:
    return sorted(x for x in here.iterdir() if x.name.isdigit())


def _tidy(here: Path) -> None:
    with contextlib.suppress(OSError):  # each folder goes only when it is empty
        if (here / "kept").exists():
            (here / "kept").rmdir()
        if [x.name for x in here.iterdir()] == [".gitignore"]:
            (here / ".gitignore").unlink()
        here.rmdir()


def hold(files: dict[str, str]) -> None:
    """Before git replaces or deletes these files, {file: its sha there}: it looks at all of them first and writes them then, and
    what he saves in between is gone with the old file. So each gets a second name here. An editor that writes into the file
    itself writes into this one as well. One that puts a new file in its place does not, and a disk without hard links has none."""
    main, here, seen = long(common.main_checkout()), long(folder()), []
    for name, sha in files.items():
        with contextlib.suppress(OSError):
            if not blocked(name) and stat.S_ISREG((at := os.lstat(main / name)).st_mode):
                seen.append([name, sha, at.st_mtime_ns, at.st_size])
    if not seen:
        return
    with contextlib.suppress(OSError):
        one = _free(here)
        (one / "held").mkdir(parents=True)
        _hide(here)
        common.write(one / HELD, json.dumps(seen))  # not as it is: a name of Linux may be no UTF-8
        for n, (name, *_) in enumerate(seen):
            with contextlib.suppress(OSError):
                os.link(main / name, one / "held" / str(n))


def let_go() -> None:
    """Once that git has ended: what he saved meanwhile is kept, and said. The rest goes."""
    here, words = long(folder()), []
    if not here.exists():
        return
    for one in _numbered(here):
        if not (one / HELD).exists():
            continue
        stuck = False
        for n, (name, sha, *seen) in enumerate(common.read(one / HELD)):
            moved = one / "held" / str(n)
            if os.path.lexists(moved) and _saved(moved, name, sha, seen):
                try:
                    words.append(_keep(here, moved, name))
                except OSError:  # a program holds it open: it is named where it is, and the next merge asks again
                    stuck = True
                    words.append((name, moved))
        if not stuck:
            shutil.rmtree(one, ignore_errors=True)
    if words:
        print(f"kit: {_line(words)}", file=sys.stderr)
    _tidy(here)


def _saved(moved: Path, name: str, sha: str, seen: list[int]) -> bool:
    """Has he written into it, and is that nowhere else? What cannot be read is his."""
    path = long(common.main_checkout()) / name
    try:
        at = os.lstat(moved)
        if [at.st_mtime_ns, at.st_size] == seen:
            return False
        if os.path.lexists(path) and os.path.samestat(at, os.lstat(path)):
            return False
        its, now = (shared.git("hash-object", f"--path={name}", plain(x)).stdout.strip() if x.is_file() else "" for x in (moved, path))  # whatever ends their lines
    except OSError:
        return True
    return not its or its not in (sha, now)


def _hide(here: Path) -> None:
    if here.parent == long(common.main_checkout()):
        (here / ".gitignore").write_text("*\n")


def begun(new: str, names: dict[str, str]) -> tuple[Path, list[str]]:
    """(the `<n>/` for them, those that hold the start of what git was writing, and nothing else). `names`: {file: its
    sha in `new`}. They may be whole and end their lines otherwise: git says then whether it is the same file. One that
    git cannot write here, by a filter that fails, is compared with nothing and stays where it is: an open edit."""
    here = long(folder())
    one = _free(here)
    if not names:
        return one, []
    one.mkdir(parents=True)
    _hide(here)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as own:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(own) / "index")}
        shared.told("read-tree", new, env=env)
        for part in _parts(names):
            to = ("checkout-index", "-q", f"--prefix={plain(one)}/new/", "--")
            if shared.git(*to, *part, env=env, wait=WRITE_S).returncode:
                for name in part:  # it stops at the first one: the others must not wait for that
                    if not os.path.lexists(one / "new" / name):
                        shared.git(*to, name, env=env)
    return one, [x for x in names if _half(one, x, names[x])]


def aside(one: Path, names: list[str], brought: set[str]) -> tuple[list[tuple[str, Path]], common.Refused | None]:
    """(his words that are kept, what could not be moved). With a file that the merge `brought` its empty folders go."""
    main, words, stuck = long(common.main_checkout()), [], None
    for name in names:
        moved = one / "was" / name
        try:  # one that is held open leaves none of the others half done
            do(lambda: moved.parent.mkdir(parents=True, exist_ok=True))
            if blocked(name):  # since it was compared
                continue
            do(lambda: os.rename(main / name, moved))
            # a link that came in that moment: it may be a file from behind it
            if os.path.lexists(moved) and (blocked(name) or not _known(moved, one / "new" / name)):
                words += do(lambda: _his(one, name)) or []
            for above in list(Path(name).parents)[:-1] if name in brought else ():
                if do(lambda: blocked(above / "x") or any((main / above).iterdir()) or (main / above).rmdir()):
                    break
        except common.Refused as e:
            stuck = stuck or common.Refused(f"{e.why}. End what holds it if you started it, else tell the owner; then run this again", e.fix, 3)
    return words, stuck


def restore(names: list[str], was: dict[str, tuple[str, str]]) -> common.Refused | None:
    """The old files, from git's index. `was`: {file: (mode, sha)}. Without `-f` git leaves a file that is there. Then
    it notes nothing of the ones beside it, and by some settings those look changed until it compares them anew."""
    main = common.main_checkout()
    for part in _parts(names):
        done = shared.git("checkout-index", "-q", "-u", "--", *part, cwd=main, wait=WRITE_S)
        if done.returncode:
            anew = [shared.git("update-index", *(y for x in some for y in ("--cacheinfo", x)), cwd=main)
                    for some in _parts(f"{','.join(was[x])},{x}" for x in part)]
            gone = [x for x in part if not os.path.lexists(long(main) / x)]
            if gone or any(x.returncode for x in anew):
                return _not_back(part, gone, next((x for x in anew if x.returncode and not gone), done))
    return None


def _not_back(part: list[str], gone: list[str], done) -> common.Refused:
    """A line to be pasted for the missing files alone. It is pasted later, so it is one that writes over nothing."""
    main = common.main_checkout()
    lock = main / shared.told("rev-parse", "--git-path", "index.lock", cwd=main).strip()
    held = f"{lock} is there. Close the git that is at work" if lock.exists() else f"{shared.said(done)}. See to it"
    why = f"{main} holds half a merge that git cannot take back: {held}, then run this again"
    if his := [x for x in shared.unsaved(main, "refs/heads/main") if x in part]:
        why += f". What you saved meanwhile in {shared.names(his)} is the newer one and stays"
    if gone:
        some = " ".join(f'"{x}"' for x in gone[:shared.SHOWN])
        why += f'. Or the owner types in a terminal, only what is missing: git -C "{main.as_posix()}" checkout-index -u -- {some}'
    return common.Refused(why, "end what holds those files if you started it, else tell the owner", 3)


def tell(words: list[tuple[str, Path]]) -> None:
    common.refuse(_line(words), "tell the owner: they take what they need, and only they delete the second file", 3)


def blocked(name) -> bool:
    """A file or a link stands where one of its folders belongs: what is behind a link is not the project's."""
    main = long(common.main_checkout())
    return any(no_folder(main / x) for x in list(Path(name).parents)[:-1])


def no_folder(path: Path) -> bool:
    return os.path.lexists(path) and (shared.is_link(path) or not path.is_dir())


def long(path: Path) -> Path:
    """For Python's own calls: where a setting of Windows is off, a path of over 259 signs is not there for them."""
    text = os.path.abspath(path)
    if os.name != "nt" or text.startswith("\\\\?\\"):
        return Path(path)
    return Path("\\\\?\\UNC" + text[1:] if text.startswith("\\\\") else "\\\\?\\" + text)


def plain(path: Path) -> str:
    """The same for git, and for him."""
    text = str(path).replace("\\\\?\\UNC\\", "\\\\").replace("\\\\?\\", "") if os.name == "nt" else str(path)
    return Path(text).as_posix()


def do(act):
    """What `act` gives, or None when its file went in that very moment: another git may be at work there."""
    try:
        return act()
    except FileNotFoundError:
        return None
    except OSError as e:
        common.refuse(f"half a merge cannot be taken back: {e.filename}: {e.strerror}", "end what holds it if you started it, else tell the owner", 3)


def _line(words: list[tuple[str, Path]]) -> str:
    """It ends with commands to be pasted, in PowerShell as in sh."""
    main = long(common.main_checkout())
    both = [(plain(main / name) if (main / name).is_file() else "/dev/null", plain(kept)) for name, kept in words]
    git = "git -c core.longpaths=true" if os.name == "nt" and max(len(x) for two in both for x in two) > 240 else "git"
    return (f"what the owner saved in {shared.names(x for x, _ in words)} while a merge was at work there is kept in a "
            "second file, which only the owner deletes, once they have what they need. Both: " +
            "; ".join(f'{git} diff --no-index -- "{a}" "{b}"' for a, b in both))


def _his(one: Path, name: str) -> list[tuple[str, Path]]:
    """Back to its place, but never over what he has saved there since, nor through a link of his: it is kept then."""
    moved, path = one / "was" / name, long(common.main_checkout()) / name
    with contextlib.suppress(OSError):
        if os.path.samestat(os.lstat(moved), os.lstat(path)):  # killed between the two steps of `_put`
            moved.unlink()
            return []
    with contextlib.suppress(OSError):
        if not blocked(name):
            path.parent.mkdir(parents=True, exist_ok=True)
            it = os.lstat(moved)
            _put(moved, path)
            if not blocked(name) or not os.path.samestat(it, os.lstat(path)):
                return []
            os.rename(path, moved)  # it went through a link that came in that moment
    return [_keep(one.parent, moved, name)]


def _keep(half: Path, moved: Path, name: str) -> tuple[str, Path]:
    here = _free(half / "kept")
    here.mkdir(parents=True)
    (here / "name").write_bytes(name.encode("utf-8", "surrogateescape"))
    end = Path(name).suffix
    kept = here / f"file{end if re.fullmatch('[.][A-Za-z0-9]{1,10}', end) else ''}"
    os.rename(moved, kept)
    return name, kept


def _kept(here: Path) -> list[tuple[str, Path]]:
    """[(name, his words)]. Where he has taken the file the kit's note goes, and the folder when nothing else is in it."""
    found = []
    for one in sorted(x for x in (here / "kept").iterdir() if not no_folder(x)) if (here / "kept").exists() else ():
        if file := next((x for x in one.iterdir() if x.name.startswith("file")), None):
            note = one / "name"
            found.append((note.read_bytes().decode("utf-8", "surrogateescape") if note.is_file() else file.name, file))
        else:
            with contextlib.suppress(OSError):
                (one / "name").unlink(missing_ok=True)
                one.rmdir()
    return found


def _free(here: Path) -> Path:
    return next(here / str(n) for n in itertools.count(1) if not (here / str(n)).exists())


def _put(moved: Path, path: Path) -> None:
    """A move that fails when there is something at `path`. A rename does so on Windows alone."""
    if os.name == "nt" or not moved.is_symlink() and moved.is_dir():
        os.rename(moved, path)
        return
    os.symlink(os.readlink(moved), path) if moved.is_symlink() else os.link(moved, path)
    moved.unlink()


def _begins(path: Path, whole: Path) -> bool:
    if path.is_symlink() or whole.is_symlink():
        return path.is_symlink() and whole.is_symlink() and os.readlink(path) == os.readlink(whole)
    return path.is_file() and whole.is_file() and whole.read_bytes().startswith(path.read_bytes())


def _known(moved: Path, whole: Path) -> bool:
    """One that cannot be read is his as well: it goes back, or is kept, and stops no merge for good."""
    try:
        return _begins(moved, whole)
    except OSError:
        return False


def _half(one: Path, name: str, sha: str) -> bool:
    try:
        return _begins(long(common.main_checkout()) / name, one / "new" / name) or _same(one, name, sha)
    except FileNotFoundError:
        return False
    except OSError:  # it cannot be read: `aside` says so, or gets hold of it
        return True


def _same(one: Path, name: str, sha: str) -> bool:
    """The same file for git, though not byte for byte. What was compared is the measure from here on."""
    path, copy = long(common.main_checkout()) / name, one / "copy"
    if path.is_symlink() or not path.is_file():
        return False
    copy.write_bytes(path.read_bytes())
    if shared.git("hash-object", f"--path={name}", plain(copy)).stdout.strip() != sha:
        return False
    (one / "new" / name).parent.mkdir(parents=True, exist_ok=True)
    os.replace(copy, one / "new" / name)
    return True


def _files(top: Path) -> list[Path]:
    """Every file below, and every link. Not what is behind one: before Python 3.12 `os.walk` goes into a junction."""
    found = []
    for at, dirs, files in os.walk(top):
        links = [x for x in dirs if shared.is_link(os.path.join(at, x))]
        dirs[:] = [x for x in dirs if x not in links]
        found += [Path(at, x) for x in (*files, *links)]
    return sorted(found)


def _parts(names):
    """The names in as many lists as command lines need."""
    part, size = [], 0
    for name in names:
        if part and size > ARGS:
            yield part
            part, size = [], 0
        part.append(name)
        size += len(name) + 16
    if part:
        yield part
