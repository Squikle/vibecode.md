"""`kit drop`: the end of a batch. Its lane goes, its merged branch, its sessions; `closed.json` comes last.

`git worktree remove` walks through a junction and empties the shared folder behind it, with exit 0. So every link goes
first, listed or not, and with one left nothing else is touched.

No work gets lost from sight: files not committed, and commits that neither `main` nor the batch's branch holds, stop
the removal. The branch goes only when `main` holds it; one that stays is listed by `kit batch` until it is merged."""
import os
import shutil
import sys
import time
from pathlib import Path

import common
from branch import shared

PROBE = ".busy-probe"
ROLES = ("builder", "reviewer")


def drop(a) -> int:
    b = shared.need(a.id)
    with common.lock(f"drop-{a.id}"):
        old, tree = b["closed"], Path(b["tree"]) if b["tree"] else None
        if not old:
            _allowed(a, b)
        left = None
        if tree and (not old or old["left"]):
            left = _remove(tree, b["branch"], bool(b["merged"] or old), bool(old))
        merged = bool(b["merged"]) if not old else old["as"] == "merged"
        tip = shared.sha(f"refs/heads/{b['branch']}")
        if (merged or old) and not left and tip and shared.in_main(tip):  # `-d` would ask its upstream
            shared.git("branch", "-D", b["branch"])
        if not old:
            _close_sessions(a.id)
        if not old or old["left"] != left:
            common.write(shared.folder(a.id) / "closed.json", {
                "id": a.id, "as": "merged" if merged else "dropped", "why": old["why"] if old else a.keep_branch,
                "left": left, "at": old["at"] if old else shared.now(),
                "batch": b["batch"], "merged": b["merged"]})  # so that a look at a closed batch reads this file alone
    print(f"DROPPED {a.id}")
    if left:
        print(f"kit: {left} is in use and stays; kit drop {a.id} tries again", file=sys.stderr)
    shared.tick()
    return 0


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


def _remove(tree: Path, branch: str, may_stay: bool, again: bool) -> str | None:
    """None: gone. A path: someone is in it, and it `may_stay`. Anything unsaved is a refusal."""
    probe = tree.with_name(tree.name + PROBE)
    if probe.exists() and not tree.exists():  # a run killed between the two renames
        _rename(probe, tree)
    known = _registered(tree)
    if not tree.exists():
        if known:
            shared.git("worktree", "remove", tree)
        return None
    if known:
        if files := shared.dirty(tree):
            common.refuse(f"{tree} holds work that is not committed: {shared.names(files)}",
                          "commit it or remove it by hand")
        head = shared.sha("HEAD", tree)
        if not shared.in_main(head) \
                and shared.git("merge-base", "--is-ancestor", head, f"refs/heads/{branch}").returncode:
            common.refuse(f"{tree} stands at {head[:12]}, which neither main nor {branch} holds",
                          f"there, git switch {branch} and git merge {head[:12]}")
    elif not again and any(files for _, _, files in os.walk(tree)):  # `again`: the rest of a lane that was clean
        common.refuse(f"git does not know {tree}, so nobody can say what in it is saved",
                      "look, then remove it by hand")
    why = _busy(tree, probe) or _unlink(tree)
    if not why and known:
        done = shared.git("worktree", "remove", tree)
        why = shared.said(done) if done.returncode else ""
    if not why and tree.exists():  # git left it, or knew it no more: no link is in it
        shutil.rmtree(tree, ignore_errors=True)
        why = "a file in it is open" if tree.exists() else ""
    if why and not may_stay:
        common.refuse(f"{tree} stays: {why}", "end what runs in it, then run this again")
    return tree.as_posix() if why else None


def _registered(tree: Path) -> bool:
    rows = shared.git("worktree", "list", "--porcelain", "-z").stdout.split("\0")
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


def _unlink(tree: Path) -> str:
    """Takes out each link alone, never what it points at. A symlink that is a file of the branch stays: git takes it
    out itself, and without it the lane would look changed."""
    rows = shared.git("ls-files", "-s", "-z", cwd=tree).stdout.split("\0")
    own = {os.path.normcase(tree / x.split("\t", 1)[1]) for x in rows if x.startswith("120000 ")}
    try:
        for path in _links(tree):
            if shared.is_junction(path):
                os.rmdir(path)
            elif os.path.normcase(path) not in own:
                os.unlink(path)
        left = [x for x in _links(tree) if os.path.normcase(x) not in own]
    except OSError as e:  # what an unreadable folder holds is unknown
        return f"{e.filename}: {e.strerror}"
    return f"a link is left in it: {shared.names(map(str, left))}" if left else ""


def _links(tree: Path) -> list[Path]:
    """Every link in the tree, none entered."""
    out, todo = [], [tree]
    while todo:
        with os.scandir(todo.pop()) as rows:
            for row in rows:
                if shared.is_link(row.path):
                    out.append(Path(row.path))
                elif row.is_dir(follow_symlinks=False):
                    todo.append(row.path)
    return out


def _close_sessions(batch: str) -> None:
    try:
        engine = common.engine()
        for role in ROLES:
            engine.close(engine.session_id(role, batch))
    except Exception as e:  # the coding tool is off: a session in his list stops no batch
        print(f"kit: the sessions of {batch} stay open: {e}", file=sys.stderr)
