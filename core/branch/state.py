"""The state of every batch and of `main`, computed from the records and git, never stored. Reads only.

`judge` is the state table: the first line that holds. A record of another head than the ready one does not count.
"""
import re
import time
from datetime import datetime

import common

PASS = ("GREEN", "KNOWN-RED")
MODES = ("auto", "all")  # a hand-picked `--parts` or an `--only` run is no gate of the head
GRACE_S = 120  # from `kit ready` until its gate must have written gate.json
AGAIN_S = 0.2  # before the second look at a record that could not be read
FILLS = ("building", "red", "changes", "conflict")  # a builder works; a stopped batch frees its slot
OWES = {  # state: (role, the command that ends its job)
    **{state: ("builder", "kit ready {id}") for state in FILLS},
    "checking": ("reviewer", "kit review {id} --head {head} --verdict ready|changes --file <review.md>"),
}
TIME, MAYBE = "a time", (str, type(None))
NEEDS = {  # the keys a record cannot be used without, and what each holds
    "batch": {"id": str, "title": str, "branch": str, "base": MAYBE, "tree": MAYBE, "touch": [str], "at": TIME},
    "ready": {"base": str, "head": str, "round": int, "needs_yes": [str], "at": TIME},
    "gate": {"head": str, "at": TIME, "exit": (int, type(None)), "line": str},
    "result": {"sha": str, "at": (int, float), "verdict": str, "mode": str},
    "review": {"n": int, "head": str, "verdict": str, "at": TIME},
    "level": {"head": str, "level": str},
    "conflict": {"head": str, "files": [str], "at": TIME},
    "merged": {"head": str, "merge": str, "at": TIME},
    "closed": {"as": str, "at": TIME},
    "main-gate": {"head": str, "at": TIME, "exit": (int, type(None)), "ship_error": MAYBE,
                  "done": [{"head": str, "base": MAYBE, "verdict": str}]},
}


def batches(now: float | None = None) -> list[dict]:
    """Every batch as `of` gives it, closed ones too, the oldest first."""
    return _load(_folders(), now)


def of(batch: str, now: float | None = None) -> dict | None:
    """One batch, or None when there is none of that id. The README lists the keys."""
    folder = common.work() / batch
    return _load([folder], now)[0] if (folder / "batch.json").is_file() else None


def startable(batch: str) -> bool:
    return queue().get(batch, "not queued") is None


def queue(every: list[dict] | None = None) -> dict[str, str | None]:
    """Each queued batch, the oldest first: None when it may start now, else why it waits. An older one that may start
    takes its slot first."""
    every = batches() if every is None else every
    limit = common.owner("builders")
    free = limit - sum(b["state"] in FILLS and b["batch"].get("spawn", True) for b in every)
    ahead = [b for b in every if b["tree"] and b["below"] not in ("merged", "closed")]
    out = {}
    for b in every:
        if b["state"] != "queued":
            continue
        slot = b["batch"].get("spawn", True)
        why = overlap(b["touch"], ahead)
        if not why and slot and free < 1:
            why = f"no free slot of {limit}"
        out[b["id"]] = why
        free -= slot and not why
        ahead.append(b)
    return out


def overlap(touch: list[str], others: list[dict]) -> str | None:
    """The first of `others` that touches one path with `touch`: whole path parts, any case."""
    for other in others:
        for mine in touch:
            for theirs in other["touch"]:
                a, b = _parts(mine), _parts(theirs)
                if a[:len(b)] == b[:len(a)]:
                    return f"behind {other['id']}: both touch {mine if len(a) >= len(b) else theirs}"
    return None


def unmerged(every: list[dict] | None = None) -> dict[str, str]:
    """{id: head} of each closed batch whose branch still holds commits that `main` lacks: nobody forgets them."""
    refs = common.git("for-each-ref", "--no-merged", "refs/heads/main", "--format=%(objectname) %(refname)",
                      "refs/heads", cwd=common.main_checkout()).splitlines()
    left = {ref.removeprefix("refs/heads/"): sha for sha, ref in (x.split(" ", 1) for x in refs)}
    every = batches() if every is None else every
    return {b["id"]: left[b["branch"]] for b in every if b["state"] == "closed" and b["branch"] in left}


def main() -> dict:
    """`red`: the newest finished gate's sha when it is red. `covered`: how far passed gates reach without a gap.
    `lost`: the last gate ended with no result. `stop`: why `main-gate.json` cannot be used; `red` is unknown then, and
    `lost` has a new gate write the file again."""
    path = common.work() / "kit" / "main-gate.json"
    shipped = (_git("rev-parse", "-q", "--verify", "refs/remotes/origin/main^{commit}") or "").strip() or None
    none = {"red": None, "running": False, "covered": shipped, "shipped": shipped, "ship_error": None, "lost": False,
            "head": None, "since": None, "stop": None}
    for last in (False, True):
        try:
            return {**none, **_main(path, shipped)}
        except UNREADABLE as e:
            if last:
                tip = common.git("rev-parse", "refs/heads/main", cwd=common.main_checkout())
                stop = _reason(e, path)
                running = common.locked(f"check-main-{tip[:8]}")
                return {**none, "running": running, "lost": not running, "head": tip, "since": stop["at"], "stop": stop}
            time.sleep(AGAIN_S)


def _main(path, shipped: str | None) -> dict:
    rec = _read(path, "main-gate")
    if not rec:
        return {}
    head = rec["head"]
    running = common.locked(f"check-main-{head[:8]}")
    rec = _read(path, "main-gate")  # again: a gate that ended just before that look has written its end by now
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
        return "building", r["batch"]["at"]
    if r["tip"] not in (None, ready["head"]):  # a branch deleted by hand has not moved
        return "building", r["tip_at"]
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
    if r["asks"]:
        return "asking", ready["at"]
    return "mergeable", max(gate_at, r["review"]["at"] if r["review"] else ready["at"])


def _gate(r: dict, now: float) -> tuple[str, str]:
    """passed, red, running or lost, and since when. A result that counts holds however its wrapper ended; a red one
    only when it is newer than the last start, as a held or stopped gate writes none."""
    gate, result, ready = r["gate"], r["result"], r["ready"]
    ended = _iso(result["at"]) if result else ""
    if result and result["verdict"] in PASS:
        return "passed", ended
    if result and result["verdict"] == "NEW-RED" and (not gate or result["at"] >= seconds(gate["at"])):
        return "red", ended
    if not gate:
        return ("running" if now - seconds(ready["at"]) < GRACE_S else "lost"), ready["at"]
    if gate["exit"] == 6:  # the gate's precheck
        return "red", gate["at"]
    return ("running" if r["held"] else "lost"), gate["at"]


def _load(folders: list, now: float | None) -> list[dict]:
    """The oldest first. A record that cannot be read stops its own batch and no other: no reader goes blind."""
    now = datetime.now().timestamp() if now is None else now
    tips = _tips() if folders else {}
    out, broken = {}, {}
    for last in (False, True):
        for folder in list(broken) if last else folders:
            try:
                out[folder] = _one(folder, tips, now)
                broken.pop(folder, None)
            except UNREADABLE as e:
                broken[folder] = e
        if not broken:
            break
        if not last:
            time.sleep(AGAIN_S)  # the gate writes its result in place: half a file may be whole a moment later
    for folder, e in broken.items():
        out[folder] = _stopped(folder, e, tips)
    def age(folder):  # two of one second: the file written first
        return str((out[folder]["batch"] or {}).get("at")), (folder / "batch.json").stat().st_mtime_ns, folder
    return [out[f] for f in sorted(out, key=age)]


def _one(folder, tips: dict, now: float) -> dict:
    if (folder / "closed.json").is_file():  # the end, whatever else the folder holds
        closed = whole(folder / "closed.json", "closed") or {}
        r = _records(**{k: _kept(folder, closed, k) for k in ("batch", "merged")}, closed=closed)
        return _row(folder, r, "closed", r["closed"].get("at") or _written(folder / "closed.json"))
    r = _records(batch=_read(folder / "batch.json", "batch"), merged=_read(folder / "merged.json", "merged"))
    batch, kit = r["batch"], common.work() / "kit"
    if not r["merged"] and batch["tree"]:
        r["tip"], r["tip_at"] = tips.get(batch["branch"], (None, None))
        r["ready"] = _read(folder / "ready.json", "ready")
        if r["ready"] and r["tip"] in (None, r["ready"]["head"]):
            _at_head(r, folder)
    below, since = judge(r, now)
    row = _row(folder, r, below, since)
    stop = _entry(kit / "state.json", "stopped", batch["id"], {"mark": str, "state": str, "why": str, "at": str})
    if stop and (stop["mark"], stop["state"]) == (row["mark"], below):
        row |= {"state": "stopped", "since": stop["at"], "owes": None, "stop": stop}
    return row


def _kept(folder, closed: dict, kind: str) -> dict | None:
    """The record as `kit drop` put it into `closed.json`: closed batches pile up, one read each. Else its own file."""
    rec = closed.pop(kind, "not there")
    return rec if rec is None or _fits(rec, NEEDS[kind]) else whole(folder / f"{kind}.json", kind)


def _records(**some) -> dict:
    return {**dict.fromkeys(("batch", "ready", "gate", "result", "review", "level", "conflict", "merged", "closed",
                             "tip", "tip_at", "held")), "asks": [], "review_owed": False, **some}


def _row(folder, r: dict, state: str, since: str) -> dict:
    batch = r["batch"] or {"id": folder.name, "title": folder.name, "branch": folder.name, "tree": None, "touch": [],
                           "base": None}
    head = (r["merged"] or {}).get("head") or r["tip"] or (r["ready"] or {}).get("head")
    role, command = OWES.get(state, (None, ""))
    return {
        **{k: batch[k] for k in ("id", "title", "branch", "tree", "touch")}, "state": state, "below": state,
        "since": since, "head": head, "mark": head or "-", "base": (r["ready"] or batch)["base"],
        "round": (r["ready"] or {}).get("round", 1), "level": (r["level"] or {}).get("level"), "asks": r["asks"],
        "review_owed": r["review_owed"], "owes": (role, command.format(id=batch["id"], head=head))
        if role and (state != "checking" or r["review_owed"]) else None, "stop": None,
        **{k: r[k] for k in ("batch", "ready", "gate", "result", "review", "conflict", "merged", "closed")}}


def _stopped(folder, e: Exception, tips: dict) -> dict:
    """A batch with a record that cannot be read. Computed, never stored: it ends once the file is good."""
    r = _records(batch=whole(folder / "batch.json", "batch"))
    r["tip"] = tips.get((r["batch"] or {}).get("branch", folder.name), (None, None))[0]
    stop = _reason(e, folder)
    row = _row(folder, r, "stopped", stop["at"])
    return {**row, "stop": {"mark": row["mark"], "state": "stopped", **stop}}


def _reason(e: Exception, path) -> dict:
    """What a stop says: the file, its error, and when it was written."""
    path = getattr(e, "path", path)
    return {"why": str(e) if str(path) in str(e) else f"{path}: {type(e).__name__} {e}", "at": _written(path)}


def _at_head(r: dict, folder) -> None:
    """The records that count only for the ready head."""
    head, lock = r["ready"]["head"], f"check-{r['batch']['id']}-{r['ready']['head'][:8]}"
    # Before the records: `kit check` writes its end, then frees the lock. The other way round a gate that ends in
    # between would look lost.
    r["held"] = common.locked(lock)
    for kind in ("gate", "level", "conflict"):
        rec = _read(folder / f"{kind}.json", kind)
        r[kind] = rec if rec and rec["head"] == head else None
    if r["gate"] and r["gate"]["exit"] is None and not r["held"]:
        r["held"] = common.locked(lock)  # it may have begun after the look
    r["result"] = result(head, r["held"])
    found = [_read(p, "review") for p in folder.glob("review-*.json") if re.fullmatch(r"review-\d+\.json", p.name)]
    r["review"] = max((x for x in found if x["head"] == head), key=lambda x: x["n"], default=None)
    r["review_owed"] = not r["review"] and (r["level"] or {}).get("level") != "quick"
    if r["ready"]["needs_yes"]:
        yes = _entry(common.work() / "kit" / "owner.json", "yes", f"tests-{r['batch']['id']}", {"covers": [str]})
        covers = yes["covers"] if yes else []
        r["asks"] = [name for name in r["ready"]["needs_yes"] if name not in covers]


def result(head: str, held: bool = False) -> dict | None:
    """The gate's own JSON of `head`, when it is of that very commit and of a whole gate. Half a file while its gate
    lives (`held`) is no result yet."""
    try:
        found = _read(common.work() / "ci" / f"{head[:8]}.json", "result")
    except Broken:
        if held:
            return None
        raise
    return found if found and found["sha"] == head and found["mode"] in MODES else None


def _folders() -> list:
    return [p.parent for p in common.work().glob("*/batch.json")]


class Broken(Exception):
    """A record that is there and cannot be used; `path` is its file."""

    def __init__(self, path, why):
        super().__init__(f"{path}: {why}")
        self.path = path


UNREADABLE = (Broken, common.Refused, LookupError, TypeError, ValueError, AttributeError, OSError)


def _read(path, kind: str | None = None) -> dict | None:
    """None: there is no such file."""
    try:
        rec = common.read(path)
    except (common.Refused, ValueError, OSError) as e:
        raise Broken(path, str(getattr(e, "why", e)).removeprefix(f"{path} ")) from e
    if rec is None:
        return None
    if not isinstance(rec, dict):
        raise Broken(path, "it holds no object")
    needs = NEEDS.get(kind, {})
    if missing := [k for k in needs if k not in rec]:
        raise Broken(path, f"no key {', '.join(missing)}")
    if odd := [k for k, want in needs.items() if not _fits(rec[k], want)]:
        raise Broken(path, f"{odd[0]} cannot be {str(rec[odd[0]])[:60]!r}")
    return rec


def _entry(path, part: str, key: str, want: dict) -> dict | None:
    """`rec[part][key]` of a record that holds something of every batch."""
    found = (_read(path) or {}).get(part)
    found = found.get(key) if isinstance(found, dict) else found
    if found is not None and not _fits(found, want):
        raise Broken(path, f"{part} {key} cannot be {str(found)[:60]!r}")
    return found


def _fits(what, want) -> bool:
    if want == TIME:
        try:
            return bool(seconds(what))
        except (TypeError, ValueError, OSError, OverflowError):
            return False
    if isinstance(want, list):
        return isinstance(what, list) and all(_fits(x, want[0]) for x in what)
    if isinstance(want, dict):
        return isinstance(what, dict) and all(k in what and _fits(what[k], w) for k, w in want.items())
    return isinstance(what, want)


def whole(path, kind: str) -> dict | None:
    """The record, or None when it cannot be used."""
    try:
        return _read(path, kind)
    except Broken:
        return None


def _written(path) -> str:
    try:
        return _iso(path.stat().st_mtime)
    except OSError:
        return _iso(time.time())


def _tips() -> dict[str, tuple[str, str]]:
    """{branch: (sha, its commit's time)}, one git call for all batches."""
    out = common.git("for-each-ref", "--format=%(objectname) %(committerdate:unix) %(refname)", "refs/heads")
    rows = (line.split(" ", 2) for line in out.splitlines())
    return {name.removeprefix("refs/heads/"): (sha, _iso(int(at))) for sha, at, name in rows}


def _covered(passed: list[dict], shipped: str | None) -> str | None:
    if not passed:
        return shipped
    line = {sha: n for n, sha in enumerate((_git("rev-list", "--first-parent", "-n", "2000", "refs/heads/main")
                                            or "").split())}

    def holds(new, old) -> bool:
        """`old` lies in `new`: read off main's own line, asked of git only for a commit beside it."""
        if new in line and old in line:
            return line[new] <= line[old]
        return _git("merge-base", "--is-ancestor", old, new) is not None

    covered, before = shipped or passed[0]["head"], None
    while covered != before:  # until no gate reaches further, whatever their order
        before = covered
        for gate in passed:
            if gate["base"] and gate["head"] != covered and holds(covered, gate["base"]) \
                    and holds(gate["head"], covered):
                covered = gate["head"]
    return covered


def _git(*args: str) -> str | None:
    """Its output, or None when it failed."""
    done = common.run(["git", *args], 60, cwd=common.main_checkout())
    return done.stdout if done.returncode == 0 else None


def _parts(path: str) -> list[str]:
    return [p for p in path.replace("\\", "/").casefold().split("/") if p not in ("", ".")]


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at).isoformat(timespec="seconds")


def seconds(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()
