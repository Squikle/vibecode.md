"""`kit merge`: one judged commit goes into `main`, whole or not at all.

The merge is composed beside every checkout: a tree by `git merge-tree`, a commit, the project's `before_merge` in a
worktree of its own. Only the finished commit touches the main checkout (`land.py`). `lock("merge")` holds from the
first check until `merged.json` is written, and each call first settles what a killed one left."""
import contextlib
import os
import re
import shutil
import sys
from pathlib import Path

import common
from branch import drop, land, merge_gate, ready, records, shared, state

TRIES = 3  # `main` may move while a merge is composed
WAITS = "after_merge has not ended"  # in `after_error` from the merge until the hook is through


def merge(a) -> int:
    shared.modern_git()
    if a.unreviewed is not None and not a.unreviewed.strip():
        common.refuse("--unreviewed says no reason", f'kit merge {a.id} --unreviewed "<why>"', 2)
    landed, error, commit = [], None, ""
    try:
        with common.lock("merge"):
            commit = _merge(a, landed)
    except common.Refused as e:
        error = e
    if commit:
        print(f"MERGED {a.id} {commit[:12]}", flush=True)
    for batch in landed:
        _after(batch)
    if error and error.code == 3:
        print(f"NOT NOW {a.id}: {error.why}")
        return 3
    shared.tick()
    if error:
        raise error
    return 0


def _merge(a, landed: list[str]) -> str:
    """The merge commit in `main`. `landed`: the batches whose `after_merge` is owed."""
    if done := land.settle():
        _found(done, landed)
    b = shared.need(a.id)
    owed = (b["merged"] or {}).get("after_error")
    if b["below"] == "merged" or b["below"] == "closed" and owed:  # the tick closes one whose hook has failed too
        if owed and a.id not in landed:
            landed.append(a.id)
        return b["merged"]["merge"]
    if b["below"] in ("queued", "closed"):
        common.refuse(f"{a.id} is {b['below']}", f"kit batch {a.id}")
    head = _head(a, b)
    if commit := _by_hand(b, head):
        return _record(a.id, head, commit, "hand", None, landed)
    why = _judged(a, b, head)
    if stop := land.busy():
        common.refuse(stop, "end it there", 3)
    text = " ".join(f"Merge {a.id}: {b['title']}".split()) + f"\n\nKit-Batch: {a.id}"
    text += f"\nKit-Unreviewed: {why}" if why else ""
    for _ in range(TRIES):
        main = shared.sha(land.MAIN)
        tree, clash = shared.compose(main, head)
        if clash:
            _conflict(a.id, head, main, clash)
        shared.folder(a.id).joinpath("conflict.json").unlink(missing_ok=True)  # `main` has changed since
        new = _commit(tree, main, head, text)
        land.refuse_edits(new)  # before the hook, which may take a while; and after it, for the files it wrote
        new = _hooked(b, new, main, head, text)
        land.refuse_edits(new)
        if _judged(a, shared.need(a.id), head) != why:  # what was said of it while the hook worked counts
            common.refuse("its review has changed while the merge was made", "run it again", 3)
        if land.land(new):
            return _record(a.id, head, new, "kit", why, landed)
    common.refuse("main moved on each time the merge was ready", "try again later", 3)


# --- the checks, all at one commit

def _head(a, b: dict) -> str:
    """The commit to merge: the branch's own, and the one that was asked for."""
    again = f"kit ready {a.id}"
    tip, known = shared.sha(f"refs/heads/{b['branch']}"), b["ready"]["head"] if b["ready"] else None
    if not tip:
        if known and shared.sha(known) and shared.in_main(known):  # merged and tidied up by hand
            return known
        common.refuse(f"the branch {b['branch']} is gone", f"git branch {b['branch']} {known or '<its commit>'}")
    if a.head is not None:
        if not re.fullmatch(r"[0-9a-f]{7,64}", a.head) or not tip.startswith(a.head):
            common.refuse(f"{b['branch']} stands at {tip[:12]}, not at {a.head[:12]}", again)
    if tip != known and not shared.in_main(tip):
        common.refuse(f"{b['branch']} stands at {tip[:12]}, and " + (f"{known[:12]} is what was ready" if known else
                                                                      "nothing was ready yet"), again)
    return tip


def _by_hand(b: dict, head: str) -> str | None:
    """The commit that brought `head` into `main` before the kit did. A lane without a commit of its own lies in `main`
    too, wherever the branch it began from was merged. `kit ready` takes none, so a ready head has one."""
    if not shared.in_main(head):
        return None
    line = shared.told("rev-list", "--first-parent", land.MAIN).split()  # the newest first
    base = b["batch"]["base"]
    if not (b["ready"] and b["ready"]["head"] == head) and (head in line or base and shared.within(head, base)):
        common.refuse(f"{b['branch']} has no commit of its own", f"commit your work, then kit ready {b['id']}")
    if head in line:
        return head
    later = set(shared.told("rev-list", "--ancestry-path", f"{head}..{land.MAIN}").split())
    return [x for x in line if x in later][-1]


def _judged(a, b: dict, head: str) -> str | None:
    """Refuses what is not gated, reviewed and settled at `head`. The reason, when it goes in with no review."""
    def git(*args, check=True):
        return shared.git(*args)
    if no := merge_gate.check(git, common.work() / "ci", head, land.MAIN):
        common.refuse(re.split("; gate the head|; nothing merged", no)[0], f"kit check {a.id}",
                      3 if no.startswith("GATE NOT DONE") else 1)
    level = records.whole(shared.folder(a.id) / "level.json", "level")
    if not level or level["head"] != head or not isinstance(level.get("tests_gone"), list):
        common.refuse(f"no review level for {head[:12]}", f"kit ready {a.id}")
    fixed, newest, why = level.get("fixed") is not False, _review(a.id, head), None
    if newest["verdict"] != "ready" if newest else fixed or level["level"] != "quick":
        what = f"review {newest['n']} asks for changes" if newest else f"no review of {head[:12]}"
        if fixed or not a.unreviewed:
            common.refuse(what + ("; what it changes is never merged without one" if fixed else ""),
                          f"kit review {a.id} --head {head} --verdict ready --file <review.md>"
                          + ("" if fixed else f', or kit merge {a.id} --unreviewed "<why>"'))
        why = " ".join(a.unreviewed.split())
    named = ready.removed(common.read(shared.folder(a.id) / "report.md") or "")
    if lost := [x for x in level["tests_gone"] if x not in named]:
        common.refuse(f"tests gone and not named: {shared.names(lost)}",
                      f'a line for each under "## Removed tests" in report.md, then kit ready {a.id}')
    yes = ((common.read(common.work() / "kit" / "owner.json") or {}).get("yes") or {}).get(f"tests-{a.id}") or {}
    asks = [x for x in level["tests_gone"] if named[x] == "none" and x not in yes.get("covers", [])]
    if asks := asks + [x for x in b["asks"] if x not in asks]:
        common.refuse(f"tests that go without his yes: {shared.names(asks)}",
                      f"ask him; his yes is kit owner yes tests-{a.id}")
    return why


def _review(batch: str, head: str) -> dict | None:
    """The newest review of that very commit."""
    found = (records.whole(p, "review") for p in shared.folder(batch).glob("review-*.json"))
    return max((x for x in found if x and x["head"] == head), key=lambda x: x["n"], default=None)


def _conflict(batch: str, head: str, main: str, files: list[str]) -> None:
    common.write(shared.folder(batch) / "conflict.json",
                 {"id": batch, "head": head, "main": main, "files": files, "at": shared.now()})
    common.refuse(f"{batch} conflicts with main in {shared.names(files)}",
                  f"in its lane, git merge main, then kit ready {batch}")


# --- the commit

def _commit(tree: str, main: str, head: str, text: str) -> str:
    return shared.told("commit-tree", "-p", main, "-p", head, "-m", text, tree).strip()


def _hooked(b: dict, new: str, main: str, head: str, text: str) -> str:
    """`new` with what the project's `before_merge` changes. It may run more than once for one merge."""
    try:
        if not (hook := shared.hook("before_merge")):
            return new
        tree = _bench(new)
        with contextlib.redirect_stdout(sys.stderr):
            files = [str(x) for x in hook(b, tree) or []]
    except common.Refused:
        raise
    except (Exception, SystemExit) as e:
        common.refuse(f"before_merge: {type(e).__name__}: {e}", "correct what it names, or .kit/profile.py")
    if os.name == "nt":
        files = [x.replace("\\", "/") for x in files]
    if files:
        shared.told("--literal-pathspecs", "add", "-A", "--", *files, cwd=tree)
    if loose := [name for code, name in shared.status(tree) if code[1] != " "]:
        print(f"kit: before_merge changed files it did not name; they are left out: {shared.names(loose)}",
              file=sys.stderr)
    whole = shared.told("write-tree", cwd=tree).strip()
    return new if whole == shared.told("rev-parse", f"{new}^{{tree}}").strip() else _commit(whole, main, head, text)


def _bench(new: str) -> Path:
    """The standing worktree `.merge`, clean, at `new`. Cleaned only when git says that the folder is that worktree: in
    one that lost its `.git` the same words would clean whatever repository lies around it."""
    tree = shared.lane(".merge")
    if shared.is_link(tree) or (tree / ".git").is_dir():
        common.refuse(f"{tree} is a repository of its own or a link", "move it away: the kit works there")
    if tree.exists():
        for path in drop.walk(tree)[0]:  # neither git nor a removal may go through one
            if shared.is_junction(path):
                os.rmdir(path)
        top, shares = (shared.git("rev-parse", "--path-format=absolute", x, cwd=tree).stdout.strip() for x in
                       ("--show-toplevel", "--git-common-dir"))
        home = shared.told("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        if top and Path(top).resolve() == tree.resolve() and Path(shares).resolve() == Path(home).resolve():
            lock = shared.told("rev-parse", "--path-format=absolute", "--git-path", "index.lock", cwd=tree).strip()
            Path(lock).unlink(missing_ok=True)  # `lock("merge")` is ours: whoever wrote it is dead
            steps = ("reset", "-q", "--hard"), ("clean", "-ffdq"), ("checkout", "-q", "--detach", new)
            if not any(shared.git(*x, cwd=tree).returncode for x in steps) and not shared.dirty(tree):
                return tree
        try:
            shutil.rmtree(tree)
        except OSError as e:
            common.refuse(f"{tree} cannot be made anew: {e.strerror}", "close what works in it", 3)
    shared.told("worktree", "add", "-q", "-f", "-f", "--detach", tree, new)
    return tree


# --- the record

def _found(commit: str, landed: list[str]) -> None:
    """A merge that was killed between the landing and its record."""
    text = shared.told("log", "-1", "--format=%P%n%B", commit)
    batch, why = (re.search(rf"(?m)^Kit-{x}: (.+)$", text) for x in ("Batch", "Unreviewed"))
    here = shared.folder(batch[1]) if batch else None
    if here and (here / "batch.json").is_file() and not (here / "merged.json").exists() \
            and not (here / "closed.json").exists():
        _record(batch[1], text.split()[1], commit, "kit", why and why[1], landed)
    land.forget()


def _record(batch: str, head: str, commit: str, by: str, unreviewed: str | None, landed: list[str]) -> str:
    here = shared.folder(batch)
    gate, review = state.result(head, True), _review(batch, head)
    level = records.whole(here / "level.json", "level")
    hooks = (common.main_checkout() / ".kit" / "profile.py").is_file()
    common.write(here / "merged.json", {
        "id": batch, "head": head, "merge": commit, "by": by, "gate": gate["verdict"] if gate else None,
        "review": review["n"] if review else None, "unreviewed": unreviewed,
        "tests_edited": level.get("tests_edited", []) if level and level["head"] == head else [],
        "after_error": WAITS if hooks else None, "at": shared.now()})
    land.forget()
    if hooks:
        landed.append(batch)
    return commit


def _after(batch: str) -> None:
    """The project's `after_merge`, outside the lock. `main` has moved: an error is only noted, and `kit merge` of the
    merged batch runs the hook again."""
    path, error = shared.folder(batch) / "merged.json", None
    with contextlib.suppress(common.Held), common.lock(f"after-{batch}", 0):
        try:
            if hook := shared.hook("after_merge"):
                with contextlib.redirect_stdout(sys.stderr):
                    hook(shared.need(batch))
        except (Exception, SystemExit) as e:
            error = f"after_merge: {type(e).__name__}: {e}"[:500]
            print(f"kit: {batch} is merged; {error}", file=sys.stderr)
        if rec := common.read(path):
            rec["after_error"] = error
            common.write(path, rec)
            closed = path.with_name("closed.json")
            if (end := common.read(closed)) and end.get("merged"):  # dropped meanwhile: that copy is the one that is read
                common.write(closed, {**end, "merged": rec})
