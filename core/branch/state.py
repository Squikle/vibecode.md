"""The state of every batch and of `main`, computed from the records and git, never stored. Reads only.

`judge` is the state table: the first line that holds. A record of another head than the ready one does not count.
"""
import contextlib
import re
import time
from datetime import datetime
from pathlib import Path

import common
from branch import asks, merge_gate, records
from branch.merge_gate import MODES, PASS

GRACE_S = 120  # from `kit ready` until its gate must have written gate.json
LONE, LANDED = "-lone", "-merged"  # ends the name that a bundle gives a commit, for a job's own name stands in it too: only the log of the job's folder named it; `main` has its work
AGAIN_S = 0.2  # before the second look at a record that could not be read
RECORDS = ("batch", "ready", "gate", "level", "conflict", "merged", "closed", "review-1")
FILLS = ("building", "red", "changes", "conflict")  # a builder works; a stopped batch frees its slot
OWES = {  # state: (role, the command that ends its job)
    **{state: ("builder", "kit ready {id}") for state in FILLS},
    "checking": ("reviewer", "kit review {id} --head {head} --verdict ready|changes --file <review.md>"),
}
def batches(now: float | None = None) -> list[dict]:
    """Every batch as `of` gives it, closed ones too, the oldest first."""
    return _load(_folders(), now)


def of(batch: str, now: float | None = None) -> dict | None:
    """One batch, or None when there is none of that id. The README lists the keys."""
    folder = common.work() / batch
    return _load([folder], now)[0] if _holds(folder) else None


def startable(batch: str) -> bool:
    return queue().get(batch, "not queued") is None


def queue(every: list[dict] | None = None) -> dict[str, str | None]:
    """Each queued batch in the order they start (`_line`): None when it may start now, else why it waits. An earlier one
    that may start takes its slot first; one that the backlog holds back lets the others pass."""
    every = batches() if every is None else every
    limit = common.owner("builders")
    free = limit - sum(b["state"] in FILLS and b["batch"].get("spawn", True) for b in every)
    ahead = [b for b in every if b["tree"] and b["below"] not in ("merged", "closed")]
    halted = [b for b in ahead if b["state"] == "stopped"]
    out = {}
    waiting, stops = _line([b for b in every if b["state"] == "queued"])
    from tick import limit as used  # the tick reads this file
    near = None
    if waiting:
        with contextlib.suppress(Exception):  # no number, then: the breaker asks here too, and it must go on
            near = used.stops()
    for b in waiting:
        if why := stops(b["id"]):
            out[b["id"]] = why
            continue
        slot = b["batch"].get("spawn", True)
        why = overlap(b["touch"], ahead, b["batch"].get("of"))
        if not why and slot and free < 1:
            why = f"no free slot of {limit}"
        if not why and slot and near:
            why = near
        out[b["id"]] = why
        free -= slot and not why
        if not overlap(b["touch"], halted, b["batch"].get("of")):  # else it waits for nobody knows how long: what it would touch is free
            ahead.append(b)
    return out


def _line(waiting: list[dict]):
    """(the queued batches in the order they start, what the backlog says against one). First those of `kit start --first`, the
    newest word first. Then those with a row, in the backlog's order; one without a row keeps the place its age gives it."""
    if not waiting:
        return [], None
    from plan import rows  # it reads this file too
    try:
        order = {name: n for n, name in enumerate(rows.order())}
        held = {b["id"]: rows.stops(b["id"]) for b in waiting}
    except (common.Refused, OSError, ValueError):  # a backlog that cannot be read: by age, as without one
        order, held = {}, {}
    known = iter(sorted((b for b in waiting if b["id"] in order), key=lambda b: order[b["id"]]))
    out = [next(known) if b["id"] in order else b for b in waiting]
    return sorted(out, key=lambda b: -(b["batch"].get("first") or 0)), held.get


def overlap(touch: list[str], others: list[dict], of: str | None = None) -> str | None:
    """The first of `others` in the same repository that touches one path with `touch`: whole path parts, any case."""
    for other in (x for x in others if (x["batch"] or {}).get("of") == of):
        for mine in touch:
            for theirs in other["touch"]:
                a, b = _parts(mine), _parts(theirs)
                if a[:len(b)] == b[:len(a)]:
                    return f"behind {other['id']}: both touch {mine if len(a) >= len(b) else theirs}"
    return None


def bundle(batch: str) -> Path:
    """The file with what `kit drop` keeps of a job's own commits: they hang on no branch. It lies where no agent may delete. An
    older kit had it in the job's own folder: it counts there until a `kit drop` moves it."""
    new, old = common.work() / "kit/kept" / f"{batch}.bundle", common.work() / batch / "commits.bundle"
    return old if old.is_file() and not new.is_file() else new


def unmerged(every: list[dict] | None = None) -> dict[str, str]:
    """{id: head} of each closed batch with commits that `main` lacks, kept in its bundle: nobody forgets them."""
    every = batches() if every is None else every
    return {b["id"]: b["closed"]["kept_at"] for b in every if b["state"] == "closed" and (b["closed"] or {}).get("kept_at")
            and bundle(b["id"]).is_file() and not _within(b["closed"]["kept_at"], "refs/heads/main")}


def nobodys(every: list[dict]) -> dict[str, str]:
    """What each bundle holds whose job has no record any more, and `main` may lack: {the name of the file: head}. "?": git cannot read
    it. One taken back is told once, when its job ends."""
    out, ids = {}, {b["id"] for b in every}
    for path in sorted((common.work() / "kit/kept").glob("*.bundle")):
        if path.stem in ids:
            continue
        rows = [x.split() for x in (_git("bundle", "list-heads", str(path)) or "? ?").splitlines()]
        if lacks := [x for x, name in rows if not name.endswith((LONE, LANDED)) and not any(_within(x, "refs/heads/main", at) for at in {common.project(), common.home()})]:
            out[path.stem] = lacks[0]
    return out


def head(batch: dict) -> str | None:
    """The commit that the folder of this job stands at, by git's own file where that says it. None: it has no folder."""
    if not batch.get("tree") or not (file := Path(batch["tree"]) / ".git").is_file():
        return None  # in a folder that lost its `.git`, git would answer for the repository around it
    try:
        said = (Path(batch["tree"]) / file.read_text("utf-8").split("gitdir:", 1)[1].strip() / "HEAD").read_text("utf-8").strip()
    except (OSError, IndexError):
        return None
    if re.fullmatch(r"[0-9a-f]{40,64}", said):
        return said
    done = common.run(["git", "rev-parse", "-q", "--verify", "HEAD^{commit}"], 60, cwd=batch["tree"])  # somebody made a branch there
    return done.stdout.strip() or None


def unheard(batch: str) -> list[dict]:
    """The questions about this job that the owner answered with other words since its last `kit ready` (`view/ask.py`)."""
    path = common.work() / "kit" / "asks.json"
    try:
        asks = common.read(path) or []
    except common.Refused as e:
        e.path = path                                       # what stops the job names that file
        raise
    return [a for a in asks if isinstance(a, dict) and a.get("unheard") and a.get("batch") == batch]


def main() -> dict:
    """`red`: the newest finished gate's sha when it is red. `covered`: how far passed gates reach without a gap.
    `lost`: the last gate ended with no result. `stop`: why `main-gate.json` cannot be used; `red` is unknown then, and
    `lost` has a new gate write the file again. `behind`: with `ship` set to `request`, the server's `main` has what ours
    lacks (`kit pull`)."""
    path = common.work() / "kit" / "main-gate.json"
    shipped = _shipped()
    behind = common.owner("ship") == "request" and bool(shipped) and not _within(shipped, "refs/heads/main")
    none = {"red": None, "running": False, "covered": shipped, "shipped": shipped, "ship_error": None, "lost": False,
            "head": None, "since": None, "stop": None, "behind": behind}
    for last in (False, True):
        try:
            return {**none, **_main(path, shipped)}
        except records.UNREADABLE as e:
            if last:
                tip = common.git("rev-parse", "refs/heads/main", cwd=common.project())
                stop = _reason(e, path)
                running = common.locked(f"check-main-{tip[:8]}")
                return {**none, "running": running, "lost": not running, "head": tip, "since": stop["at"], "stop": stop}
            time.sleep(AGAIN_S)


def _main(path, shipped: str | None) -> dict:
    rec = records.read(path, "main-gate")
    if not rec:
        return {}
    head = rec["head"]
    running = common.locked(f"check-main-{head[:8]}")
    rec = records.read(path, "main-gate")  # again: a gate that ended just before that look has written its end by now
    running = running or rec["head"] != head
    done = rec["done"]  # the newest last
    return {"red": done[-1]["head"] if done and done[-1]["verdict"] not in PASS else None, "running": running,
            "covered": _covered([d for d in done if d["verdict"] in PASS], shipped), "ship_error": rec["ship_error"],
            "lost": not running and all(d["head"] != rec["head"] for d in done), "head": rec["head"],
            "since": rec["at"]}


def judge(r: dict, now: float) -> tuple[str, str]:
    """(state, since) of an open batch's records, a stop left out: `_one` lays it over."""
    if r["merged"]:
        return "merged", r["merged"]["at"]
    if not r["batch"]["tree"]:
        return "queued", r["batch"]["at"]
    ready = r["ready"]
    if not ready:
        return "building", _begun(r["batch"])
    if r["tip"] not in (None, ready["head"]):  # a folder deleted by hand has not moved
        return "building", r["tip_at"]
    if r["asked"]:  # at `kit ready` no number was open: this one came after it, and nobody may merge it away
        return "building", r["asked"]
    if r["conflict"]:
        return "conflict", r["conflict"]["at"]
    gate, gate_at = _gate(r, now)
    if gate == "red":
        return "red", gate_at
    if r["review"] and r["review"]["verdict"] != "ready":
        return "changes", r["review"]["at"]
    if gate == "lost":
        return "gate-lost", gate_at
    if gate == "running" or r["review_owed"]:
        return "checking", ready["at"]
    if r["reworded"]:  # nobody judged the report as it is now: `kit ready` hands it in
        return "building", r["reworded"]
    return "mergeable", max(gate_at, r["review"]["at"] if r["review"] else ready["at"])


def _begun(batch: dict) -> str:
    """When its lane was made. `at` is when the batch was asked for, and it may have waited in the queue since."""
    made = Path(batch["tree"]) / ".git"  # a file in a worktree. A folder's time moves with each git command
    return max(batch["at"], records.written(made), key=records.seconds) if made.is_file() else batch["at"]


def _gate(r: dict, now: float) -> tuple[str, str]:
    """passed, red, running or lost, and since when. A result that counts holds however its wrapper ended; a red one
    only when it is newer than the last start, as a held or stopped gate writes none."""
    gate, result, ready = r["gate"], r["result"], r["ready"]
    ended = records.iso(result["at"]) if result else ""
    if result and result["verdict"] in PASS:
        return "passed", ended
    if result and result["verdict"] == "NEW-RED" and (not gate or result["at"] >= records.seconds(gate["at"])):
        return "red", ended
    if not gate:
        return ("running" if now - records.seconds(ready["at"]) < GRACE_S else "lost"), ready["at"]
    if gate["exit"] == 6:  # the gate's precheck
        return "red", gate["at"]
    return ("running" if r["held"] else "lost"), gate["at"]


def _load(folders: list, now: float | None) -> list[dict]:
    """The oldest first. A record that cannot be read stops its own batch and no other: no reader goes blind."""
    now = datetime.now().timestamp() if now is None else now
    out, broken = {}, {}
    for last in (False, True):
        for folder in list(broken) if last else folders:
            try:
                out[folder] = _one(folder, now)
                broken.pop(folder, None)
            except records.UNREADABLE as e:
                broken[folder] = e
        if not broken:
            break
        if not last:
            time.sleep(AGAIN_S)  # the gate writes its result in place: half a file may be whole a moment later
    for folder, e in broken.items():
        out[folder] = _stopped(folder, e)

    def age(folder):  # two of one second: the file written first
        rec, path = out[folder]["batch"], folder / "batch.json"
        return str((rec or {}).get("at")), path.stat().st_mtime_ns if path.is_file() else 0, folder
    return [out[f] for f in sorted(out, key=age)]


def _one(folder, now: float) -> dict:
    if (folder / "closed.json").is_file():  # the end, whatever else the folder holds
        closed = records.whole(folder / "closed.json", "closed") or {}
        r = _records(**{k: _kept(folder, closed, k) for k in ("batch", "merged")}, closed=closed)
        return _row(folder, r, "closed", r["closed"].get("at") or records.written(folder / "closed.json"))
    batch, kit = records.read(folder / "batch.json", "batch"), common.work() / "kit"
    if not batch:
        raise records.Broken(folder, "a batch that lost its batch.json; its other records are there")
    r = _records(batch=batch, merged=records.read(folder / "merged.json", "merged"))
    if not r["merged"] and batch["tree"]:
        r["tip"], r["ready"] = head(batch), records.read(folder / "ready.json", "ready")
        if r["ready"] and r["tip"] in (None, r["ready"]["head"]):
            _at_head(r, folder)
        elif r["ready"]:
            r["tip_at"] = records.iso(int(common.git("log", "-1", "--format=%ct", r["tip"], cwd=batch["tree"])))
    below, since = judge(r, now)
    if below == "mergeable" and (new := unheard(batch["id"])):  # else it goes in without what the owner said
        below, since, r["unheard"] = "building", max(a["closed_at"] for a in new), new
    row = _row(folder, r, below, since)
    stop = records.entry(kit / "state.json", "stopped", batch["id"], {"mark": str, "state": str, "why": str, "at": str})
    if stop and (stop["mark"], stop["state"]) == (row["mark"], below):
        row |= {"state": "stopped", "since": stop["at"], "owes": None, "stop": stop}
    return row


def _kept(folder, closed: dict, kind: str) -> dict | None:
    """The record as `kit drop` put it into `closed.json`: closed batches pile up, one read each. Else its own file."""
    rec = closed.pop(kind, "not there")
    if rec is None or records.fits(rec, records.NEEDS[kind]):
        return rec
    return records.whole(folder / f"{kind}.json", kind)


def _records(**some) -> dict:
    return {**dict.fromkeys(("batch", "ready", "gate", "result", "review", "level", "conflict", "merged", "closed",
                             "tip", "tip_at", "held", "reworded", "unheard", "asked")), "review_owed": False, **some}


def _row(folder, r: dict, state: str, since: str) -> dict:
    batch = r["batch"] or {"id": folder.name, "title": folder.name, "branch": folder.name, "tree": None, "touch": [],
                           "base": None}
    head = (r["merged"] or {}).get("head") or r["tip"] or (r["ready"] or {}).get("head")
    role, command = OWES.get(state, (None, ""))
    return {
        **{k: batch[k] for k in ("id", "title", "branch", "tree", "touch")}, "state": state, "below": state,
        "since": since, "head": head, "mark": head or "-", "base": (r["ready"] or batch)["base"],
        "round": (r["ready"] or {}).get("round", 1), "level": (r["level"] or {}).get("level"),
        "review_owed": r["review_owed"], "owes": (role, command.format(id=batch["id"], head=head))
        if role and (state != "checking" or r["review_owed"]) else None, "stop": None,
        **{k: r[k] for k in ("batch", "ready", "gate", "result", "review", "conflict", "merged", "closed", "unheard")}}


def _stopped(folder, e: Exception) -> dict:
    """A batch with a record that cannot be read. Computed, never stored: it ends once the file is good."""
    r = _records(batch=records.whole(folder / "batch.json", "batch"))
    r["tip"] = head(r["batch"] or {})
    stop = _reason(e, folder)
    row = _row(folder, r, "stopped", stop["at"])
    return {**row, "stop": {"mark": row["mark"], "state": "stopped", **stop}}


def _reason(e: Exception, path) -> dict:
    """What a stop says: the file, its error, and when it was written."""
    path = getattr(e, "path", path)
    return {"why": str(e) if str(path) in str(e) else f"{path}: {type(e).__name__} {e}", "at": records.written(path)}


def _at_head(r: dict, folder) -> None:
    """The records that count only for the ready head."""
    head, lock = r["ready"]["head"], f"check-{r['batch']['id']}-{r['ready']['head'][:8]}"
    # Before the records: `kit check` writes its end, then frees the lock. The other way round a gate that ends in
    # between would look lost.
    r["held"] = common.locked(lock)
    for kind in ("gate", "level", "conflict"):
        rec = records.read(folder / f"{kind}.json", kind)
        r[kind] = rec if rec and rec["head"] == head else None
    if r["gate"] and r["gate"]["exit"] is None and not r["held"]:
        r["held"] = common.locked(lock)  # it may have begun after the look
    r["result"] = counted(head, r["held"], r["ready"]["base"])
    found = [records.read(p, "review") for p in folder.glob("review-*.json")
             if re.fullmatch(r"review-\d+\.json", p.name)]
    answered = r["ready"].get("answers") or 0  # the report is new since that review: it wants another look
    r["review"] = max((x for x in found if of_this(x, r["ready"]) and x["n"] > answered), key=lambda x: x["n"], default=None)
    level = r["level"] or {}
    r["review_owed"] = not r["review"] and (answered > 0 or level.get("level") != "quick" or bool(level.get("fixed")))
    r["asked"] = max((f"{x['at'].replace(' ', 'T')}:00" for x in asks.open_(folder.name)), default=None)
    if r["ready"].get("report") not in (None, records.report(folder)):  # None: an older kit handed it in
        r["reworded"] = records.written(folder / "report.md") if (folder / "report.md").is_file() else r["ready"]["at"]


def result(head: str, held: bool = False) -> dict | None:
    """The gate's own JSON of `head`, when it is of that very commit, of a whole gate and of the newest one. Half a file
    while its gate lives (`held`) is no result yet."""
    if not merge_gate.newest(common.work() / "ci", head):
        return None
    try:
        found = records.read(common.work() / "ci" / f"{head[:8]}.json", "result")
    except records.Broken:
        if held:
            return None
        raise
    return found if found and found["sha"] == head and found["mode"] in MODES else None


def moved(batch: str) -> tuple[str, str]:
    """(why, fix) when git names another merge base with `main` than the one all looked from, or two of them."""
    return f"{batch}: its base moved, so its gate, level and review looked at something else", f"the builder of {batch} (you, if it is yours) runs git merge main in its lane, then kit ready {batch}"


def based(ready: dict | None, head: str, of: str | None = None) -> str:
    """Where every look at `head` begins: the base it was handed in from, also when `main` holds more of it since. Before
    that its merge base with `main`, that of the repository whose job it is (`of`)."""
    if ready and ready["head"] == head:
        return ready["base"]
    return common.run(["git", "merge-base", "refs/heads/main", head], 60, cwd=common.main_checkout(common.place(of))).stdout.strip()


def of_this(review: dict, ready: dict) -> bool:
    """A review of what is handed in: that commit, looked at from that base. An older kit wrote no base."""
    return review["head"] == ready["head"] and review.get("base") in (None, ready.get("base", review.get("base")))


def counted(head: str, held: bool = False, base: str = "") -> dict | None:
    """`result`, but a pass that did not look from `base` (`based`) is none: the gate runs again."""
    found = result(head, held)
    if not found or found["verdict"] not in PASS:
        return found
    # in `main` already, or no commit git knows: nothing to compare
    return found if base in ("", head) or not merge_gate.counts(found, base) else None


def _folders() -> list:
    return [p for p in common.work().glob("*") if _holds(p)]


def _holds(folder) -> bool:
    """A batch, also one whose batch.json is gone: another record in its folder gives it away."""
    return any((folder / f"{kind}.json").is_file() for kind in RECORDS)


def _shipped() -> str | None:
    """The server's `main`; joined with what of ours it squashed, once `kit pull` has found that and ours holds it. A pull
    that could not land leaves a join of its own, and one that a batch took in before stays the one that counts."""
    there, join = ((_git("rev-parse", "-q", "--verify", f"{ref}^{{commit}}") or "").strip() or None
                   for ref in ("refs/remotes/origin/main", "refs/kit/server"))
    return join if there and join and _within(there, join) and _within(join, "refs/heads/main") else there


def _within(old: str, new: str, at=None) -> bool:
    return _git("merge-base", "--is-ancestor", old, new, at=at) is not None


def _covered(passed: list[dict], shipped: str | None) -> str | None:
    if not passed:
        return shipped
    line = {sha: n for n, sha in enumerate((_git("rev-list", "--first-parent", "-n", "2000", "refs/heads/main")
                                            or "").split())}

    def holds(new, old) -> bool:
        """`old` lies in `new`: read off main's own line, asked of git only for a commit beside it."""
        if new in line and old in line:
            return line[new] <= line[old]
        return _within(old, new)

    covered, before = shipped or passed[0]["head"], None
    while covered != before:  # until no gate reaches further, whatever their order
        before = covered
        for gate in passed:
            if gate["base"] and gate["head"] != covered and holds(covered, gate["base"]) \
                    and holds(gate["head"], covered):
                covered = gate["head"]
    return covered


def _git(*args: str, at=None) -> str | None:
    """Its output in the project, or None when it failed."""
    done = common.run(["git", *args], 60, cwd=at or common.project())
    return done.stdout if done.returncode == 0 else None


def _parts(path: str) -> list[str]:
    return [p for p in path.replace("\\", "/").casefold().split("/") if p not in ("", ".")]
