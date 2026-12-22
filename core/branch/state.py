"""The state of every batch and of `main`, computed from the records and git, never stored. Reads only.

`judge` is the state table: the first line that holds. A record of another head than the ready one does not count.
"""
import re
from datetime import datetime

import common

PASS = ("GREEN", "KNOWN-RED")
MODES = ("auto", "all")  # a hand-picked `--parts` or an `--only` run is no gate of the head
GRACE_S = 120  # from `kit ready` until its gate must have written gate.json
FILLS = ("building", "red", "changes", "conflict")  # the states in which a builder works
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
        why = overlap(b["touch"], ahead)
        if not why and free < 1:
            why = f"no free slot of {limit}"
        out[b["id"]] = why
        free -= not why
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


def main() -> dict:
    """`red`: the newest finished gate's sha when it is red. `covered`: how far passed gates reach without a gap.
    `lost`: the last gate ended with no result."""
    path = common.work() / "kit" / "main-gate.json"
    rec = common.read(path)
    shipped = (_git("rev-parse", "-q", "--verify", "refs/remotes/origin/main^{commit}") or "").strip() or None
    if not rec:
        return {"red": None, "running": False, "covered": shipped, "shipped": shipped, "ship_error": None,
                "lost": False, "head": None, "since": None}
    head = rec["head"]
    running = common.locked(f"check-main-{head[:8]}")
    rec = common.read(path)  # again: a gate that ended just before the look at its lock has written its end by now
    running = running or rec["head"] != head
    done = rec["done"]  # the newest last
    return {"red": done[-1]["head"] if done and done[-1]["verdict"] not in PASS else None, "running": running,
            "covered": _covered([d for d in done if d["verdict"] in PASS], shipped), "shipped": shipped,
            "ship_error": rec["ship_error"], "lost": not running and all(d["head"] != rec["head"] for d in done),
            "head": rec["head"], "since": rec["at"]}


def judge(r: dict, now: float) -> tuple[str, str]:
    """(state, since) of one batch's records, a stop left out: `_load` lays it over."""
    if r["closed"]:
        return "closed", r["closed"]["at"]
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
    if not gate:
        return ("running" if now - _seconds(ready["at"]) < GRACE_S else "lost"), ready["at"]
    if result and result["verdict"] == "NEW-RED" and result["at"] >= _seconds(gate["at"]):
        return "red", ended
    if gate["exit"] == 6:  # the gate's precheck
        return "red", gate["at"]
    return ("running" if r["held"] else "lost"), gate["at"]


def _load(folders: list, now: float | None) -> list[dict]:
    now = datetime.now().timestamp() if now is None else now
    kit = common.work() / "kit"
    stops = (common.read(kit / "state.json") or {}).get("stopped", {})
    yes = (common.read(kit / "owner.json") or {}).get("yes", {})
    tips, out = None, []
    for folder in folders:
        r = {"batch": common.read(folder / "batch.json"), **dict.fromkeys(
            ("ready", "gate", "result", "review", "level", "conflict", "tip", "tip_at", "held")), "asks": [],
            "review_owed": False, **{k: common.read(folder / f"{k}.json") for k in ("merged", "closed")}}
        batch = r["batch"]
        if not (r["merged"] or r["closed"]) and batch["tree"]:
            tips = _tips() if tips is None else tips
            r["tip"], r["tip_at"] = tips.get(batch["branch"], (None, None))
            r["ready"] = common.read(folder / "ready.json")
            if r["ready"] and r["tip"] in (None, r["ready"]["head"]):
                _at_head(r, folder, yes.get(f"tests-{batch['id']}", {}).get("covers", []))
        below, since = judge(r, now)
        head = (r["merged"] or {}).get("head") or r["tip"] or (r["ready"] or {}).get("head")
        stop = stops.get(batch["id"])
        stopped = bool(stop) and (stop["mark"], stop["state"]) == (head or "-", below)
        state = "stopped" if stopped else below
        role, command = OWES.get(state, (None, ""))
        out.append({
            **{k: batch[k] for k in ("id", "title", "branch", "tree", "touch")}, "state": state, "below": below,
            "since": stop["at"] if stopped else since, "head": head, "mark": head or "-",
            "base": (r["ready"] or batch)["base"], "round": (r["ready"] or {}).get("round", 1),
            "level": (r["level"] or {}).get("level"), "asks": r["asks"], "review_owed": r["review_owed"],
            "owes": (role, command.format(id=batch["id"], head=head))
            if role and (state != "checking" or r["review_owed"]) else None,
            "stop": stop if stopped else None,
            **{k: r[k] for k in ("batch", "ready", "gate", "result", "review", "conflict", "merged", "closed")}})
    return out


def _at_head(r: dict, folder, covers: list[str]) -> None:
    """The records that count only for the ready head."""
    head = r["ready"]["head"]
    # Before the records: `kit check` writes its end, then frees the lock. The other way round a gate that ends in
    # between would look lost.
    r["held"] = common.locked(f"check-{r['batch']['id']}-{head[:8]}")
    for kind in ("gate", "level", "conflict"):
        rec = common.read(folder / f"{kind}.json")
        r[kind] = rec if rec and rec["head"] == head else None
    result = common.read(common.work() / "ci" / f"{head[:8]}.json")
    r["result"] = result if result and result.get("sha") == head and result.get("mode") in MODES else None
    found = [common.read(p) for p in folder.glob("review-*.json") if re.fullmatch(r"review-\d+\.json", p.name)]
    r["review"] = max((x for x in found if x["head"] == head), key=lambda x: x["n"], default=None)
    r["review_owed"] = not r["review"] and (r["level"] or {}).get("level") != "quick"
    r["asks"] = [name for name in r["ready"]["needs_yes"] if name not in covers]


def _folders() -> list:
    """The folders that hold a batch, the oldest first; two of one second by when their record was written."""
    found = common.work().glob("*/batch.json")
    return [p.parent for p in sorted(found, key=lambda p: (common.read(p)["at"], p.stat().st_mtime_ns, p))]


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

    covered = shipped or passed[0]["head"]
    for gate in passed:
        if gate["base"] and holds(covered, gate["base"]) and holds(gate["head"], covered):
            covered = gate["head"]
    return covered


def _git(*args: str) -> str | None:
    """Its output, or None when it failed."""
    done = common.run(["git", *args], 60, cwd=common.main_checkout())
    return done.stdout if done.returncode == 0 else None


def _parts(path: str) -> list[str]:
    return [p for p in path.replace("\\", "/").casefold().split("/") if p not in ("", ".")]


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds).isoformat(timespec="seconds")


def _seconds(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()
