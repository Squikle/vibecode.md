"""The one step of `kit merge` that touches the main checkout: a finished merge commit lands there whole or not at all.

git writes the files first, then its index, then moves `main`. Killed on the way, or stopped by a file that another
program holds open, it leaves the first without the last. So the commit stands under `REF` from before git begins until
the batch's record is written: `settle` finds it there, and either `main` holds it, or git's half work is taken back.
A file that is neither the old one, nor the new one or its first part, is the owner's and stays as it is; `half.py`
takes the others out without a write over what he saves meanwhile.

A killed git leaves its lock files as well, and each later one stops at them. Only those go that this merge's git surely
made (`_left`, `_ref_locks`): his own git may hold one where nobody sees it, in a container or in WSL, and without its lock
his commit lands with an old index. An empty one has nothing of his in it: beside `REF` it goes after ten minutes. For what
is left there is `kit drop --lock`. `gits.past` waits for the gits that can be seen, and nothing of a cut-off merge is
touched before its git has ended."""
import contextlib
import os
import re
import shutil
import tempfile
from pathlib import Path

import common
from branch import gits, half, records, shared

REF = "refs/kit/merging"
MAIN = "refs/heads/main"
LANDS = "landing.json"  # in the job's record from before `main` moves: whose commit that is, for the commit itself does not say it
LAND_S = 600  # seconds for git to write the files of one merge
OPEN = {"MERGE_HEAD": "merge", "CHERRY_PICK_HEAD": "cherry-pick", "REVERT_HEAD": "revert", "rebase-merge": "rebase",
        "rebase-apply": "rebase"}
ENDS = {"rebase-apply/applying": "am", **OPEN}  # git switches no branch while one of these is open
HOLDS = {"rebase-merge/head-name": MAIN, "rebase-apply/head-name": MAIN, "BISECT_START": "main"}  # `main`, for its end


def busy() -> str:
    """Why nothing at all may land in the main checkout now."""
    main = common.main_checkout()
    if what := next((what for path, what in zip(_inside(*OPEN), OPEN.values()) if path.exists()), None):
        return f"a {what} is open in {main}"
    if held := _held():
        return held
    clash = {x.split("\t", 1)[1] for x in shared.told("ls-files", "-u", "-z", cwd=main).split("\0") if x}
    return f"files in conflict in {main}: {shared.names(sorted(clash))}" if clash else ""


def _held() -> str:
    held = [x for x in _locks(MAIN) if x.exists()]
    return f"git is at work in {common.main_checkout()}, or was killed there. {gits.way(held)}" if held else ""


def in_the_way(new: str) -> list[str]:
    """The files that landing `new` writes, and that stand in the main checkout with something of his: changed, staged,
    or not in git. An ignored file is one of them, and so is a link on the way to the file."""
    main, writes = common.main_checkout(), _changed(MAIN, new)
    out = [x for x in shared.dirty(main, "--no-renames") if x in writes]
    main = half.long(main)
    gone = {x.casefold() for x, code in writes.items() if code == "D"}  # `Readme` goes, `README` comes: one file
    for name, code in writes.items():
        path = main / name
        above = (x.as_posix() for x in reversed(list(Path(name).parents)[:-1]) if half.no_folder(main / x))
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
    common.refuse_planted(new)
    if files := in_the_way(new):
        main = common.main_checkout()
        shared.refuse_open(main, files, f"open edits in {main}, in what this merge writes", "commit them there, or move them away", 3)


def elsewhere() -> str:
    """What the main checkout stands at when he has switched it: git moves whatever is checked out there."""
    ref = shared.git("symbolic-ref", "-q", "HEAD", cwd=_place()).stdout.strip()
    return "" if ref == MAIN else ref.removeprefix("refs/heads/") or "a detached HEAD"


def refuse_elsewhere() -> None:
    if where := elsewhere():
        common.refuse(f"{_place()} stands at {where}: {_way_back()}", "then run this again", 3)


def _place() -> Path:
    """The main checkout. While `main` is checked out nowhere: the worktree in the middle of a rebase or a bisect of it,
    as git gives it to no other one, else the main tree."""
    try:
        return common.main_checkout()
    except common.Refused:
        tree = common.main_tree()
        if not shared.sha(MAIN, tree):  # there is no such branch: that refusal has a way out of its own
            raise
        own = tree / shared.told("rev-parse", "--git-common-dir", cwd=tree).strip()
        for at in own.glob("worktrees/*"):
            if any((common.read(at / name) or "").strip() == held for name, held in HOLDS.items()):
                return (at / (at / "gitdir").read_text("utf-8").strip()).resolve().parent
        return tree


def _way_back() -> str:
    """To `main` in that place, by what git lets through there: lines to be pasted, in PowerShell as in sh."""
    place = _place()
    there = f'git -C "{place.as_posix()}"'
    is_open = (what for path, what in zip(_inside(*ENDS, tree=place), ENDS.values()) if path.exists())
    if what := next(is_open, None):
        # not `--abort`: it drops what he has resolved
        return f"end the {what} ({there} {what} --continue, once it is resolved), then {_leave(place)}"
    with contextlib.suppress(common.Refused):  # past the cache: that answer is from before he switched
        return f"main is checked out in {common._on_main.__wrapped__(common.main_tree())} now"
    if f"branch {MAIN}" in shared.told("worktree", "list", "--porcelain", cwd=place).splitlines():  # its folder is gone
        return f"{there} worktree prune; {_leave(place)}"
    return _leave(place)


def _leave(place: Path) -> str:
    """`switch main`. From a detached HEAD a branch first: he may commit there also after he has read this. A rebase of a
    branch goes back to that one by itself."""
    there, named = f'git -C "{place.as_posix()}"', _inside("rebase-merge/head-name", "rebase-apply/head-name", tree=place)
    new = None if any((common.read(x) or "").startswith("refs/heads/") for x in named) else common.unnamed(place)
    return f"{there} switch -c {new}, then " * bool(new) + f"{there} switch main"


def land(new: str) -> bool:
    """Did it land? No: `main` has moved, compose again. Whatever else stops git is a refusal, and the main checkout is
    as it was."""
    main = common.main_checkout()
    _ref(REF, new)
    if elsewhere():
        forget()
        refuse_elsewhere()
    done = shared.git("merge", "--ff-only", "--no-overwrite-ignore", "--no-squash", "--no-autostash", "--no-stat", "-q",
                      new, cwd=main, env={**os.environ, "VIBECODE_MAIN": "1"}, wait=LAND_S)
    # One that ended by itself has freed its own locks: it says why, and its code is not that of the time limit or a signal
    ended = 0 <= done.returncode != 124 and re.search(r"(?m)^(fatal|error): |\.lock'", done.stderr)
    if done.returncode and not ended:  # it may have been killed, also after `main` moved
        _past(new)
    if shared.in_main(new):  # not is: a commit of his may stand on it already
        return True
    if (where := elsewhere()) and shared.within(new, "HEAD"):  # he switched between the question and git
        forget()
        before, there = shared.sha("HEAD@{1}") or _base(new), f'git -C "{main.as_posix()}"'
        new_one = common.unnamed(main)  # not `reset`: with the old value git refuses once he has a commit on it
        back = f'{_leave(main)}, then {there} update-ref ' + (
            f'-d "refs/heads/{new_one}" {new[:12]}' if new_one else f'"refs/heads/{where}" {before[:12]} {new[:12]}')
        common.refuse(f"{where} got this merge, main did not: {main} was switched to it in that very moment. To take it "
                      f"back: {back}", "then run this again", 3)
    some = _take_back(new)
    forget()
    if not shared.within(MAIN, new):
        return False
    refuse_edits(new)
    if (held := _held()) or ".lock'" in done.stderr:
        common.refuse(held or f"git is at work in {main}, or was a moment ago", "end it there", 3)
    common.refuse(f"git did not take the merge into {main}: {shared.said(done)}", "see git's message",
                  3 if some or busy() else 1)  # some: it could not write a file that is open


def settle() -> str | None:
    """What a killed merge left. Its commit, when `main` holds it: the record is still to be written, then `forget`."""
    half.look()
    new = shared.sha(REF)
    if _past(new):
        new = shared.sha(REF)
    if not new:
        return None
    if shared.in_main(new):
        return new
    if held := _held():  # not of this merge: what it left half waits until that git is through
        common.refuse(held, "end it there", 3)
    _take_back(new)
    forget()
    return None


def refuse_drop(batch: str) -> None:
    """Under `lock("merge")`: a merge of it that was killed is in `main` with no record yet, or its git still lives and may
    bring it there. A dead one stops no drop: the next merge takes back what it left."""
    if not (new := shared.sha(REF)) or (records.whole(shared.folder(batch) / LANDS, "landing") or {}).get("merge") != new:
        return
    gits.past(list, _marks(new), common.main_checkout())  # first: it may bring it there meanwhile
    if shared.in_main(new):
        common.refuse(f"{batch} is in main, by a merge that was cut off before its record", f"kit merge {batch}")


def tidy() -> None:
    """Past the locks of a git that was killed while it deleted `REF`: they stop the removal of any branch as well."""
    gits.past(_ref_locks, where=common.main_checkout())


def free(own: str, other: str) -> None:
    """Past the lock at `own`, a ref that only the kit writes, and past an old one at `other`, that any git may hold."""
    at = half.shares()
    gits.past(lambda: [at / f"{own}.lock"], where=common.main_checkout(), others=[at / f"{other}.lock"])


def forget() -> None:
    _ref("-d", REF)


def _ref(*args: str) -> None:
    done = shared.git("update-ref", *args)
    if done.returncode:  # a lock that came since `settle`, such as of a `git gc`: the next call gets past it, or names it
        held = [x for x in _locks(REF) if x.exists()]
        common.refuse(f"git update-ref {REF}: {done.stderr.strip().splitlines()[0] if done.stderr.strip() else shared.said(done)}"
                      + (f". {gits.way(held)}" if held else ""), "see git's message",
                      3 if held or ".lock'" in done.stderr else 1)


def _past(new: str | None) -> bool:
    """Past the git of a cut-off merge, and only then past the locks that it left: to look at its files stops its writing."""
    main = common.main_checkout()
    waited = bool(new) and gits.past(list, _marks(new), main)
    empty = [x for x in _locks(MAIN) if (file := gits.which(x)) and not file[2]] if new else []
    return gits.past(lambda: (_left(new) if new else []) + _ref_locks(), where=main, others=empty) or waited


def _left(new: str) -> list[Path]:
    """The locks of the checkout that the git of this merge made. That of a ref holds what is to stand there: `new` in `main`
    is the merge's, and git holds `HEAD` with it. The old place is written by others too, but no work hangs on that one."""
    index, old_place, head, tip = _locks(MAIN)
    out = [index] if index.exists() and _own_index(index, new) else []
    if (text := (common.read(old_place) or "").strip()) and text == _base(new):
        out.append(old_place)
    return out + [head, tip] * ((common.read(tip) or "").strip() == new)


def _base(new: str) -> str:
    """Where `main` stood before `new`. Not `new^1` as long as it stands there: the server's `main` brings many commits at once."""
    before = shared.told("merge-base", MAIN, new).strip()
    return before if before != new else shared.sha(f"{new}^1")


def _own_index(lock: Path, new: str) -> bool:
    """Is `index.lock` of this merge? Its git takes it before the first file and frees it with the new index. So its files are
    begun and the index is the old one. A whole index in the lock is the old one with the merge's files and nothing else, or
    it is another git's, as that of a commit whose message is still open. One that changes no file, as after a squash of the
    server's, proves nothing."""
    main, before = common.main_checkout(), _base(new)
    was, want, names, now = _tree(before), _tree(new), _changed(before, new), _index(main)
    if not names or any(now.get(x) == want.get(x) for x in names):
        return False
    with contextlib.suppress(common.Refused, FileNotFoundError):  # cut short: git cannot read it
        if lock.stat().st_size:
            return _index(main, lock) == {x: y for x, y in {**now, **{x: want.get(x) for x in names}}.items() if y}
    one, begun = _begun(new, was, want, names)
    shutil.rmtree(one, ignore_errors=True)
    return bool(begun or _gone(names, was))


def _marks(new: str) -> tuple[str, str]:
    """How the lines of its own gits end, in `land`. Not `REF` alone: every project with this kit has one. Nor the commit alone:
    he may look at it."""
    return f"-q {new}", f"{REF} {new}"


def _ref_locks() -> list[Path]:
    """Only the kit writes `REF`. git takes the lock of all refs after that one, and only to delete: the lock is empty then."""
    *every, own = _locks(REF)
    with contextlib.suppress(FileNotFoundError):
        if (at := own.stat()).st_size == 0 and every[-1].stat().st_mtime_ns >= at.st_mtime_ns:
            return [*every, own]
    return [own] if own.exists() else []


def _locks(ref: str) -> list[Path]:
    """The lock files that git holds while it moves `REF`, or `MAIN` with the files. By no git call, as each merge asks."""
    own, shares = half.own_git(), half.shares()
    if ref == REF:
        return [shares / x for x in ("packed-refs.new", "packed-refs.lock", f"{REF}.lock")]
    return [*(own / x for x in ("index.lock", "ORIG_HEAD.lock", "HEAD.lock")), shares / f"{MAIN}.lock"]


def _take_back(new: str) -> bool:
    """Was there anything to take back? With another branch checked out nothing is touched, and `REF` stays."""
    refuse_elsewhere()
    main, tip = common.main_checkout(), shared.sha(MAIN)
    want, was, have = _tree(new), _tree(tip), _index(main)
    names = [x for x in _changed(_base(new), new) if have.get(x) in (was.get(x), want.get(x))]
    staged = [x for x in names if have.get(x) == want.get(x) != was.get(x)]
    one, ours = _begun(new, was, want, names)
    refuse_elsewhere()  # reading all that takes a moment
    if staged:
        _reset(staged)
    words, stuck = half.aside(one, ours, {x for x in ours if x not in was})
    lost = _gone(names, was)
    stuck = half.restore(lost, was) or stuck
    if words:
        if not stuck:
            forget()
        half.tell(words)
    if stuck:
        raise stuck
    return bool(staged or ours or lost)


def _begun(new: str, was: dict, want: dict, names) -> tuple[Path, list[str]]:
    """`half.begun` of those that git may have written."""
    main = common.main_checkout()
    odd, top = set(shared.unsaved(main, shared.sha(MAIN))), half.long(main)
    return half.begun(new, {x: want[x][1] for x in names if x in want and (x not in was or x in odd)
                            and os.path.lexists(top / x) and not half.blocked(x)})


def _gone(names, was: dict) -> list[str]:
    top = half.long(common.main_checkout())
    return [x for x in names if x in was and not os.path.lexists(top / x) and not half.blocked(x)]


def _reset(names: list[str]) -> None:
    """`git reset` of these files alone. By a list in a file: a command line ends at 32,767 signs."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as own:
        rows = Path(own) / "names"
        rows.write_bytes("\0".join(names).encode("utf-8", "surrogateescape"))
        main = common.main_checkout()
        done = shared.git("--literal-pathspecs", "reset", "-q", f"--pathspec-from-file={rows}", "--pathspec-file-nul",
                          cwd=main, wait=LAND_S)
    if done.returncode:
        common.refuse(f"{main} holds half a merge that git cannot take back: {shared.said(done)}",
                      "close what holds those files", 3)


def _inside(*names: str, tree: Path | None = None) -> list[Path]:
    """Files of git's own for the main checkout, or for `tree`."""
    main = tree or common.main_checkout()
    asked = (x for name in names for x in ("--git-path", name))
    return [main / x for x in shared.told("rev-parse", *asked, cwd=main).splitlines()]


def _changed(old: str, new: str) -> dict[str, str]:
    """{file: A, M, D or T}. By the plumbing, which no setting of his changes."""
    rows = shared.told("diff-tree", "-r", "-z", "--no-renames", "--name-status", old, new).split("\0")
    return dict(zip(rows[1::2], rows[0::2]))


def _tree(commit: str) -> dict[str, tuple[str, str]]:
    """{file: (mode, sha)}"""
    rows = (x.split("\t", 1) for x in shared.told("ls-tree", "-r", "-z", commit).split("\0") if x)
    return {name: (what.split()[0], what.split()[2]) for what, name in rows}


def _index(tree: Path, file: Path | None = None) -> dict[str, tuple[str, str]]:
    env = {**os.environ, "GIT_INDEX_FILE": str(file)} if file else None
    rows = (x.split("\t", 1) for x in shared.told("ls-files", "-s", "-z", cwd=tree, env=env).split("\0") if x)
    return {name: tuple(what.split()[:2]) for what, name in rows}
