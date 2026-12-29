"""`kit start`: a batch gets its record, then a lane and a builder, or a place in the queue. Every step can be run
again: the record comes first with no tree, and `kit start <id>` goes on from whatever is there."""
import os
import re
import sys
import time
from pathlib import Path

import common
from branch import drop, records, shared, state
from plan import rows

TAKEN = ("main", "head", "kit", "ci", "vault", "docs", "app")  # branches, folders of `.work/` and lanes that are no batch
OLD = r"(report\.md|(ready|gate|level|conflict|merged|closed|review-\d+)\.json)"  # of a batch that had this id before
DEVICE = r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?"  # Windows makes no folder of such a name


def start(a) -> int:
    rec_path = shared.folder(a.id) / "batch.json"
    new = [a.title, a.brief, a.touch]
    if any(new) and not all(new):
        common.refuse("a new batch needs --title, --brief and --touch", "give all three", 2)
    if not any(new) and (a.no_spawn or a.base or a.replaces or a.goal):
        common.refuse("--from, --replaces, --goal and --no-spawn belong to a new batch", "give --title, --brief and --touch too", 2)
    common.OF = common.OF or a.of
    links = [] if common.OF else _links()
    with common.lock("start", 60):  # a neighbour's `git worktree add` may take a while
        if why := all(new) and rows.stops(a.id):
            common.refuse(f"{a.id} may not start: {why}", f'the owner\'s word on it: kit plan word "<their words>" --rows {a.id} --status ready; '
                          "or, for a plan nobody has checked: start plan-review for that pass")
        if all(new):
            _new(a, rec_path)
        elif not state.of(a.id):
            common.refuse(f"no batch {a.id}", 'kit start <id> --title "<t>" --brief <file> --touch <a,b>')
        batch = shared.need(a.id)
        if a.first:
            if batch["state"] != "queued":
                common.refuse(f"{a.id} is {batch['state']} already, it waits in no line", f"kit batch {a.id}")
            before = max((b["batch"].get("first") or 0 for b in state.batches() if b["state"] == "queued"), default=0)
            common.write(rec_path, {**batch["batch"], "first": before + 1})
            batch = shared.need(a.id)
        if batch["state"] == "queued":
            why = state.queue().get(a.id)
            if a.on and not (why or "").startswith("behind ") and (where := _away(a.id, a.on)):
                print(f"STARTED {a.id} on {where}")
                shared.tick()
                return 0
            if why:
                print(f"QUEUED {a.id}: {why}")
                shared.tick()
                return 0
            _lane(batch["batch"], rec_path, links)
        elif batch["state"] != "building":
            common.refuse(f"{a.id} is {batch['state']} already", f"kit batch {a.id}")
    rec = common.read(rec_path)
    try:
        common.engine().timer()
    except Exception as e:  # the 5-minute clock is a safety net: no reason to stop a batch
        print(f"kit: no clock for the tick: {e}", file=sys.stderr)
    if rec.get("spawn", True):
        done = shared.kit("spawn", "builder", a.id)
        if done.returncode:
            shared.tick()
            common.refuse(f"{a.id} stands at {rec['tree']}, but its builder did not start: {shared.said(done)}",
                          f"kit start {a.id}", 3 if done.returncode == 3 else 1)
    print(f"STARTED {a.id} {rec['tree']}")
    shared.tick()
    return 0


def _away(batch: str, on: str) -> str | None:
    """The machine that has begun the job, or None: then it starts here."""
    if shared.part("away"):
        from away import away
        if where := away.place(batch, on):
            return where
    print(f"kit: {on} takes no builder now, so {batch} starts here" if shared.part("away") else
          f"kit: this kit has no part for builders on other machines yet, so {batch} starts here", file=sys.stderr)
    return None


def _links() -> list[str]:
    """Checked before anything is made: a lane that lacks one runs no test and nobody sees it."""
    top, links = common.main_tree(), common.settings()["links"]
    if "links" in common.settings()["unfit"]:
        common.refuse("`links` in .kit/kit.json has a whole path, or is no list", 'name each folder from the project on, as "node_modules"')
    if missing := [x for x in links if not (top / x).is_dir()]:
        common.refuse(f"no {', '.join(missing)} in {top} to link into a lane", "install it there, then run this again")
    return links


def _new(a, rec_path: Path) -> None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,59}", a.id):
        common.refuse(f"{a.id!r} cannot name a batch", "1-60 of a-z 0-9 . _ -, the first a letter or a digit", 2)
    if a.id in TAKEN or re.fullmatch(DEVICE, a.id) or shared.git("check-ref-format", "--branch", a.id).returncode:
        common.refuse(f"{a.id} is no name git, Windows and the kit can all use", "another id", 2)
    if rec_path.is_file():
        common.refuse(f"there is a batch {a.id} already", f"another id, or kit start {a.id} to finish a queued one")
    if shared.lane(a.id).exists():
        common.refuse(f"{shared.lane(a.id)} is in the way", "another id")
    here = rec_path.parent
    if here.exists() and not here.is_dir():
        common.refuse(f"{here} is a file", "another id, or move that file if you made it")
    if old := [x.name for x in here.glob("*") if re.fullmatch(OLD, x.name)]:
        common.refuse(f"{here} holds {shared.names(sorted(old))} of an earlier batch",
                      "another id")
    base = a.base or "main"
    if not (sha := _from(base)):
        common.refuse(f"no commit {base}", "--from a job, a branch or a sha", 2)
    if _strangers(a.id, sha):
        common.refuse(f"no branch or job of ours holds {base}: it is a stranger's, or it was dropped", "a pull request: kit pulls look <n>, then kit pulls take <n> --words \"<the owner's words>\"; one of ours: name the job or the branch that holds it", 2)
    brief = common.read(a.brief)
    if not (brief or "").strip():
        common.refuse(f"no text in {a.brief}", "write the brief first")
    touch = [_path(x) for x in a.touch.split(",") if x.strip()]
    if not touch:
        common.refuse("--touch names nothing", "the folders and files the batch may change", 2)
    if a.replaces and not state.of(a.replaces):
        common.refuse(f"--replaces {a.replaces}: no such batch", "kit batch lists them", 2)
    if a.goal and not re.fullmatch(r"\w[\w.-]{0,39}", a.goal):
        common.refuse(f"--goal {a.goal!r} is not one word", "one word, the same for each batch of that goal", 2)
    if a.no_spawn:  # it never queues
        others = [b for b in state.batches() if b["below"] not in ("merged", "closed")]
        if why := state.overlap(touch, others, common.OF):
            common.refuse(f"{a.id} would wait {why}", "run this again when that one is merged")
    target = rec_path.with_name("brief.md")
    if common.read(target) not in (None, brief):
        common.refuse(f"there is another {target} already", "another id, or move that file if you made it")
    if not target.is_file():
        common.write(target, brief)
    drop.aside(a.id)
    common.write(rec_path, {
        "id": a.id, "kind": "build", "plan": None, "title": a.title, "branch": a.id, "base": None, "tree": None,
        "touch": touch, **records.stamp(), "from": base, **({"spawn": False} if a.no_spawn else {}),
        **({"of": common.OF} if common.OF else {}), **({"replaces": a.replaces} if a.replaces else {}), **({"goal": a.goal} if a.goal else {}),
        "chat": os.environ.get("OPENCODE_SESSION_ID")})  # which chat started it, if one did


def _from(name: str) -> str | None:
    """The commit that a job begins at: another job has no branch, so its id means where that one stands."""
    return shared.sha(name) or (shared.tip(b) if re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,59}", name) and (b := state.of(name)) else None)


def _held(sha: str, cwd=None) -> bool:
    return bool(shared.told("for-each-ref", "--count=1", "--contains", sha, "--format=%(refname)", "refs/heads", "refs/remotes", "refs/tags", cwd=cwd).strip())


def ours(sha: str, cwd=None) -> bool:
    """For `kit gate run`: a branch, a tag or an open job holds this commit, also an earlier one of that job. A pull request that was taken is a job.
    Only jobs of the same repository, the project's or the hidden folder's: git knows no commit of the other one."""
    jobs = (b for b in state.batches() if b["below"] not in ("merged", "closed") and (b["batch"] or {}).get("of") == common.OF)
    return _held(sha, cwd) or any((tip := shared.tip(b)) and shared.within(sha, tip) for b in jobs)


def _strangers(job: str, sha: str) -> bool:
    """A commit that no branch, tag or job of ours holds: somebody fetched it by hand, or it was dropped. `kit pulls take` wrote this job and this commit down before."""
    if _held(sha):
        return False
    if any(shared.tip(b) == sha for b in state.batches() if b["below"] != "closed"):  # a job is on no branch
        return False
    took = [x.get("taken") or {} for x in (common.read(common.work() / "kit" / "pulls.json") or {}).values()]
    return (job, sha) not in [(x.get("job"), x.get("head")) for x in took]


def _path(text: str) -> str:
    path = text.strip().replace("\\", "/")
    if re.match(r"/|[A-Za-z]:", path) or ".." in path.split("/"):
        common.refuse(f"--touch {text.strip()} is no path inside the project", "a path from its root", 2)
    return path.removeprefix("./") or "."


def _lane(rec: dict, rec_path: Path, links: list[str]) -> None:
    """The worktree, on no branch: nothing of a job shows among the project's refs or goes along with a push. Its links, then the
    record."""
    tree = shared.lane(rec["id"])
    if tree.exists() and not (tree.is_dir() and not any(tree.iterdir())):
        _take_over(tree, f"kit start {rec['id']}")
    else:
        done = shared.git("worktree", "add", "-q", "-f", "-f", "--detach", tree, _from(rec["from"]) or rec["from"])
        if done.returncode:
            common.refuse(f"no lane at {tree}: {shared.said(done)}", f"see git's message, then kit start {rec['id']}")
    for rel in links:
        if shared.is_link(tree / rel):
            continue
        if (tree / rel).exists():
            common.refuse(f"{tree / rel} is a folder of the branch, no place for a link",
                          'take it out of "links" in .kit/kit.json, by `kit own`')
        shared.link(common.main_tree() / rel, tree / rel)
    shared.keep_out(tree, links)
    common.write(rec_path, {**rec, "base": shared.sha("HEAD", tree), "tree": tree.as_posix()})


def _take_over(tree: Path, again: str) -> None:
    """A lane that is there already: a killed start left it, or someone made it and may have worked in it. What is not
    committed there is a refusal, and nothing that is there gets written over."""
    top = shared.git("rev-parse", "--show-toplevel", cwd=tree).stdout.strip() if tree.is_dir() else ""
    head = shared.sha("HEAD", tree) if top else None
    if not head or Path(top).resolve() != tree.resolve() or common.main_tree(tree) != common.main_tree() \
            or shared.git("branch", "--show-current", cwd=tree).stdout.strip():
        common.refuse(f"{tree} is in the way and no lane of {tree.name}", f"whoever made that folder moves it away, else the owner; then {again}")
    index, lock = (tree / shared.told("rev-parse", "--git-path", x, cwd=tree).strip() for x in ("index", "index.lock"))
    if lock.exists():
        if time.time() - lock.stat().st_mtime < shared.GIT_S:
            common.refuse(f"git is at work in {tree}, or was killed there", f"{again} in {shared.GIT_S // 60} minutes",
                          3)
    staged = shared.told("diff", "--cached", "--name-only", "-z", "--no-renames", "--ignore-submodules=none", "HEAD",
                         cwd=tree).split("\0") if index.exists() else []  # git writes its first index last
    odd = shared.unsaved(tree, head)
    begun = [] if index.exists() else [x for x in odd if (tree / x).is_file() and not (tree / x).stat().st_size
                                       and not shared.git("cat-file", "-e", f"{head}:{x}").returncode]
    if work := sorted({x for x in staged if x} | set(odd) - set(begun)):
        common.refuse(f"{tree} is there already, with work that is not committed: {shared.names(work)}",
                      f"commit it there, then {again}")
    for path in (lock, *(tree / x for x in begun)):  # `begun`: a file of the commit, still empty when git was killed
        path.unlink(missing_ok=True)
    if shared.dirty(tree):  # files are missing: neither call touches one that is there
        shared.told("reset", "-q", cwd=tree)
        shared.git("checkout-index", "-a", "-q", cwd=tree)
        if left := shared.dirty(tree):
            common.refuse(f"{tree} lacks {shared.names(left)}, and git cannot write them", f"see to it, then {again}")
    shared.git("worktree", "unlock", tree)  # git locks a lane it has not finished
