"""`kit start`: a batch gets its record, then a lane and a builder, or a place in the queue. Every step can be run
again: the record comes first with no tree, and `kit start <id>` goes on from whatever is there."""
import re
import sys
import time
from pathlib import Path

import common
from branch import shared, state

TAKEN = ("main", "head", "kit", "ci", "vault")  # branches, folders of `.work/` and lanes that are no batch
OLD = r"(report\.md|(ready|gate|level|conflict|merged|closed|review-\d+)\.json)"  # of a batch that had this id before
DEVICE = r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?"  # Windows makes no folder of such a name


def start(a) -> int:
    rec_path = shared.folder(a.id) / "batch.json"
    new = [a.title, a.brief, a.touch]
    if any(new) and not all(new):
        common.refuse("a new batch needs --title, --brief and --touch", "give all three", 2)
    if not any(new) and (a.no_spawn or a.base):
        common.refuse("--from and --no-spawn belong to a new batch", "give --title, --brief and --touch too", 2)
    links = _links()
    with common.lock("start", 60):  # a neighbour's `git worktree add` may take a while
        if all(new):
            _new(a, rec_path)
        elif not rec_path.is_file():
            common.refuse(f"no batch {a.id}", 'kit start <id> --title "<t>" --brief <file> --touch <a,b>')
        batch = shared.need(a.id)
        if batch["state"] == "queued":
            if why := state.queue().get(a.id):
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
                          f"kit start {a.id}")
    print(f"STARTED {a.id} {rec['tree']} on {rec['branch']}")
    shared.tick()
    return 0


def _links() -> list[str]:
    """Checked before anything is made: a lane that lacks one runs no test and nobody sees it."""
    top, links = common.main_tree(), common.settings()["links"]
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
    if shared.sha(f"refs/heads/{a.id}"):
        common.refuse(f"there is a branch {a.id} already", "another id")
    if below := shared.told("for-each-ref", "--count=1", "--format=%(refname:short)", f"refs/heads/{a.id}/").strip():
        common.refuse(f"there is a branch {below}, and git keeps none beside it", "another id")
    if shared.lane(a.id).exists():
        common.refuse(f"{shared.lane(a.id)} is in the way", "another id, or move that folder")
    here = rec_path.parent
    if here.exists() and not here.is_dir():
        common.refuse(f"{here} is a file", "another id, or move that file")
    if old := [x.name for x in here.glob("*") if re.fullmatch(OLD, x.name)]:
        common.refuse(f"{here} holds {shared.names(sorted(old))} of an earlier batch",
                      "another id, or move that folder")
    base = a.base or "main"
    if not shared.sha(base):
        common.refuse(f"no commit {base}", "--from a branch or a sha", 2)
    brief = common.read(a.brief)
    if not (brief or "").strip():
        common.refuse(f"no text in {a.brief}", "write the brief first")
    touch = [_path(x) for x in a.touch.split(",") if x.strip()]
    if not touch:
        common.refuse("--touch names nothing", "the folders and files the batch may change", 2)
    if a.no_spawn:  # it never queues
        others = [b for b in state.batches() if b["below"] not in ("merged", "closed")]
        if why := state.overlap(touch, others):
            common.refuse(f"{a.id} would wait {why}", "run this again when that one is merged")
    target = rec_path.with_name("brief.md")
    if common.read(target) not in (None, brief):
        common.refuse(f"there is another {target} already", "another id, or move that file")
    if not target.is_file():
        common.write(target, brief)
    common.write(rec_path, {
        "id": a.id, "kind": "build", "plan": None, "title": a.title, "branch": a.id, "base": None, "tree": None,
        "touch": touch, "at": shared.now(), "from": base, **({"spawn": False} if a.no_spawn else {})})


def _path(text: str) -> str:
    path = text.strip().replace("\\", "/")
    if re.match(r"/|[A-Za-z]:", path) or ".." in path.split("/"):
        common.refuse(f"--touch {text.strip()} is no path inside the project", "a path from its root", 2)
    return path.removeprefix("./") or "."


def _lane(rec: dict, rec_path: Path, links: list[str]) -> None:
    """The worktree, its links, then the record."""
    tree, branch = shared.lane(rec["id"]), rec["branch"]
    if tree.exists() and not (tree.is_dir() and not any(tree.iterdir())):
        _take_over(tree, branch, f"kit start {rec['id']}")
    else:
        tip = shared.sha(f"refs/heads/{branch}")
        if tip and not shared.in_main(tip) \
                and shared.git("merge-base", "--is-ancestor", tip, rec["from"]).returncode:
            common.refuse(f"there is a branch {branch} with commits of its own",
                          f"rename it, then kit start {rec['id']}")
        what = ["-f", "-f", tree, branch] if tip else ["-b", branch, tree, rec["from"]]
        done = shared.git("worktree", "add", "-q", *what)
        if done.returncode:
            common.refuse(f"no lane at {tree}: {shared.said(done)}", f"see git's message, then kit start {rec['id']}")
    for rel in links:
        if shared.is_link(tree / rel):
            continue
        if (tree / rel).exists():
            common.refuse(f"{tree / rel} is a folder of the branch, no place for a link",
                          'take it out of "links" in .kit/kit.json')
        shared.link(common.main_tree() / rel, tree / rel)
    _keep_out(tree, links)
    common.write(rec_path, {**rec, "base": shared.sha("HEAD", tree), "tree": tree.as_posix()})


def _keep_out(tree: Path, links: list[str]) -> None:
    """`git add -A` must not commit a link: one that no rule names gets a line in git's own list of this repository."""
    if new := [f"/{x}" for x in links if shared.git("check-ignore", "-q", x, cwd=tree).returncode == 1]:
        rules = Path(shared.told("rev-parse", "--path-format=absolute", "--git-path", "info/exclude", cwd=tree).strip())
        old = common.read(rules) or ""
        common.write(rules, old + ("\n" if old and not old.endswith("\n") else "") + "\n".join(new) + "\n")


def _take_over(tree: Path, branch: str, again: str) -> None:
    """A lane that is there already: a killed start left it, or someone made it and may have worked in it. What is not
    committed there is a refusal, and nothing that is there gets written over."""
    top = shared.git("rev-parse", "--show-toplevel", cwd=tree).stdout.strip() if tree.is_dir() else ""
    head = shared.sha("HEAD", tree) if top else None
    if not head or Path(top).resolve() != tree.resolve() \
            or shared.git("branch", "--show-current", cwd=tree).stdout.strip() != branch:
        common.refuse(f"{tree} is in the way and no lane of {branch}", f"move that folder away, then {again}")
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
