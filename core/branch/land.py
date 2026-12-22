"""The one step of `kit merge` that touches the main checkout: a finished merge commit lands there whole or not at all.

git writes the files first, then its index, then moves `main`. Killed on the way, or stopped by a file that another
program holds open, it leaves the first without the last. So the commit stands under `REF` from before git begins until
the batch's record is written: `settle` finds it there, and either `main` holds it, or git's half work is taken back.
A file that is neither the old one, nor the new one or its first part, is the owner's and stays as it is."""
import os
import re
import tempfile
import time
from pathlib import Path

import common
from branch import shared

REF = "refs/kit/merging"
MAIN = "refs/heads/main"
LAND_S = 600  # seconds for git to write the files of one merge
OVER_S = 120  # so long a git may go on whose `kit merge` was killed: what it writes is not taken back before
OPEN = {"MERGE_HEAD": "merge", "CHERRY_PICK_HEAD": "cherry-pick", "REVERT_HEAD": "revert", "rebase-merge": "rebase",
        "rebase-apply": "rebase"}


def busy() -> str:
    """Why nothing at all may land in the main checkout now."""
    main = common.main_checkout()
    *found, lock = _inside(*OPEN, "index.lock")
    if what := next((what for path, what in zip(found, OPEN.values()) if path.exists()), None):
        return f"a {what} is open in {main}"
    if lock.exists():
        return f"git is at work in {main}, or was killed there: {lock}"
    clash = {x.split("\t", 1)[1] for x in shared.told("ls-files", "-u", "-z", cwd=main).split("\0") if x}
    return f"files in conflict in {main}: {shared.names(sorted(clash))}" if clash else ""


def in_the_way(new: str) -> list[str]:
    """The files that landing `new` writes, and that stand in the main checkout with something of his: changed, staged,
    or not in git. An ignored file is one of them, and so is a link on the way to the file."""
    main, writes = common.main_checkout(), _changed(MAIN, new)
    out = [x for x in shared.dirty(main, "--no-renames") if x in writes]
    gone = {x.casefold() for x, code in writes.items() if code == "D"}  # `Readme` goes, `README` comes: one file
    for name, code in writes.items():
        path = main / name
        above = (x.as_posix() for x in reversed(list(Path(name).parents)[:-1]) if _no_folder(main / x))
        if (first := next(above, None)) and first not in writes:
            out.append(first)
        elif code == "A" and name.casefold() not in gone and os.path.lexists(path):
            if shared.is_link(path) or not path.is_dir():
                out.append(name)
            else:  # files of the branch may move out of that folder, others stay in it
                inside = (Path(at, x).relative_to(main).as_posix() for at, _, some in os.walk(path) for x in some)
                out += [x for x in inside if x not in writes]
    return sorted(set(out))


def refuse_edits(new: str) -> None:
    if files := in_the_way(new):
        common.refuse(f"open edits in {common.main_checkout()}, in what this merge writes: {shared.names(files)}",
                      "commit them there, or move them away", 3)


def elsewhere() -> str:
    """What the main checkout stands at when he has switched it: git moves whatever is checked out there."""
    ref = shared.git("symbolic-ref", "-q", "HEAD", cwd=common.main_checkout()).stdout.strip()
    return "" if ref == MAIN else ref.removeprefix("refs/heads/") or "a detached HEAD"


def refuse_elsewhere() -> None:
    if where := elsewhere():
        common.refuse(f"{common.main_checkout()} stands at {where}: git switch main there", "then run this again", 3)


def land(new: str) -> bool:
    """Did it land? No: `main` has moved, compose again. Whatever else stops git is a refusal, and the main checkout is
    as it was."""
    main = common.main_checkout()
    shared.told("update-ref", REF, new)
    if elsewhere():
        forget()
        refuse_elsewhere()
    done = shared.git("merge", "--ff-only", "--no-overwrite-ignore", "--no-squash", "--no-autostash", "--no-stat", "-q",
                      new, cwd=main, env={**os.environ, "VIBECODE_MAIN": "1"}, wait=LAND_S)
    if shared.in_main(new):  # not is: a commit of his may stand on it already
        return True
    if (where := elsewhere()) and shared.within(new, "HEAD"):  # he switched between the question and git
        forget()
        before = shared.sha("HEAD@{1}") or shared.sha(f"{new}^1")
        common.refuse(f"{where} got this merge, main did not: {main} was switched to it in that very moment. There, "
                      f"git reset --keep {before[:12]} takes it back; then git switch main", "then run this again", 3)
    half = _take_back(new)
    forget()
    if shared.sha(MAIN) != shared.sha(f"{new}^1"):
        return False
    refuse_edits(new)
    common.refuse(f"git did not take the merge into {main}: {shared.said(done)}", "see git's message",
                  3 if half or busy() else 1)  # half: it could not write a file, such as one that is open


def settle() -> str | None:
    """What a killed merge left. Its commit, when `main` holds it: the record is still to be written, then `forget`."""
    new = shared.sha(REF)
    if new and not shared.in_main(new):
        if 0 <= time.time() - int(shared.told("log", "-1", "--format=%ct", new)) < OVER_S:
            common.refuse(f"a merge into {common.main_checkout()} was cut off, and its git may still finish it",
                          "try again in 2 minutes", 3)
        _take_back(new)
        forget()
        return None
    return new


def unrecorded() -> str | None:
    """The batch of a merge that `main` holds and no record tells of yet. Under `lock("merge")`: of a killed one."""
    new = shared.sha(REF)
    return batch_of(new) if new and shared.in_main(new) else None


def batch_of(commit: str) -> str | None:
    found = re.search(r"(?m)^Kit-Batch: (.+)$", shared.told("log", "-1", "--format=%B", commit))
    return found and found[1]


def forget() -> None:
    shared.told("update-ref", "-d", REF)


def _take_back(new: str) -> bool:
    """Was there anything to take back? With another branch checked out nothing is touched, and `REF` stays."""
    refuse_elsewhere()
    main, tip = common.main_checkout(), shared.sha(MAIN)
    lock, = _inside("index.lock")
    if lock.exists():
        # A killed git leaves it empty. One that holds something may be of a commit whose message he still writes.
        if lock.stat().st_size or time.time() - lock.stat().st_mtime < OVER_S:
            common.refuse(f"git is at work in {main}, or was killed there: {lock}",
                          "remove that file if no git runs", 3)
        _do(lock.unlink)
    names = list(_changed(f"{new}^1", new))
    want, was, have = _tree(new), _tree(tip), _index(main)
    staged = [x for x in names if have.get(x) == want.get(x) != was.get(x)]
    odd_new, odd_old = (set(shared.unsaved(main, x)) for x in (new, tip))
    ours, lost = [], []
    for name in names:
        path = main / name
        if have.get(name) not in (was.get(name), want.get(name)):
            continue
        if not os.path.lexists(path):
            lost += [name] * (name in was)
        elif (path.is_symlink() or path.is_file()) and name in want and (name not in was or name in odd_old) \
                and (name not in odd_new or _begun(path, new, name)):
            ours.append(name)
    refuse_elsewhere()  # reading all that takes a moment
    if staged:
        _files("reset", staged)
    for name in (x for x in ours if x not in was):
        _do((main / name).unlink)
        for folder in (main / name).parents:
            if folder == main or any(folder.iterdir()):
                break
            _do(folder.rmdir)
    if back := [x for x in (*lost, *ours) if x in was and not (main / x).is_dir()]:
        _files("checkout", back)
    return bool(staged or ours or lost)


def _begun(path: Path, new: str, name: str) -> bool:
    """git was killed while it wrote this file: what is there is the start of the new one, and nothing else."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as own:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(own) / "index")}
        shared.told("read-tree", new, env=env)
        shared.told("checkout-index", f"--prefix={own}/new/", "--", name, env=env)
        whole = Path(own, "new", name)
        return path.is_file() and whole.is_file() and whole.read_bytes().startswith(path.read_bytes())


def _files(verb: str, names: list[str]) -> None:
    """`git reset` or `git checkout` of these files alone. By a list in a file: a command line ends at 32,767 signs."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as own:
        rows = Path(own) / "names"
        rows.write_bytes("\0".join(names).encode("utf-8", "surrogateescape"))
        main = common.main_checkout()
        done = shared.git("--literal-pathspecs", verb, "-q", f"--pathspec-from-file={rows}", "--pathspec-file-nul",
                          cwd=main, wait=LAND_S)
    if done.returncode:
        common.refuse(f"{main} holds half a merge that git cannot take back: {shared.said(done)}",
                      "close what holds those files", 3)


def _do(act) -> None:
    try:
        act()
    except FileNotFoundError:
        pass
    except OSError as e:
        common.refuse(f"half a merge cannot be taken back: {e.filename}: {e.strerror}", "close what holds it", 3)


def _inside(*names: str) -> list[Path]:
    """Files of git's own for the main checkout."""
    main = common.main_checkout()
    asked = (x for name in names for x in ("--git-path", name))
    return [main / x for x in shared.told("rev-parse", *asked, cwd=main).splitlines()]


def _no_folder(path: Path) -> bool:
    return os.path.lexists(path) and (shared.is_link(path) or not path.is_dir())


def _changed(old: str, new: str) -> dict[str, str]:
    """{file: A, M, D or T}. By the plumbing, which no setting of his changes."""
    rows = shared.told("diff-tree", "-r", "-z", "--no-renames", "--name-status", old, new).split("\0")
    return dict(zip(rows[1::2], rows[0::2]))


def _tree(commit: str) -> dict[str, tuple[str, str]]:
    """{file: (mode, sha)}"""
    rows = (x.split("\t", 1) for x in shared.told("ls-tree", "-r", "-z", commit).split("\0") if x)
    return {name: (what.split()[0], what.split()[2]) for what, name in rows}


def _index(tree: Path) -> dict[str, tuple[str, str]]:
    rows = (x.split("\t", 1) for x in shared.told("ls-files", "-s", "-z", cwd=tree).split("\0") if x)
    return {name: tuple(what.split()[:2]) for what, name in rows}
