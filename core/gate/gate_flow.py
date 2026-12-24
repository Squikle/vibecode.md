"""The gate's flow per day (`REFERENCE.md`, "Flow"): the gates finished, per hour, the median wait from `run` to
its parts, the merges on `main`; a narrow gate's minutes without and with a heavy part; READY to merged; the merged
heads with no passing gate of their own; the NEW reds and the reds the base check made old. It only reads: each run's
result (`.work/ci/*.json`) and `git log` of local `main`.

- A gate is one sha's result: its whole run's (`<sha8>.json`), else its `--only` run's (`<sha8>.only.json`), so a sha
  counts once. A part stopped at its cap and run whole (`capped`) is in that one result: one gate.
- A STOPPED gate (a newer head stopped it) is not a gate finished.
- A gate's wait is its result's `queued_s` (`run`'s start to its first part: the gate line and the ship gate's hold);
  a result written without it has none.
- A day is the local day of the result's end (`at`); per hour counts its hours inside the read span (`since` to now):
  the first and the current day are partial. The last row, `all`, is the whole span.
- A narrow gate is one of mode `auto` (not `--only`, `--all` or `--parts`); its minutes run from `run` to its end
  (`seconds`). Heavy: it ran a part marked `heavy` in `ci.json`.
- READY to merged: a first-parent merge's branch (`<merge>^1..<merge>^2`), its first GREEN or KNOWN-RED gate's end at
  or before the merge, to the merge commit: median and 90th (nearest rank); over 10 h is counted apart (`overnight`).
  `no pass`: of the merges with a gate on their branch, those whose head (`^2`) has no GREEN or KNOWN-RED gate.
- `new`: the gates' NEW reds; `old`: the reds the base check found red at the base too (`base_run`).

Why (the source project): its lanes waited hours for gates, and no number said where the time went.

    kit gate flow [--days 7] [--until "2026-12-07 20:40"]
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import contextlib
import json
import math
import statistics
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves it off
import gate_core as core  # noqa: E402

DAY_S = 24 * 3600
PASS = ("GREEN", "KNOWN-RED")
OVERNIGHT_MIN = 600  # READY to merged over 10 h: a branch left overnight, counted apart
HEAD = ("day         gates  per h  median wait min  merges  light min  heavy min  ready min  ready p90  overnight"
        "  no pass  new  old")


def read(out: Path, heavy: set[str]) -> list[dict]:
    """Each sha's gate under `out` (as the module says): its end (`at`), `wait` (s or None), `sha`, `mode`, `verdict`,
    `min` (from `run` to its end), `heavy`, `new` and `old` (red counts)."""
    got: dict[str, dict] = {}
    for path in sorted(out.glob("*.json")):
        try:
            result = json.loads(path.read_text(encoding="utf-8"))
            at, seconds, sha = float(result["at"]), float(result["seconds"]), str(result["sha"])
        except (OSError, ValueError, KeyError, TypeError):
            continue  # not a run's result
        if result.get("verdict") == "STOPPED" or (sha in got and got[sha]["mode"] != "only"):
            continue
        parts = result.get("parts", [])
        got[sha] = {"at": at, "wait": result.get("queued_s"), "sha": sha, "mode": result.get("mode"),
                    "verdict": result.get("verdict"), "min": seconds / 60,
                    "heavy": any(p.get("name") in heavy for p in parts),
                    "new": sum(len(p.get("new", [])) for p in parts), "old": sum(len(p.get("old", [])) for p in parts)}
    return list(got.values())


def days(gates: list[dict], merges: list[float], tz: float, since: float, now: float) -> list[tuple]:
    """Per local day (`tz`: its offset in s), first first: (day, gates, gates per hour over its hours inside
    `since`..`now`, median wait in min or None, merges)."""
    def start(t: float) -> float:
        return (t + tz) // DAY_S * DAY_S - tz
    out = []
    for s in sorted({start(g["at"]) for g in gates} | {start(t) for t in merges}):
        ended = [g["wait"] for g in gates if start(g["at"]) == s]
        waits = [w for w in ended if w is not None]
        hours = (min(s + DAY_S, now) - max(s, since)) / 3600
        out.append((time.strftime("%Y-%m-%d", time.gmtime(s + tz)), len(ended), round(len(ended) / max(hours, 1), 2),
                    median([w / 60 for w in waits]), sum(start(t) == s for t in merges)))
    return out


def median(values: list[float]) -> float | None:
    return round(statistics.median(values), 1) if values else None


def cells(gates: list[dict], merges: list[dict], shas: dict[str, dict]) -> tuple:
    """The columns over `gates` and `merges` (`shas`: every gate by sha, for READY): a narrow gate's median minutes
    without and with a heavy part, READY to merged median and 90th in min, overnight, `no pass/merges with a gate`,
    then the NEW and old reds."""
    narrow = [g for g in gates if g["mode"] == "auto"]
    ready, overnight, gated, no_pass = [], 0, 0, 0
    for m in merges:
        runs = [shas[s] for s in m["shas"] if s in shas]
        if not runs:
            continue
        gated += 1
        no_pass += shas.get(m["head"], {}).get("verdict") not in PASS
        if passed := [g["at"] for g in runs if g["verdict"] in PASS and g["at"] <= m["at"]]:
            minutes = (m["at"] - min(passed)) / 60
            overnight += minutes > OVERNIGHT_MIN
            ready += [minutes] if minutes <= OVERNIGHT_MIN else []
    ready.sort()
    p90 = round(ready[math.ceil(0.9 * len(ready)) - 1], 1) if ready else None
    return (median([g["min"] for g in narrow if not g["heavy"]]), median([g["min"] for g in narrow if g["heavy"]]),
            median(ready), p90, overnight, f"{no_pass}/{gated}", sum(g["new"] for g in gates),
            sum(g["old"] for g in gates))


def merged(main: str, since: float) -> list[dict]:
    """What came into local `main` (first parent) since `since`: `at`, `head` (the second parent of a merge; of a job's one commit
    what its record names) and `shas` (the commits before it that `main` did not have); none without a local `main`."""
    kept = {}
    for path in (Path(core.kit.HOME or main) / ".work").glob("*/merged.json"):
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            rec = json.loads(path.read_text(encoding="utf-8"))
            kept[rec["merge"]] = rec["head"]
    done = core.run(["git", "log", "--first-parent", "--format=%ct %H %P", f"--since={int(since)}",
                     f"refs/heads/{core.trunk(main)}"], cwd=main)
    out = []
    for line in done.stdout.splitlines() if done.returncode == 0 else []:
        at, sha, *parents = line.split()
        if head := parents[1] if len(parents) > 1 else parents and kept.get(sha):
            own = core.run(["git", "rev-list", f"{parents[0]}..{head}"], cwd=main).stdout.split()  # git may have cleared them away
            out.append({"at": float(at), "head": head, "shas": own or [head]})
    return out


def show(value) -> str:
    return "-" if value is None else str(value)


def table(config: dict, now: float, span_days: int, tz: float | None = None) -> list[str]:
    """The flow's lines: the head, one per day, then `all`."""
    tz = time.localtime(now).tm_gmtoff if tz is None else tz
    since = now - span_days * DAY_S
    heavy = {p["name"] for p in config.get("parts", []) if p.get("heavy")}
    every = read(core.out_dir(config), heavy)
    merges = [m for m in merged(config["main"], since) if m["at"] <= now]
    gates, shas = [g for g in every if since <= g["at"] <= now], {g["sha"]: g for g in every}

    def day(t: float) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(t + tz))
    extra = {d: cells([g for g in gates if day(g["at"]) == d], [m for m in merges if day(m["at"]) == d], shas)
             for d in {day(g["at"]) for g in gates} | {day(m["at"]) for m in merges}}
    extra["all"] = cells(gates, merges, shas)
    waits = [g["wait"] / 60 for g in gates if g["wait"] is not None]
    lines = [HEAD]
    for d, n, per_h, wait, m in days(gates, [m["at"] for m in merges], tz, since, now) + \
            [("all", len(gates), "", median(waits), len(merges))]:
        light, heavy_min, ready, p90, night, nopass, new, old = extra.get(d, (None,) * 4 + (0, "0/0", 0, 0))
        lines.append(f"{d:10}  {n:5}  {per_h:5}  {show(wait):>15}  {m:6}  {show(light):>9}  {show(heavy_min):>9}  "
                     f"{show(ready):>9}  {show(p90):>9}  {night:9}  {nopass:>7}  {new:3}  {old:3}")
    return lines


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="kit gate flow", description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--until", help="the span's end, local `YYYY-MM-DD HH:MM` (a measured table read again); now")
    ap.add_argument("--config", help="this machine's config (default: <main tree>/.git/vibecode/machine.json)")
    a = ap.parse_args(argv)
    at = time.mktime(time.strptime(a.until, "%Y-%m-%d %H:%M")) if a.until else time.time()
    print("\n".join(table(core.load(a.config), at, a.days)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
