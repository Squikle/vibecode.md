#!/usr/bin/env python3
"""The critical systems' heartbeats: `beat` at the end of every run, `alerts` for each one stale or missing. Watched:
every job of `tools/jobs/jobs.json` this checkout runs (`jobs.py run` beats each), its max age every + max(60 min,
every / 4); then the systems of the optional `tools/work/critical.json` = {"systems": [{"name", "max_min", "restart",
"os"?: [...]}], "jobs"?: {"manifest", "grace_min", "grace_part", "restart"}} (`jobs`: overrides of `JOBS`). Its twin for
the plugin is `alive.mjs` (the same lines, `tests/test_alive.py`).

python3 -I -X utf8 tools/work/alive.py [--work <main tree>/.work]   (the lines, or `OK hh:mm`)
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import importlib.util
import json
import re
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ALIVE = Path("watch") / "alive"  # under the main tree's .work
USAGE = "usage: alive.py [--work <main tree>/.work]"
JOBS = {"manifest": "tools/jobs/jobs.json", "grace_min": 60, "grace_part": 4,
        "restart": "python3 -I -X utf8 tools/jobs/jobs.py sync --apply"}
PI_RESTART = "open the coordinator's pi chat (`pi \"/coordinator\"`): .pi/extensions/jobs.ts runs the jobs there"
UNIT = {"minute": 1, "hour": 60, "day": 1440}


def minutes(every: str) -> int:
    """An automation interval (`4 hours`) in minutes."""
    m = re.fullmatch(r"\s*(\d+)\s*(minute|hour|day)s?\s*", every)
    if not m:
        raise ValueError(f"an interval alive.py can't read: {every!r}")
    return int(m.group(1)) * UNIT[m.group(2)]


def optional(path: Path, none):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return none


def systems(root: Path = ROOT, platform: str = sys.platform) -> list[dict]:
    """[{name, max_min, restart}] for this platform: the registry's own, then each job whose script this checkout has
    (`jobs.py`'s `jobs_here`); no registry: the jobs alone, no manifest: no jobs."""
    root = Path(root)
    here = lambda s: not s.get("os") or platform in s["os"]  # noqa: E731
    reg = optional(root / "tools" / "work" / "critical.json", {})
    out = [s for s in reg.get("systems") or [] if here(s)]
    jobs = {**JOBS, **(reg.get("jobs") or {})}
    if (root / ".pi" / "extensions" / "jobs.ts").is_file():  # a pi seat makes no automation (jobs.py pi_seat)
        jobs["restart"] = PI_RESTART
    man = optional(root / jobs["manifest"], None)
    for j in [] if man is None else man["jobs"]:
        if here(j) and (root / j["run"][0]).is_file():
            every = minutes(j["every"])
            out.append({"name": j["name"], "max_min": every + max(jobs["grace_min"], every // jobs["grace_part"]),
                        "restart": jobs["restart"]})
    return out


def beat(work, name: str) -> None:
    """The heartbeat: `<work>/watch/alive/<name>`, its time the run's end. Never raises (a run's beat is no failure)."""
    p = Path(work) / ALIVE / name
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(time.strftime("%Y-%m-%dT%H:%M:%S") + "\n", encoding="utf-8")
    except OSError as e:
        print(f"alive: no beat for {name} ({e})", file=sys.stderr)


def ago(minutes_: int) -> str:
    return f"{minutes_} min" if minutes_ < 120 else f"{minutes_ // 60} h {minutes_ % 60} min"


def since(work, now: float) -> float:
    """When the alarm first looked (`<work>/watch/alive-since`, ms, written then; alive.mjs shares it), in seconds: a
    job with no beat yet is off only once its limit has passed since (review3 N8: a fresh project's jobs are not due)."""
    p = Path(work) / "watch" / "alive-since"
    try:
        t = float(p.read_text(encoding="utf-8").strip()) / 1000
        if t > 0:
            return t
    except (OSError, ValueError):
        pass
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{int(now * 1000)}\n", encoding="utf-8")
    except OSError:
        pass
    return now


def alerts(work, now: float, root: Path = ROOT, platform: str = sys.platform, skip=()) -> list[str]:
    """One `ALERT critical off` line per system whose beat is older than its max age or missing; `now` in seconds.
    `skip`: the caller's own name (a watchdog that beats after it prints never reports itself)."""
    try:
        known = systems(root, platform)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return [f"ALERT critical off: the jobs manifest or tools/work/critical.json can't be read ({e})"]
    out, first = [], since(work, now)
    for s in known:
        if s["name"] in skip:
            continue
        try:
            age = int((now - (Path(work) / ALIVE / s["name"]).stat().st_mtime) // 60)
        except OSError:
            if now - first <= s["max_min"] * 60:
                continue
            out.append(f"ALERT critical off: {s['name']}, no beat yet; restart: {s['restart']}")
            continue
        if age > s["max_min"]:
            out.append(f"ALERT critical off: {s['name']}, last beat {ago(age)} ago; restart: {s['restart']}")
    return out


def main_work() -> Path:
    """`coord-beat.py`'s reading of "the main tree's .work"."""
    spec = importlib.util.spec_from_file_location("coord_beat", HERE / "coord-beat.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.main_work()


def main(argv: list[str]) -> int:
    if argv and (argv[0] != "--work" or len(argv) != 2):
        print(USAGE, file=sys.stderr)
        return 2
    work = Path(argv[1]) if argv else main_work()
    now = time.time()
    print("\n".join(alerts(work, now)) or f"OK {time.strftime('%H:%M', time.localtime(now))}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
