"""`kit start`: a batch gets its record, then a lane and a builder, or a place in the queue. Every step can be run
again: the record comes first with no tree, and `kit start <id>` goes on from whatever is there."""
import re
import sys
from pathlib import Path

import common
from branch import shared, state

TAKEN = ("main", "head", "kit", "ci", "vault")  # branches, folders of `.work/` and lanes that are no batch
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
    if shared.lane(a.id).exists():
        common.refuse(f"{shared.lane(a.id)} is in the way", "another id, or move that folder")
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
    """The worktree, its links, then the record. What a killed run left is taken over: nobody has worked there yet."""
    tree, branch = shared.lane(rec["id"]), rec["branch"]
    if tree.exists():
        top = shared.git("rev-parse", "--show-toplevel", cwd=tree).stdout.strip()
        on = shared.git("branch", "--show-current", cwd=tree).stdout.strip()
        if not top or Path(top).resolve() != tree.resolve() or on != branch \
                or shared.git("reset", "-q", "--hard", cwd=tree).returncode:
            common.refuse(f"{tree} is in the way and no lane of {branch}",
                          f"move that folder away, then kit start {rec['id']}")
    else:
        tip = shared.sha(f"refs/heads/{branch}")
        if tip and not shared.in_main(tip):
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
    common.write(rec_path, {**rec, "base": shared.sha("HEAD", tree), "tree": tree.as_posix()})
