"""A project whose server alone changes `main`: the owner's setting `ship` is `request`, and each change is a merge request.

The server may take commits as they are or squash them. One that rebases is not supported: ours keeps the old commits beside
its copies, and the next request may clash with them there. `take_in` brings its `main` into ours and keeps what was merged
here meanwhile. With the rule `merge` not live nothing is merged here at all (`alone`): `kit merge` then only
records what the server has taken."""
import functools
import itertools
import os

import common
from branch import gits, half, land, shared

ORIGIN = "refs/remotes/origin/main"
FETCH = ("-c", "remote.origin.followRemoteHEAD=never", "fetch", "-q", "--no-tags", "--no-prune", "--no-recurse-submodules", "--refmap=", "origin",
         f"+refs/heads/main:{ORIGIN}")  # no other ref: a killed fetch leaves a lock at each one that it was to write
JOIN = "refs/kit/server"  # the server's `main`, joined with the commit of ours whose work it holds
FETCH_S = 120
LOOKS = 400  # merges tried to find that commit
TRIES = 3
EMPTY = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # git's tree with nothing in it: the server has no `main` yet


def on() -> bool:
    return common.owner("ship") == "request"


def alone() -> bool:
    mode = (common.read(common.work() / "kit" / "state.json") or {}).get("mode") or {}
    return on() and mode.get("merge", mode.get("all", "off")) != "live"


def has_all(shipped: str, ours: str = "refs/heads/main") -> bool:
    """The same files there as here. After a squash git counts our commits as "ahead" for good, so their number says nothing."""
    done = shared.git("diff", "--no-ext-diff", "--quiet", shipped, ours)
    return done.returncode == 0 or done.returncode != 1 and common.refuse(f"git gives no answer: {shared.said(done)}", "git fsck")


def take_in() -> str:
    """Under `lock("merge")`, settled. What came of it, in words. Ours moves on by the server's own commits when it has
    none beside them, else by a merge."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    land.free(JOIN, ORIGIN)
    fetched, there = shared.git(*FETCH, wait=FETCH_S, env=env), shared.sha(ORIGIN)
    if ".lock'" in fetched.stderr and gits.which(lock := half.shares() / f"{ORIGIN}.lock"):  # git's own words: delete it by hand
        common.refuse(f"the server's main cannot be fetched: git stops at a lock there. {gits.way([lock])}", "run this again", 3)
    if not there:
        common.refuse("the server's main is not known: " + (shared.said(fetched) if fetched.returncode else "it has none"),
                      "a remote `origin` with a branch main")
    if shared.in_main(there):
        if fetched.returncode:
            common.refuse(f"the server gives no answer: {shared.said(fetched)}", "run this again once git fetch works", 3)
        return f"main holds all of the server's {there[:12]}"
    if stop := land.busy():
        common.refuse(stop, "end it there only if you began it, else wait; a lock that stays goes by the `kit drop --lock` line, where this message names one; an open merge or conflict that nobody works on is the owner's to settle", 3)
    for _ in range(TRIES):
        main = shared.sha(land.MAIN)
        new = there
        if not shared.within(main, there):
            join = _joined(main, there)
            shared.told("update-ref", JOIN, join)
            tree, clash = shared.compose(main, join)
            if clash:
                common.refuse(f"the server's main and ours changed the same lines in {shared.names(clash)}",
                              f"a batch whose builder runs git merge {JOIN} in its lane and joins the two")
            new = shared.told("commit-tree", "-p", main, "-p", join, "-m", "Take in the server's main", tree).strip()
        land.refuse_edits(new)
        land.land(new)
        land.forget()
        if shared.in_main(there):
            return f"main has taken in the server's {there[:12]}"
    common.refuse("main moved on each time", "try again later", 3)


def _joined(main: str, there: str) -> str:
    """The server's `main` as a commit on top of the newest one of ours that it took. After a squash or a rebase git would
    not know that the two are the same work, and the next batch on the same lines would clash with its own past. What the
    server has changed since, a revert too, holds: any of its commits may be the one that took ours."""
    ours, theirs = (shared.told("rev-list", "--first-parent", b, f"^{a}").split() for a, b in ((there, main), (main, there)))
    for mine, took in itertools.islice(itertools.product(ours, theirs), LOOKS):
        if holds(took, mine):
            return shared.told("commit-tree", "-p", there, "-p", mine, "-m", "What the server has taken", f"{there}^{{tree}}").strip()
    return there


def holds(main: str, head: str) -> bool:
    """Does `main` hold all that `head` changes, whoever's commits they are? The trees say it: to merge `head` would change
    nothing. Not of one that changes nothing itself, and not where a merge rule of the project (`merge=ours`) may have
    dropped its side."""
    base = shared.git("merge-base", main, head).stdout.strip()
    if not base or not (files := apart(base, head)):
        return False
    tree, clash = shared.compose(main, head)
    if clash or apart(main, tree):
        return False
    both = sorted(files & apart(main, head))
    rules = [x for n in range(0, len(both), 100)
             for x in shared.told("check-attr", "-z", "merge", "--", *both[n:n + 100]).split("\0")[2::3]]
    return {"unspecified", "set", "unset"} >= set(rules)


def apart(one: str, two: str) -> set[str]:
    return {x for x in shared.told("diff-tree", "-r", "-z", "--no-renames", "--name-only", one, two).split("\0") if x}


def push(b: dict) -> str:
    """The line that brings a finished job to the server under its name. It is on no branch, so the line names the commit."""
    return f"git push origin {b['ready']['head'][:12]}:refs/heads/{b['branch']}"


@functools.lru_cache(maxsize=64)
def look_first(sha: str) -> str:
    """What the owner reads before the line with which they push this commit by hand; "" when nothing in it looks like a secret. `kit send` and the
    asked push look for the same. The line stays: a name like `.env.example` holds none, and only they know. No answer of git's is no "nothing"."""
    from branch import send
    try:
        there = shared.sha(ORIGIN)
        new = [sha, *(["--not", there] if there else [])]
        odd = [*send._secrets(new, there or EMPTY), *send._keys(new, there or EMPTY)]
    except common.Refused as e:
        return f"LOOK FIRST, whether a password or key is in it: that could not be read here ({e.why}). "
    return f"LOOK FIRST: a password or key may stand in {shared.names(odd)}, and once it is out git keeps it for good. Only if it opens nothing: " if odd else ""


def refuse_missing(b: dict, head: str) -> None:
    """The server lacks the work: what is missing, and the one step that brings it there."""
    tree, clash = shared.compose(land.MAIN, head)
    lacks = shared.names(sorted(clash or apart(land.MAIN, tree)))
    again = f"run kit merge {b['id']} again"
    if clash:
        common.refuse(f"the server's main does not hold {b['id']}, and changed the same lines in {lacks}",
                      f"its builder runs git merge main in its lane, then kit ready {b['id']}")
    if not lacks:
        common.refuse(f"nothing of {b['id']} is left to merge", f'kit drop {b["id"]} --keep-branch "nothing left of it"')
    if shared.sha(f"refs/remotes/origin/{b['branch']}") == head:
        common.refuse(f"the server's main lacks {lacks} of {b['id']}",
                      f"the owner merges its request there, a new one if that is closed; then {again}")
    common.refuse(f"the server's main lacks {lacks} of {b['id']}", f"{look_first(b['ready']['head'])}the owner sends it: {push(b)}, and a "
                  f"merge request; once that is in, {again}")
