"""`kit merge`: one judged commit goes into `main`, whole or not at all.

The merge is composed beside every checkout: a tree by `git merge-tree`, a commit, what the merge writes into the docs
(`books.py`) and the project's `before_merge` in a worktree of its own. Only the finished commit touches the main checkout
(`land.py`). `lock("merge")` holds from the first check until `merged.json` is written, and each call first settles what a
killed one left. What comes after it (`_after`) can fail, and is noted, but takes no merge back."""
import contextlib
import os
import re
import shutil
import sys
import time
from pathlib import Path

import common
from branch import asks, books, drop, gits, half, land, merge_gate, missing, ready, records, server, shared, state, to_try
from view import ask

TRIES = 3  # `main` may move while a merge is composed
WAITS = "after_merge has not ended"  # in `after_error` from the merge until all that follows it is through
DOCS = "its docs: "  # so it begins when `after_merge` ended well and the docs are owed
RUNS = WAITS, f"{DOCS}not written yet"  # what follows a merge is on its way, or was killed: its `notes` are not there yet
KICKS = ("app", "kick"), ("follow", "kick")  # they answer at once
BUILDS = ("vault", "build", "--if-changed", "--wait"), ("relate", "learn")  # nobody waits for them


def merge(a) -> int:
    shared.modern_git()
    if a.unreviewed is not None and not a.unreviewed.strip():
        common.refuse("--unreviewed says no reason", f'kit merge {a.id} --unreviewed "<why>"', 2)
    landed, error, commit = [], None, ""
    try:
        land.refuse_elsewhere()  # first: git runs in the main checkout, so without one no record is read either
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


def pull(a) -> int:
    """`kit pull`: the server's `main` comes into ours, and what is merged here stays. A merge that was killed before is
    recorded first, as `kit merge` does it."""
    shared.modern_git()
    if not server.on():
        common.refuse("kit pull is for a server that alone changes main: `ship` is not request", "git pull --ff-only", 2)
    landed = []
    try:
        land.refuse_elsewhere()
        with common.lock("merge"):
            if done := land.settle():
                _found(done, landed)
            print(f"PULLED {server.take_in()}", flush=True)
    finally:
        for batch in landed:
            _after(batch)
    for note in [] if landed else _follow(None, common.work() / "kit"):
        print(f"kit: {note}", file=sys.stderr)
    shared.tick()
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
    if server.alone():
        server.take_in()
    head = _head(a, b)
    if commit := _by_hand(b, head) or _taken(head):
        return _record(a.id, head, commit, "hand", None, landed)
    why = _judged(a, head)
    if server.alone():
        server.refuse_missing(b, head)
    if stop := land.busy():
        common.refuse(stop, "end it there", 3)
    text, here = " ".join(b["title"].split()), shared.folder(a.id)
    lets = ready.allowed(common.read(here / "level.json"), common.read(here / "report.md") or "")
    common.refuse_planted(head)  # it names the job's own commit: of the one made below nothing stays
    for _ in range(TRIES):
        main = shared.sha(land.MAIN)
        tree, clash = shared.compose(main, head)
        if clash:
            _conflict(a.id, head, main, clash)
        shared.folder(a.id).joinpath("conflict.json").unlink(missing_ok=True)  # `main` has changed since
        new = _commit(tree, main, text, head)
        land.refuse_edits(new)  # before the hook, which may take a while; and after it, for the files it wrote
        new = _hooked(b, new, main, head, text)
        ready.notes(a.id)  # `main` may have moved on since `kit ready` asked, and only the two together show such a miss
        land.refuse_edits(new)
        if _judged(a, head) != why:  # what was said of it while the hook worked counts
            common.refuse("its review has changed while the merge was made", "run it again", 3)
        common.write(here / land.LANDS, {"id": a.id, "head": head, "merge": new, "unreviewed": why, "at": records.iso(time.time()), **lets})
        if land.land(new):
            return _record(a.id, head, new, "kit", why, landed, lets)
    common.refuse("main moved on each time the merge was ready", "try again later", 3)


# --- the checks, all at one commit

def _head(a, b: dict) -> str:
    """The commit to merge: the branch's own, and the one that was asked for."""
    again = f"kit ready {a.id}"
    tip, known = shared.tip(b), b["ready"]["head"] if b["ready"] else None
    if not tip:
        common.refuse(f"the folder of {a.id} is gone, and so is its commit", f"kit drop {a.id} --keep-branch \"<why>\"")
    if a.head is not None:
        if not re.fullmatch(r"[0-9a-f]{7,64}", a.head) or not tip.startswith(a.head):
            common.refuse(f"{a.id} stands at {tip[:12]}, not at {a.head[:12]}", again)
    if tip != known and not shared.in_main(tip):
        common.refuse(f"{a.id} stands at {tip[:12]}, and " + (f"{known[:12]} is what was ready" if known else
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
        common.refuse(f"{b['id']} has no commit of its own", f"commit your work, then kit ready {b['id']}")
    if head in line:
        return head
    later = set(shared.told("rev-list", "--ancestry-path", f"{head}..{land.MAIN}").split())
    return [x for x in line if x in later][-1]


def _taken(head: str) -> str | None:
    """`main`'s head, when it holds the work of `head` though not its commits: a squash or a rebase on the server."""
    main = shared.sha(land.MAIN)
    return main if server.on() and server.holds(main, head) else None


def _judged(a, head: str) -> str | None:
    """Refuses what is not gated, reviewed and settled at `head`. The reason, when it goes in with no review."""
    def git(*args, check=True):
        return shared.git(*args)
    if new := state.unheard(a.id):
        common.refuse(f"the owner answered \"{new[0]['ask']}\" with \"{new[0]['answer']}\" since the hand-in; it goes in after the next kit ready {a.id}",
                      f"kit ready {a.id}, from its builder", 3)
    handed = records.whole(shared.folder(a.id) / "ready.json", "ready") or {}
    handed = handed if handed.get("head") == head else {}
    bases = shared.told("merge-base", "--all", land.MAIN, head).split()
    # where the server alone merges, `refuse_missing` ends it with what is missing there: a part of it may be in `main` already
    if not server.alone() and (len(bases) > 1 or handed and bases != [handed["base"]]):
        common.refuse(*state.moved(a.id))
    if no := merge_gate.check(git, common.work() / "ci", head, handed.get("base") or land.MAIN):
        common.refuse(re.split("; gate the head|; nothing merged", no)[0], f"kit check {a.id}",
                      3 if no.startswith("GATE NOT DONE") else 1)
    if handed.get("report") not in (None, records.report(shared.folder(a.id))):
        common.refuse(f"the report of {a.id} is not the one that was handed in, and nobody judged it since", f"kit ready {a.id}")
    if blind := asks.unread(a.id):
        if not (a.unread or "").strip():
            common.refuse(f"what the owner typed to the builder of {a.id} cannot be read: {getattr(blind, 'why', blind)}",
                          f"{getattr(blind, 'fix', 'kit status')}. Does it stay so, ask the owner whether they typed anything there, then "
                          f'kit merge {a.id} --unread "<who confirms, and what>"')
        common.write(shared.folder(a.id) / "unread.json", {"id": a.id, "head": head, "at": shared.now(), "error": str(blind), "words": a.unread.strip()})
    else:  # from a try before this one: nobody had to answer for this merge
        (shared.folder(a.id) / "unread.json").unlink(missing_ok=True)
    if still := asks.open_(a.id):  # said after `kit ready`: merged now, it would be in no list any more
        common.refuse(f"{a.id} was asked for more, and its report says nothing of it: {'; '.join(asks.line(x) for x in still)}",
                      f"{asks.how(a.id, still)}, then kit ready {a.id}")
    level = records.whole(shared.folder(a.id) / "level.json", "level")
    if not level or level["head"] != head or not isinstance(level.get("tests_gone"), list):
        common.refuse(f"no review level for {head[:12]}", f"kit ready {a.id}")
    answered = handed.get("answers") or 0
    fixed, newest, why = level.get("fixed") is not False, _review(a.id, handed or {"head": head}, answered), None
    if newest["verdict"] != "ready" if newest else fixed or answered or level["level"] != "quick":
        what = f"review {newest['n']} asks for changes" if newest else f"no review of {head[:12]}" + \
            f" since its report changed after review {answered}" * bool(answered)
        if fixed or not a.unreviewed:
            common.refuse(what + ("; what it changes is never merged without one" if fixed else ""),
                          f"kit review {a.id} --head {head} --verdict ready --file <review.md>"
                          + ("" if fixed else f', or kit merge {a.id} --unreviewed "<why>"'))
        why = " ".join(a.unreviewed.split())
    if lost := ready.unsaid(level, common.read(shared.folder(a.id) / "report.md") or ""):
        common.refuse(lost[0], f"{lost[1]}; then kit ready {a.id}")
    _walked(a.id, head)
    return why


def _walked(batch: str, head: str) -> None:
    """With `walk_holds` in `.kit/app.json`: its Try steps were walked at this very commit, and each one is well. Where no
    part can walk, nothing holds."""
    from app import follow
    if common.OF:  # nothing of it can be walked
        return
    top, says, report = common.main_checkout(), common.home() / ".kit" / "app.json", common.read(shared.folder(batch) / "report.md") or ""
    try:
        if not follow.walk_holds(follow.Place(top, says, common.work() / "app")):
            return
    except follow.Wrong as e:
        common.refuse(e.why, e.fix)
    todo, again = to_try.steps(report), f"kit walk {batch}"
    wait = 3 if common.locked(f"beside-{batch}") else 1  # `kit ready` started one that is still at work
    if not shared.part("walk") or todo and to_try.NOTHING.match(todo[0]):
        return
    rec = common.read(shared.folder(batch) / "walk.json") or {}
    if rec.get("head") != head:
        from walk import walk_copy
        try:  # as `kit walk` reads it, under this machine's word
            how = walk_copy.said(says, common.work() / "app" / "here.json")
        except walk_copy.Wrong as e:
            common.refuse(e.why, e.fix)
        if "walk" not in how:  # it has nothing to go by, however often it is asked
            common.refuse(f"`walk_holds` holds {batch} until its Try steps are walked, and neither .kit/app.json nor .work/app/here.json has a \"walk\", "
                          "so nothing can walk them", "say there how to walk them (tools/kit/app/README.md), or take `walk_holds` out")
        common.refuse(f"the Try steps of {batch} were not walked at {head[:12]}" + (f", only at {rec['head'][:12]}" if rec.get("head") else ""), again, wait)
    steps = rec.get("steps") or []
    if bad := next((x for wanted in (False, None) for x in steps if x["ok"] is wanted), None):
        common.refuse(f"its Try step \"{bad['step']}\" {'fails' if bad['ok'] is False else 'was not walked to its end'}: {bad['error']}",
                      f"correct it, then kit ready {batch}; or is the step wrong: {again}")
    if not steps and rec.get("verdict") != "SKIP":
        common.refuse(f"the walk of {batch} at {head[:12]} says nothing of any step", again, wait)
    if rec.get("verdict") not in (None, "PASS", "SKIP"):  # each step is well, and the walk is not: its copy did not go, or it walked changes in no commit
        common.refuse(f"the walk of {batch} at {head[:12]} is no pass: {rec.get('why') or rec['verdict']}", again, wait)


def _review(batch: str, handed: dict, answered: int = 0) -> dict | None:
    """The newest review of what was handed in; one up to `answered` has not seen the report as it is now."""
    found = (records.whole(p, "review") for p in shared.folder(batch).glob("review-*.json"))
    return max((x for x in found if x and state.of_this(x, handed) and x["n"] > answered), key=lambda x: x["n"], default=None)


def _conflict(batch: str, head: str, main: str, files: list[str]) -> None:
    common.write(shared.folder(batch) / "conflict.json",
                 {"id": batch, "head": head, "main": main, "files": files, "at": shared.now()})
    common.refuse(f"{batch} conflicts with main in {shared.names(files)}",
                  f"in its lane, git merge main, then kit ready {batch}")


# --- the commit

def _commit(tree: str, main: str, text: str, head: str) -> str:
    """One plain commit with the job's title: nothing in the project's history speaks of us. What there is to know stands in the
    job's record, and its own commits in the bundle that `kit drop` keeps. Only commits of the server's `main` that the job took
    in to join the two are a second parent: they are the project's own, and without them each later pull would clash again."""
    there = shared.sha(server.ORIGIN) if server.on() else None
    took = shared.git("merge-base", there, head).stdout.strip() if there else ""
    return shared.told("commit-tree", "-p", main, *(["-p", took] if took and not shared.in_main(took) else []), "-m", text, tree).strip()


def _hooked(b: dict, new: str, main: str, head: str, text: str) -> str:
    """`new` with its books, and with what the project's `before_merge` changes. Both may run more than once for one merge.
    Always a commit made after the hook: its date is that of the landing."""
    booked, at, fix = books.wanted(new, b), "its docs", "correct what it names"
    tree = _bench(new) if booked else None
    try:
        files = books.keep(tree, b, head, main) if booked else []
        at, fix = "before_merge", "correct what it names, or .kit/profile.py"
        if hook := shared.hook("before_merge"):
            tree = tree or _bench(new)
            with contextlib.redirect_stdout(sys.stderr):
                files += [str(x) for x in hook(b, tree) or []]
        elif not booked:
            return new
    except common.Refused:
        raise
    except (Exception, SystemExit) as e:
        common.refuse(f"{at}: {type(e).__name__}: {e}", fix)
    if os.name == "nt":
        files = [x.replace("\\", "/") for x in files]
    if files:
        shared.told("--literal-pathspecs", "add", "-A", "--", *files, cwd=tree)
    if loose := [name for code, name in shared.status(tree) if code[1] != " "]:
        print(f"kit: before_merge changed files it did not name; they are left out: {shared.names(loose)}",
              file=sys.stderr)
    return _commit(shared.told("write-tree", cwd=tree).strip(), main, text, head)


def _bench(new: str) -> Path:
    """The standing worktree `.merge`, clean, at `new`. Cleaned only when git says that the folder is that worktree: in
    one that lost its `.git` the same words would clean whatever repository lies around it."""
    tree = shared.lane(".merge" + "-own" * bool(common.OF))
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
            gits.past(lambda: [Path(lock)], where=tree)
            steps = ("reset", "-q", "--hard"), ("clean", "-ffdq"), ("checkout", "-q", "--detach", new)
            if not any(shared.git(*x, cwd=tree).returncode for x in steps) and not shared.dirty(tree):
                return tree
        try:
            shutil.rmtree(half.long(tree))
        except OSError as e:
            common.refuse(f"{tree} cannot be made anew: {e.strerror}", "close what works in it", 3)
    shared.told("worktree", "add", "-q", "-f", "-f", "--detach", tree, new)
    return tree


# --- the record

def _found(commit: str, landed: list[str]) -> None:
    """A merge that was killed between the landing and its record. The server's own commits have none here, whatever they say."""
    if server.on() and (there := shared.sha(server.ORIGIN)) and shared.within(commit, there):
        return land.forget()
    every = (records.whole(x, "landing") for x in common.work().glob(f"*/{land.LANDS}"))
    if rec := next((x for x in every if x and x["merge"] == commit), None):
        here = shared.folder(rec["id"])
        if (here / "batch.json").is_file() and not (here / "merged.json").exists() and not (here / "closed.json").exists():
            _record(rec["id"], rec["head"], commit, "kit", rec["unreviewed"], landed, rec)
    land.forget()


def _record(batch: str, head: str, commit: str, by: str, unreviewed: str | None, landed: list[str], lets: dict | None = None) -> str:
    here, lets = shared.folder(batch), lets or {}
    gate, review = state.result(head, True), _review(batch, {"head": head})
    level = records.whole(here / "level.json", "level")
    gone = [*dict.fromkeys(ready.untested(batch, head).values()), *lets.get("skipped", [])]
    common.write(here / "merged.json", {
        "id": batch, "head": head, "merge": commit, "by": by, "gate": gate["verdict"] if gate else None,
        "review": review["n"] if review else None, "unreviewed": unreviewed,
        "tests_edited": level.get("tests_edited", []) if level and level["head"] == head else [],
        "untested": gone + ["none, but " * (not gone) + f"code changed with no test: {lets.get('no_test')}"] * bool(lets.get("no_test")),  # they are told as old tests that went
        "gate_lists": lets.get("gate_lists"), "left_out": missing.left(batch), "after_error": WAITS, "notes": [], "at": shared.now()})
    ask.overtaken(batch)
    landed.append(batch)
    (here / land.LANDS).unlink(missing_ok=True)
    with contextlib.suppress(common.Refused):  # the next merge finds it in `main`, with its record
        land.forget()
    return commit


def _follow(merge: str | None, folder: Path) -> list[str]:
    """The owner's app, a second computer, the notes and `kit relate` get the new `main`, each where that part is here; what
    did not go well. The slow ones run on by themselves, and what they say goes to `after.log`."""
    out = []
    for words in () if common.OF else KICKS:
        try:
            if shared.part(words[0]) and (done := shared.kit(*words, timeout=60)).returncode:
                out.append(f"kit {' '.join(words)}: {shared.said(done)}")
        except OSError as e:  # it did not even start: the notes of the merge are written all the same
            out.append(f"kit {' '.join(words)}: {e}")
    for words in BUILDS:
        if shared.part(words[0]) and (merge and not common.OF or words[0] != "relate"):
            try:
                common.detach([*common.kit_cmd(), *words, *[merge] * (words[0] == "relate")], cwd=common.home(), log=folder / "after.log")
            except OSError as e:
                out.append(f"kit {' '.join(words)}: {e}")
    return out


def _after(batch: str) -> None:
    """The project's `after_merge`, outside the lock, and all that follows a merge. `main` has moved: an error is only noted,
    and `kit merge` of the merged batch runs again what did not end well. `notes`: what is left for the coordinator."""
    path, error, notes = shared.folder(batch) / "merged.json", None, []
    with contextlib.suppress(common.Held), common.lock(f"after-{batch}", 0):
        try:
            if not ((common.read(path) or {}).get("after_error") or "").startswith(DOCS) and (hook := shared.hook("after_merge")):
                with contextlib.redirect_stdout(sys.stderr):
                    hook(shared.need(batch))
                if rec := common.read(path):  # killed from here on, it owes the docs alone
                    common.write(path, {**rec, "after_error": RUNS[1]})
        except (Exception, SystemExit) as e:
            error = f"after_merge: {type(e).__name__}: {e}"[:500]
            print(f"kit: {batch} is merged; {error}", file=sys.stderr)
        if rec := common.read(path):
            try:
                notes = books.after({**shared.need(batch), "merged": rec})
            except (Exception, SystemExit) as e:
                notes = [f"{DOCS}{type(e).__name__}: {e}"[:500] + f"; once that is mended: kit merge {batch}"]
                error = error or notes[0]  # else nothing owes it any more, and its row stays for good
            notes += [f"the gate lets more pass since then: {rec['gate_lists']}"] * bool(rec.get("gate_lists"))
            notes += _follow(rec["merge"], path.parent)
            for note in notes:
                print(f"kit: {batch}: {note}", file=sys.stderr)
            rec |= {"after_error": error, "notes": notes}
            common.write(path, rec)
            closed = path.with_name("closed.json")
            if (end := common.read(closed)) and end.get("merged"):  # that copy is the one that is read
                common.write(closed, {**end, "merged": rec})
