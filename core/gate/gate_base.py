"""The base check (`gate.py`): a lane's NEW reds run at its merge-base; red there the same way, each is old."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import glob
import re
import time
from pathlib import Path

import gate_core as core
import gate_slots
import gate_hold
import gate_part
from lock import Lock, check_stop, say


# ---------------------------------------------------------------- old reds: the base check
# A NEW red is old when it is red at the base too (`base_of`: where the sha left local `main`), in `OLD_RUNS` 2 of 2
# runs alone there, on this machine, at the same `at` with the same first error line: not the branch's, so it moves
# from `new` to the part's `old` with a ready `known-reds.json` entry and its `docs/QUESTIONS.md` row (`listing`), and
# no re-gate is needed. Anything less stays NEW with its `base` words: green once there, red at another line or with
# another error, a bare test timeout, a red with no `at`. Why (the source project): 65 of 83 NEW reds of three parts
# in whole gates were old, found again at each retry of 100-160 min. It runs only where it can spare a re-gate and
# costs less (`unfit`). All or nothing: every verdict is in before any red moves. A head on `main` is judged at its
# merge-base with `origin/main`, what shipped; `ship` refuses old reds judged anywhere else.

OLD_MAX = 3  # NEW reds a gate checks at the base, at most: more is the branch's own break
WORTH = 3  # the gate's own minutes (a re-gate) at least this many times the base runs' (`base_cost`)
OLD_RUNS = 2  # red at the base this many times of this many
TIMEOUT_RED = re.compile(r"Test timeout of \d+ms exceeded|^Failed: Timeout")  # a first line that names no failure


def base_of(config: dict, sha: str) -> str:
    """The sha's merge-base with local `main`, else (a head on `main`) with `origin/main`; "" when each is the sha
    itself or missing."""
    name = core.trunk(config["main"])
    for ref in (f"refs/heads/{name}", f"refs/remotes/origin/{name}"):
        done = core.run(["git", "merge-base", sha, ref], cwd=config["main"])
        if done.returncode == 0 and (base := done.stdout.strip()) and base != sha:
            return base
    return ""


def base_cost(news: list[tuple[dict, dict]], setup_s: float) -> float:
    """Minutes the base runs take: the setup once, `OLD_RUNS` runs per red at its own time alone (`alone_s`)."""
    return (setup_s + OLD_RUNS * sum(item.get("alone_s", 0) for _, item in news)) / 60


def unfit(news: list[tuple[dict, dict]], parts: list[dict], specs: dict, minutes: float, cost: float) -> str:
    """Why the base check cannot spare a re-gate, "" when it may run: the result's `base_run.why`."""
    if len(news) > OLD_MAX:
        return f"{len(news)} NEW reds, more than {OLD_MAX}"
    if bad := next((p["name"] for p in parts if p.get("error") or p.get("wide")), None):
        return f"a part's ERROR or wide break ({bad})"
    if lost := next((item["id"] for _, item in news if not item.get("at")), None):
        return f"a red with no `at` line to compare ({lost})"
    if far := next((p["name"] for p, _ in news if not specs[p["name"]].get("rerun") or not specs[p["name"]].get("junit")
                    or specs[p["name"]].get("remote")), None):
        return f"part {far} has no `rerun` and `junit` on this machine"
    # a re-gate of a commit whose red is open reuses the rest, so it is short each time: only the base can end an old red
    if minutes < WORTH * cost and not all(specs[p["name"]].get("open_red") for p, _ in news):
        return f"base runs of {spent(cost)} dearer than 1/{WORTH} of the gate's {spent(minutes)}"
    return ""


def spent(minutes: float) -> str:
    """`2 min`, or `40 s` under a minute (a 3 s gate never reads `0 min`)."""
    return f"{minutes:.0f} min" if minutes >= 1 else f"{minutes * 60:.0f} s"


def at_base(part: dict, spec: dict, config: dict, tree: Path, logs: Path, item: dict, i: int) -> list[dict]:
    """`item` run alone `OLD_RUNS` times in the base's export `tree` by the part's `rerun`, each run read from its
    `junit` report: `{"red": <its red>}`, `{"green": True}`, or `{"error": ...}` (failed with its red not reported)."""
    cmd = spec["rerun"]
    for k in ("id", "name", "classname", "file"):
        cmd = cmd.replace("{" + k + "}", item[k])
    runs = []
    for n in range(OLD_RUNS):
        check_stop()
        for j in glob.glob(str(tree / spec["junit"])):
            Path(j).unlink(missing_ok=True)
        args, shell, cwd = core.command(spec, config, tree, core.fill(cmd, part))
        done = core.run(args, cwd=cwd, shell=shell, env=core.held_env(part), timeout=spec.get("timeout", 30) * 60,
                        log=logs / f"{part['name']}.base{i}.{n}.log")
        got = gate_part.parse_junit([Path(p) for p in sorted(glob.glob(str(tree / spec["junit"])))])
        red = next((r for r in got["reds"] if r["id"] == item["id"]), None)
        runs.append({"red": red} if red else {"green": True} if done.returncode == 0 else
                    {"error": f"exit {done.returncode}, its red not in the report"})
    return runs


def classify(item: dict, runs: list[dict], base: str) -> dict:
    """`{"old": bool, "why": str}` for a NEW red, given its runs alone at `base` (`at_base`). The red's id has no line,
    so `at` is compared as it is: a test moved by an edit above it reads as NEW, never as old."""
    if not item.get("at"):
        return {"old": False, "why": "no `at` line to compare: stays new"}
    if TIMEOUT_RED.search(item.get("error", "")):
        return {"old": False, "why": "a bare test timeout names no failure to compare: stays new"}
    if len(runs) < OLD_RUNS:
        return {"old": False, "why": f"{len(runs)} of {OLD_RUNS} runs at the base {base[:8]}: stays new"}
    for k, one in enumerate(runs, 1):
        red = one.get("red")
        why = (f"did not run: {one['error']}" if one.get("error") else "green" if not red
               else f"red at {red.get('at') or 'no line'}, not {item['at']}" if red.get("at") != item["at"]
               else f"red with another error: {red.get('error', '')}" if red.get("error") != item.get("error") else "")
        if why:
            return {"old": False, "why": f"at the base {base[:8]} run {k}: {why}: new"}
    return {"old": True, "why": f"red at the base {base[:8]} {len(runs)} of {len(runs)} alone, at {item['at']}, "
                                f"same error"}


def listing(part: dict, item: dict, base: str, day: str) -> dict:
    """An old red's `known-reds.json` entry and its `docs/QUESTIONS.md` row, both or neither, for whoever ships."""
    entry = {"part": part["name"], "test": item["id"], "at": item["at"], "kind": "red", "machines": [part["machine"]],
             "renderer": part.get("renderer", "any"), "why": f"red at the base {base[:8]} too: not the branch's",
             "source": f"gate.py old red: red at the base {base[:8]} {OLD_RUNS} of {OLD_RUNS} alone ({day})"}
    row = (f"- old red `{item['id']}` at {base[:8]} ({part['name']} on {part['machine']}): red at the base "
           f"{OLD_RUNS} of {OLD_RUNS} alone at `{item['at']}`, first error `{item.get('error', '')}`. Listed {day}; "
           "the fix is open.")
    return {"entry": entry, "row": row}


def old_reds(parts: list[dict], plan_parts: list[dict], config: dict, logs: Path, sha: str, minutes: float,
             setup_s: float, names: list[str] | None = None) -> dict:
    """The gate's NEW reds (of the parts `names`, else all) judged at the base (the section's why); answers the
    result's `base_run`: `{}` with no NEW red, `{"why": ...}` when it did not run, else `base`, `reds`, `old`, `faults`."""
    news = [(p, item) for p in parts if names is None or p["name"] in names for item in p.get("new", [])]
    if not news:
        return {}
    specs = {p["name"]: p for p in plan_parts}
    if why := unfit(news, parts, specs, minutes, base_cost(news, setup_s)):
        return {"why": why}
    if not (base := base_of(config, sha)):
        return {"why": f"no base under {sha[:8]}"}
    say(f"old reds: {len(news)} NEW red(s) run at the base {base[:8]}")
    verdicts, faults = [], []
    try:
        tree = gate_slots.export(base, config, f"{base[:8]}-base-{sha[:8]}")  # two gates at one base never share a tree
    except (Exception, SystemExit) as e:
        return {"base": base, "why": f"export of {base[:8]}: {str(e).splitlines()[0] if str(e) else e!r}"}
    try:
        if config.get("setup"):
            done = core.run(config["setup"], cwd=str(tree), shell=True, timeout=config.get("setup_timeout", 20) * 60,
                            log=logs / "base-setup.log")
            if done.returncode != 0:
                return {"base": base, "why": f"setup at the base exit {done.returncode}: {core.tail(logs / 'base-setup.log', 1)}"}
        for p in {id(p): p for p, _ in news}.values():
            lock = Lock(config, [p["lock"]], f"gate-{sha[:8]}", tag=p["name"]) if p.get("lock") else None
            waited = gate_hold.pause(config, tag=p["name"]) if specs[p["name"]].get("heavy") else None
            if waited or (lock and (waited := lock.take())):
                faults.append({"part": p["name"], "waited": waited})
                verdicts += [(p, item, {"old": False, "why": f"at the base {base[:8]}: did not run: {waited}: new"})
                             for item in p["new"]]
                continue
            try:
                for i, item in enumerate(p["new"]):
                    verdicts.append((p, item, classify(item, at_base(p, specs[p["name"]], config, tree, logs, item, i),
                                                       base)))
            finally:
                if lock:
                    lock.release()
    finally:
        gate_slots.remove(tree)
    day = time.strftime("%Y-%m-%d")
    for p, item, v in verdicts:  # nothing here raises: the reds move only once all are judged
        if v["old"]:
            p["new"].remove(item)
            p.setdefault("old", []).append({**item, "why": v["why"], "listing": listing(p, item, base, day)})
        else:
            item["base"] = v["why"]
    return {"base": base, "reds": len(news), "old": sum(v["old"] for *_, v in verdicts), "faults": faults}
