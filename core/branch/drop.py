"""`kit drop`: the end of a batch. Its lane goes, its merged branch, its sessions; `closed.json` comes last.

`git worktree remove` walks through a junction and empties the shared folder behind it, with exit 0. So every link goes
first, listed or not, and with one left nothing else is touched.

No work gets lost from sight: files not committed, a repository inside the lane, and commits that neither `main` nor
the batch's branch holds, stop the removal. What an earlier try left is looked at again. The branch goes only when
`main` holds it; one that stays is listed by `kit batch` until it is merged."""
import contextlib
import os
import shutil
import sys
import time
from pathlib import Path

import common
from branch import land, shared

PROBE = ".busy-probe"
BEGUN = "kit-drop"  # in the lane's own part of `.git`: git has begun to remove it
ROLES = ("builder", "reviewer")


def drop(a) -> int:
    if shared.need(a.id)["tree"]:
        _drop(a)
        with contextlib.suppress(common.Held), common.lock("start", 5):  # held: the next start or drop does it
            shared.keep_out()
    else:
        with common.lock("start", 60):  # else its start may come in between, and nobody removes that lane
            _drop(a)
            shared.keep_out()
    shared.tick()
    return 0


def _drop(a) -> None:
    with common.lock(f"drop-{a.id}"):
        b = shared.need(a.id)
        if b["merged"] or b["closed"]:
            return _end(a, b)
        with common.lock("merge"):  # it may be on its way into `main`. `kit merge` itself takes none of a drop's locks
            b = shared.need(a.id)
            if not b["merged"] and land.unrecorded() == a.id:
                common.refuse(f"{a.id} is in main, by a merge that was cut off before its record", f"kit merge {a.id}")
            _end(a, b)


def _end(a, b: dict) -> None:
    old, tree = b["closed"], Path(b["tree"]) if b["tree"] else None
    if not old:
        _allowed(a, b)
        if not tree and _registered(shared.lane(a.id)):  # of a start that was killed
            tree = shared.lane(a.id)
    left = why = None
    if tree and (not old or old["left"]):
        if why := _remove(tree, b["branch"], (b["merged"] or {}).get("head"), bool(b["merged"] or old), a.with_hidden):
            left = tree.as_posix()
    merged = bool(b["merged"]) if not old else old["as"] == "merged"
    tip = shared.sha(f"refs/heads/{b['branch']}")
    if (merged or old) and not left and tip and shared.in_main(tip):  # `-d` would ask its upstream
        shared.git("branch", "-D", b["branch"])
    if not old:
        _close_sessions(a.id)
    if not old or old["left"] != left:
        # read anew: its `after_merge` may have ended meanwhile
        landed = b["merged"] and (common.read(shared.folder(a.id) / "merged.json") or b["merged"])
        common.write(shared.folder(a.id) / "closed.json", {
            "id": a.id, "as": "merged" if merged else "dropped", "why": old["why"] if old else a.keep_branch,
            "left": left, "at": old["at"] if old else shared.now(),
            "batch": b["batch"], "merged": landed})  # so that a look at a closed batch reads this file alone
    print(f"DROPPED {a.id}")
    if left:
        print(f"kit: {left} stays: {why}; kit drop {a.id} tries again", file=sys.stderr)


def _allowed(a, b: dict) -> None:
    way = f'kit drop {a.id} --keep-branch "<why>"'
    if not b["merged"] and not a.keep_branch:
        common.refuse(f"{a.id} is not merged", f"kit merge {a.id}, or {way}")
    tip = shared.sha(f"refs/heads/{b['branch']}")
    if b["merged"] and not a.keep_branch and tip and not shared.in_main(tip):
        common.refuse(f"{b['branch']} has commits that main does not", way)
    if not tip and not b["merged"] and b["head"] and shared.sha(b["head"]):
        if not shared.in_main(b["head"]):
            common.refuse(f"the branch {b['branch']} is gone, and main lacks its commit {b['head'][:12]}",
                          f"git branch {b['branch']} {b['head']}")
    if b["head"] and common.locked(f"check-{a.id}-{b['head'][:8]}"):
        common.refuse(f"the gate of {a.id} runs", f"kit gate cancel {b['head'][:12]}, or wait for its end", 3)


def _remove(tree: Path, branch: str, merged: str | None, may_stay: bool, yes: bool) -> str:
    """"": gone. Else why it stays, when it `may_stay`. Anything unsaved is a refusal."""
    probe = tree.with_name(tree.name + PROBE)
    if probe.exists() and not tree.exists():  # a run killed between the two renames
        _rename(probe, tree)
    known = _registered(tree)
    if not tree.exists():
        if known:
            shared.git("worktree", "remove", tree)
        return ""
    whole = known and (tree / ".git").exists()
    begun = tree / shared.told("rev-parse", "--git-path", BEGUN, cwd=tree).strip() if whole else None
    if whole:
        _saved(tree, branch, yes, begun.exists())
    else:
        _rest(tree, branch, merged, yes)
    why = _busy(tree, probe) or _unlink(tree, whole)
    if not why and whole and not begun.exists():  # else files are missing, and git would refuse
        begun.touch()
        done = shared.git("worktree", "remove", tree)
        why = shared.said(done) if done.returncode else ""
        if why and _registered(tree):  # git has not begun, such as with a locked lane
            begun.unlink(missing_ok=True)
    if not why and tree.exists():  # no link is in it
        _rest(tree, branch, merged, yes)  # as close to its end as can be
        shutil.rmtree(tree, ignore_errors=True)
        why = "a file in it is open" if tree.exists() else ""
        if known and not why:
            shared.git("worktree", "remove", tree)  # git's own record of it
    if why and not may_stay:
        common.refuse(f"{tree} stays: {why}", "end what runs in it, then run this again")
    return why


def _saved(tree: Path, branch: str, yes: bool, begun: bool) -> None:
    """`begun`: a removal was killed, or stopped at an open file. What is missing went with it."""
    head = shared.sha("HEAD", tree)
    if not head:
        common.refuse(f"{tree} stands at no commit", f"git branch {branch} <the commit it stood at>")
    if files := shared.unsaved(tree, head) if begun else shared.dirty(tree):
        common.refuse(f"{tree} holds work that is not committed: {shared.names(files)}",
                      "commit it or remove it by hand")
    if not shared.in_main(head) \
            and shared.git("merge-base", "--is-ancestor", head, f"refs/heads/{branch}").returncode:
        common.refuse(f"{tree} stands at {head[:12]}, which neither main nor {branch} holds",
                      f"there, git switch {branch} and git merge {head[:12]}")
    _seen(tree, head, yes)


def _seen(tree: Path, commit: str, yes: bool) -> None:
    """`kit ready` does not name these files, so here is the first he hears of them."""
    if files := not yes and shared.hidden(tree, commit):
        common.refuse(f"{tree} holds files that only a personal ignore list hides: {shared.names(files)}",
                      "save what you need; --with-hidden lets the rest go")


def _rest(tree: Path, branch: str, merged: str | None, yes: bool) -> None:
    """A folder without its lane, as a removal leaves it that was killed or met an open file. Each file in it must stand
    just so in the batch's commit."""
    commit = shared.sha(f"refs/heads/{branch}") or merged
    if (tree / ".git").exists() and not _registered(tree) \
            and shared.git("rev-parse", "--git-dir", cwd=tree).returncode != 128:
        common.refuse(f"{tree} is a repository of its own", "move it away, then run this again")
    files = shared.unsaved(tree, commit) if commit else [x for _, _, some in os.walk(tree) for x in some]
    if files:
        common.refuse(f"git does not know {tree} any more, and {(commit or 'no commit')[:12]} does not hold what is in "
                      f"it: {shared.names(files)}", "save what you need, remove those by hand, then run this again")
    if commit:
        _seen(tree, commit, yes)


def _registered(tree: Path) -> bool:
    rows = shared.told("worktree", "list", "--porcelain", "-z").split("\0")
    return any(Path(x[9:]).resolve() == tree.resolve() for x in rows if x.startswith("worktree "))


def _busy(tree: Path, probe: Path) -> str:
    """Windows moves no folder a process stands in or has a file open in; no command line would show it. Elsewhere such
    a folder can go."""
    if os.name != "nt":
        return ""
    try:
        os.rename(tree, probe)
    except OSError as e:
        return f"in use ({e.strerror})"
    _rename(probe, tree)
    return ""


def _rename(src: Path, dst: Path) -> None:
    end = time.monotonic() + 10
    while True:
        try:
            return os.rename(src, dst)
        except OSError as e:
            if time.monotonic() > end:
                common.refuse(f"{src} cannot be named {dst.name} again ({e.strerror})",
                              "rename it by hand; nothing is lost")
            time.sleep(0.1)


def _unlink(tree: Path, whole: bool) -> str:
    """Takes out each link alone, never what it points at. A symlink that is a file of the branch stays: git takes it
    out itself, and without it the lane would look changed. A repository in the lane may hold the only copy of its
    commits: a refusal, before the first link goes."""
    rows = shared.told("ls-files", "-s", "-z", cwd=tree).split("\0") if whole else []
    own = {os.path.normcase(tree / x.split("\t", 1)[1]) for x in rows if x.startswith("120000 ")}
    try:
        links, inside = walk(tree)
        if inside:
            common.refuse(f"a repository of its own is in the lane: {shared.names(map(str, inside))}",
                          "see that its commits are kept elsewhere, move it away, then run this again")
        for path in links:
            if shared.is_junction(path):
                os.rmdir(path)
            elif os.path.normcase(path) not in own:
                os.unlink(path)
        left = [x for x in walk(tree)[0] if os.path.normcase(x) not in own]
    except OSError as e:  # what an unreadable folder holds is unknown
        return f"{e.filename}: {e.strerror}"
    return f"a link is left in it: {shared.names(map(str, left))}" if left else ""


def walk(tree: Path) -> tuple[list[Path], list[Path]]:
    """(every link in the tree, every repository below its top), no link entered."""
    links, inside, todo = [], [], [tree]
    while todo:
        here, names = todo.pop(), set()
        with os.scandir(here) as rows:
            for row in rows:
                names.add(row.name)
                if shared.is_link(row.path):
                    links.append(Path(row.path))
                elif row.name != ".git" and row.is_dir(follow_symlinks=False):
                    todo.append(row.path)
        if here is not tree and (".git" in names or {"HEAD", "objects", "refs"} <= names):  # the second: a bare one
            inside.append(Path(here))
    return links, inside


def _close_sessions(batch: str) -> None:
    try:
        engine = common.engine()
        for role in ROLES:
            engine.close(engine.session_id(role, batch))
    except Exception as e:  # the coding tool is off: a session in his list stops no batch
        print(f"kit: the sessions of {batch} stay open: {e}", file=sys.stderr)
