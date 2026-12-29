"""`kit drop`: the end of a batch. Its lane goes, its sessions; `closed.json` comes last.

`git worktree remove` walks through a junction and empties the shared folder behind it, with exit 0. So every link goes
first, listed or not, and with one left nothing else is touched.

No work gets lost from sight: files not committed and a repository inside the lane stop the removal. A file that git
ignores stops nothing: `spare.py` keeps those that no tool makes again. What an earlier try left is looked at again. The
batch's own commits hang on no branch, and git would throw them away in time: they are kept below `.work/kit/` (`_bundle`), and
`kit batch` lists those that were not merged. So are those that only the lane's own log names; `kept` in `closed.json` says which."""
import contextlib
import os
import shutil
import sys
import time
from pathlib import Path

import common
from branch import gits, half, land, merge_gate, records, shared, spare, state

PROBE = ".busy-probe"
BEGUN = "kit-drop"  # in the lane's own part of `.git`: git has begun to remove it
ROLES = ("builder", "reviewer")


def drop(a) -> int:
    if [bool(a.id), bool(a.lock), a.dead].count(True) != 1 or (a.go or a.keep) and not a.dead:
        common.refuse("drop takes a batch, or --lock with names, or --dead", "kit drop <id>", 2)
    if a.dead:
        from branch import dead
        return dead.dead(a.go, a.keep)
    if a.lock:
        with common.lock("merge"):
            gits.unlock(a.lock)
        shared.tick()
        return 0
    _over()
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


def _over() -> None:
    """What an older kit kept in the folder of a job, where every agent may delete it, goes to where none may."""
    for old in common.work().glob("*/commits.bundle"):
        with contextlib.suppress(common.Held, OSError), common.lock(f"drop-{old.parent.name}", 0):  # held or open: the next drop does it
            new = _kept(old.parent.name)
            if state.of(old.parent.name) and not new.exists():  # else it is a file of somebody's own
                os.replace(old, new)


def _kept(name: str) -> Path:
    path = common.work() / "kit/kept" / f"{name}.bundle"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def aside(batch: str) -> None:
    """What was kept of an earlier job of this name, whose record somebody deleted, gets a name that no job can have."""
    if (path := _kept(batch)).is_file():
        n = 2
        while (to := _kept(f"{batch} ({n})")).exists():
            n += 1
        common._again(lambda: os.rename(path, to), path)


def _drop(a) -> None:
    with common.lock(f"drop-{a.id}"):
        b = shared.need(a.id)
        if b["merged"] or b["closed"]:
            return _end(a, b)
        with common.lock("merge"):  # it may be on its way into `main`. `kit merge` itself takes none of a drop's locks
            b = shared.need(a.id)
            if not b["merged"]:
                land.refuse_drop(a.id)
            _end(a, b)


def _end(a, b: dict) -> None:
    old, tree = b["closed"], Path(b["tree"]) if b["tree"] else None
    if not old:
        _allowed(a, b)
        if not tree and _registered(shared.lane(a.id)):  # of a start that was killed
            tree = shared.lane(a.id)
    left = why = None
    if tree and (not old or old["left"]):
        with _no_gate(b):
            _bundle(b, tree)
            if why := _remove(a.id, tree, shared.tip(b), bool(b["merged"] or old), a.with_hidden):
                left = tree.as_posix()
    kept = "; ".join(x for x in (spare.kept(a.id), _lone(a.id)) if x) or None
    if isinstance(why, spare.Unmoved):
        kept = "; ".join(x for x in (kept, f"{left} stays, as {why}. That is the only copy: git ignores it, so main has none of it") if x)
    merged = bool(b["merged"]) if not old else old["as"] == "merged"
    if not old:
        if merged:
            land.tidy()  # "not now" while a git may hold them: once it is closed nobody comes back for the locks of its merge
        _close_sessions(a.id)
    if not old or old["left"] != left or old.get("kept") != kept:
        # read anew: its `after_merge` may have ended meanwhile
        landed = b["merged"] and (common.read(shared.folder(a.id) / "merged.json") or b["merged"])
        tip = None if old else shared.tip(b)
        common.write(shared.folder(a.id) / "closed.json", {
            "id": a.id, "as": "merged" if merged else "dropped", "why": old["why"] if old else a.keep_branch,
            "left": left, "kept": kept, "kept_at": old.get("kept_at") if old else tip if tip and not (merged and _holds(b, tip)) else None, "at": old["at"] if old else shared.now(),
            "batch": b["batch"], "merged": landed})  # so that a look at a closed batch reads this file alone
    print(f"DROPPED {a.id}")
    if kept:
        print(f"kit: {kept}", file=sys.stderr)
    if left:
        print(f"kit: {left} stays: {why}; kit drop {a.id} tries again", file=sys.stderr)


def _allowed(a, b: dict) -> None:
    way = f'kit drop {a.id} --keep-branch "<why>"'
    if not b["merged"] and not a.keep_branch:
        common.refuse(f"{a.id} is not merged", f"kit merge {a.id}, or {way}")
    tip = shared.tip(b)
    if b["merged"] and not a.keep_branch and tip and not _holds(b, tip):
        common.refuse(f"{a.id} has commits that main does not", way)


@contextlib.contextmanager
def _no_gate(b: dict):
    """None runs, and none begins until the lane is gone: the tick starts a cancelled one once more, and it stands in the lane."""
    with contextlib.ExitStack() as held:
        if b["head"]:
            no = lambda: common.refuse(f"the gate of {b['id']} runs", f"kit gate cancel {b['head'][:12]}, or wait for its end", 3)
            try:
                held.enter_context(common.lock(f"check-{b['id']}-{b['head'][:8]}", 1))
            except common.Held:
                no()
            if merge_gate.live(common.work() / "ci", b["head"]):  # it outlives its wrapper
                no()
        yield


def _holds(b: dict, tip: str) -> bool:
    """Does `main` hold the work? Its commits, or what they changed, in the one commit that `kit merge` made or found there; and
    the batch has not moved since."""
    rec = b["merged"] or {}
    return shared.in_main(tip) or rec.get("head") == tip and shared.in_main(rec["merge"])


def _bundle(b: dict, tree: Path) -> None:
    """Its commits go into a file that any clone of the project can fetch from: those that its folder stands at,
    those that were handed in, if it left them, and those that only its folder's log names. git looks at it before the only other
    copy goes. Of a folder that somebody deleted git still knows where it stood, and its log, until `_remove` ends that too. So
    what an earlier run kept goes into the new file: that log may be gone by now. Its name says of a commit that `main` has its work."""
    from branch import dead  # it reads this file first
    batch = b["id"]
    path = state.bundle(batch)
    had = [x.split() for x in shared.told("bundle", "unbundle", path).splitlines()] if path.is_file() else []
    was = [x for x, name in had if not name.endswith(shared.LONE)]
    here = (tree / ".git").is_file()
    head = shared.sha("HEAD", tree) if here else _stood(tree)
    given = (records.whole(shared.folder(batch) / "ready.json", "ready") or {}).get("head")
    keep, lone = [], []
    for x in (head, given, *was) if head else (*was, given):  # where it stands comes first: `shared.tip` reads that
        if x and shared.sha(x) and not shared.in_main(x) and not any(shared.within(x, y) for y in keep):
            keep.append(x)
    mine = dead.alone(tree, None, keep) if head or not here else []  # it stands at no commit: `_remove` refuses that, and nothing goes
    for x in (*map(shared.sha, mine), *(x for x, name in had if name.endswith(shared.LONE))):
        if x not in lone and not shared.in_main(x) and not any(shared.within(x, y) for y in keep):
            lone.append(x)
    if not keep and not lone:
        return
    path = _kept(batch)
    new = path.with_name(f".{path.name}.new")
    names = {f"refs/kit/kept/{batch}/{n}{state.LANDED if _holds(b, x) else ''}": x for n, x in enumerate(keep)}  # a bundle holds what has a name, in their order
    names |= {f"refs/kit/kept/{batch}/{n}{shared.LONE}": x for n, x in enumerate(lone)}
    try:
        for name, x in names.items():
            shared.told("update-ref", name, x)
        for words in ("create", "-q", new, *names, "--not", land.MAIN), ("verify", "-q", new):
            shared.told("bundle", *words)
    finally:
        for name in names:
            shared.git("update-ref", "-d", name)
    common._again(lambda: os.replace(new, path), path)


def _lone(batch: str) -> str:
    """What of its commits was neither handed in nor there at its end, in a sentence for the owner; or ""."""
    path = state.bundle(batch)
    rows = [x.split() for x in shared.told("bundle", "list-heads", path).splitlines()] if path.is_file() else []
    some = [x[:12] for x, name in rows if name.endswith(shared.LONE)]
    return f"commits taken back, or made beside the work, that only its folder knew: {shared.names(some)}. They are kept in {path.as_posix()}" if some else ""


def _remove(batch: str, tree: Path, tip: str | None, may_stay: bool, yes: bool) -> str:
    """"": gone. Else why it stays, when it `may_stay`. Anything unsaved is a refusal. `tip`: the commit that is kept elsewhere."""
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
        commit = _saved(tree, tip, yes, begun.exists())  # what it was judged by. Asked anew, a killed git would say that
    else:                                                   # there is none, and `keep` would let his files go
        commit = _rest(tree, tip, yes)
    why = _busy(tree, probe) or _unlink(tree, whole) or spare.keep(batch, tree, commit)
    if not why and whole and shared.sha("HEAD", tree) != commit:  # git asks for open files, not for a new commit
        common.refuse(f"{tree} got a commit just now", "run this again")
    if not why and whole and not begun.exists():  # else files are missing, and git would refuse
        begun.touch()
        done = shared.git("worktree", "remove", tree)
        why = shared.said(done) if done.returncode else ""
        if why and _registered(tree):  # git has not begun, such as with a locked lane
            begun.unlink(missing_ok=True)
    if not why and tree.exists():  # no link is in it
        _rest(tree, tip, yes)  # as close to its end as can be
        if not (why := spare.keep(batch, tree, commit)):
            shutil.rmtree(half.long(tree), ignore_errors=True)
            why = "a file in it is open" if tree.exists() else ""
        if known and not why:
            shared.git("worktree", "remove", tree)  # git's own record of it
    if why and not may_stay:
        common.refuse(f"{tree} stays: {why}", "the owner moves it away by hand, or you end what holds it if you started it, else tell them; then run this again"
                      if isinstance(why, spare.Unmoved) else "end what you started in it, else tell the owner; then run this again")
    return why


def _saved(tree: Path, tip: str | None, yes: bool, begun: bool) -> str:
    """The commit it stands at. `begun`: a removal was killed, or stopped at an open file. What is missing went with it."""
    head = shared.sha("HEAD", tree)
    if not head:
        common.refuse(f"{tree} stands at no commit", "there, git checkout --detach <the commit it stood at>")
    if files := shared.unsaved(tree, head) if begun else shared.dirty(tree):
        shared.refuse_open(tree, files, f"{tree} holds work that is not committed", "commit it or remove it by hand")
    if head != tip and not shared.in_main(head):
        common.refuse(f"{tree} got a commit just now, {head[:12]}", "run this again")
    _seen(tree, head, yes)
    return head


def _seen(tree: Path, commit: str, yes: bool) -> None:
    """`kit ready` does not name these files, so here is the first he hears of them."""
    if files := not yes and shared.hidden(tree, commit):
        common.refuse(f"{tree} holds files that only a personal ignore list hides: {shared.names(files)}",
                      "show the owner which files these are and ask what of them must be saved; once that is saved and they say that the rest may go, --with-hidden deletes it for good")


def _rest(tree: Path, commit: str | None, yes: bool) -> str | None:
    """A folder without its lane, as a removal leaves it that was killed or met an open file. Each file in it must stand
    just so in the batch's commit, which this returns. None: there is no file in it at all."""
    if (tree / ".git").exists() and not _registered(tree) \
            and shared.git("rev-parse", "--git-dir", cwd=tree).returncode != 128:
        common.refuse(f"{tree} is a repository of its own", "whoever made it moves it away, else the owner; then run this again")
    files = shared.unsaved(tree, commit) if commit else [x for _, _, some in os.walk(half.long(tree)) for x in some]
    if files:
        common.refuse(f"git does not know {tree} any more, and {f'{commit[:12]} does not hold' if commit else 'no commit is known that holds'} "
                      f"what is in it: {shared.names(files)}", "copy all that is in that folder, but for linked folders, into a new folder in `.work/<id>/`; then the owner deletes these files there, and you run this again")
    if commit:
        _seen(tree, commit, yes)
    return commit


def _registered(tree: Path) -> bool:
    return any(Path(x["path"]).resolve() == tree.resolve() for x in listed())


def _stood(tree: Path) -> str | None:
    """Where git says a folder stood that is gone, or that lost its `.git`."""
    at = next((x["head"] for x in listed() if Path(x["path"]).resolve() == tree.resolve()), None)
    return shared.sha(at) if at else None


def listed() -> list[dict]:
    """Each worktree git knows, the main tree first."""
    out = []
    for row in shared.told("worktree", "list", "--porcelain", "-z").split("\0"):
        key, _, value = row.partition(" ")
        if key == "worktree":
            out.append({"path": value, "head": None, "branch": None, "locked": False})
        elif key == "HEAD":
            out[-1]["head"] = value
        elif key == "branch":
            out[-1]["branch"] = value.removeprefix("refs/heads/")
        elif key == "locked":
            out[-1]["locked"] = True
    return out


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
    own = {os.path.normcase(half.long(tree) / x.split("\t", 1)[1]) for x in rows if x.startswith("120000 ")}
    try:
        links, inside = walk(tree)
        if inside:
            common.refuse(f"a repository of its own is in the lane: {shared.names(map(half.plain, inside))}",
                          "whoever made it sees that its commits are kept elsewhere and moves it away, else the owner; then run this again")
        for path in links:
            if shared.is_junction(path):
                os.rmdir(path)
            elif os.path.normcase(path) not in own:
                os.unlink(path)
        left = [x for x in walk(tree)[0] if os.path.normcase(x) not in own]
    except OSError as e:  # what an unreadable folder holds is unknown
        return f"{half.plain(e.filename)}: {e.strerror}"
    return f"a link is left in it: {shared.names(map(half.plain, left))}" if left else ""


def walk(tree: Path) -> tuple[list[Path], list[Path]]:
    """(every link in the tree, every repository below its top), no link entered. By paths of any length."""
    tree = half.long(tree)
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
