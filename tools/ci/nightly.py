#!/usr/bin/env python3
"""The nightly whole run (`tools/ci/README.md`, "Nightly"): once a night, at idle, `gate.py run <main's head> --all
--fresh --queue` from the main tree, so a `main` red the lanes' narrow gates skip gets an owner within a day. It never
ships and never pushes. On `main` the stop cap is off and a NEW red is never judged against `main` itself (the gate's
own rules); its result is a whole run's `<sha8>.json`, so its reds land in the red history like any gate's.

    python3 -I tools/ci/nightly.py tick      the scheduler's call (every 30 min, from cron or the system's scheduler):
                                             starts the nightly when it is due; one line
    python3 -I tools/ci/nightly.py --dry     the next run's reason: what a tick now would do and why; changes nothing
    python3 -I tools/ci/nightly.py start     by hand: now, on `main`'s head (no hour, day or idle check)
    python3 -I tools/ci/nightly.py status    the last nightly's line, the trip line, the last tick's line

Due when all hold, in this order: the local hour is in `ci.json` `nightly.hours` ([start, end), default [1, 7]; a start
over the end wraps midnight); `main` moved since the last nightly; that one began a day ago or more; no gate lives; the
last gate ended `nightly.idle_minutes` (30) ago or more; the CPU is under `nightly.idle_cpu` % (40).

State: `.work/ci/nightly.json`, written by `tick` and `start`: the runs, newest last, each `sha`, `old` (the last
nightly's sha), `merges` (first-parent merges in old..sha), `started`, `picked` (per part the range's own plan ran: the
files its pick held, or null: whole) and, once its gate's `<sha8>.json` is in, `result`. The trip line: over 2 NEW reds
in a week in tests the range's plan did not run (`missed`). Why (the source project): the lanes' picked gates let a
`main` red through for days."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import os
import re
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:  # python3 -I: no script folder on the path
    sys.path.insert(0, str(HERE))
import gate_core as core  # noqa: E402

STATE = "nightly.json"
NIGHT = {"hours": [1, 7], "idle_minutes": 30, "idle_cpu": 40}  # `ci.json` `nightly` over these
DAY_S = 24 * 3600         # at most one nightly a day
SLACK_S = 30 * 60         # a tick's interval: a 24 h wait exactly would drift a tick later each night, then skip one
WEEK_S = 7 * DAY_S        # the trip line's window
NO_RESULT_S = 12 * 3600   # no gate json this long after the start: NO-RESULT (`--queue` waits 300 min at most)
LIVE_S = 12 * 3600        # a gate mark older than this is not looked at by the idle check
TRIP = 2                  # the trip line shows over this many misses in a week
KEEP = 60                 # runs kept in the state
NAMED = 3                 # reds named in the line
RESULT = re.compile(r"^[0-9a-f]{8}(\.only)?\.json$")
USAGE = "usage: nightly.py tick | --dry | start | status"


def load(path: Path) -> dict:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def save(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def settings(config: dict) -> dict:
    """`ci.json` `nightly` over `NIGHT`; a bad `hours` refuses with its fix."""
    got = {**NIGHT, **(config.get("nightly") or {})}
    hours = got["hours"]
    if not (isinstance(hours, list) and len(hours) == 2 and all(isinstance(h, int) and 0 <= h <= 24 for h in hours)):
        raise SystemExit(f"ci.json nightly.hours is {hours!r}: set two local hours [start, end), e.g. [1, 7]")
    return got


def in_hours(hour: int, hours: list[int]) -> bool:
    start, end = hours
    return start <= hour < end if start <= end else hour >= start or hour < end


def live_gates(out: Path, now: float) -> list[str]:
    """The run folders under `out` whose gate lives (`gate_ship.running`: running, held or waiting in the line)."""
    import gate_ship
    found = []
    for pid in out.glob("*/gate.pid"):
        try:
            fresh = now - pid.stat().st_mtime < LIVE_S
        except OSError:
            continue
        if fresh and gate_ship.running(pid.parent, out / f"{pid.parent.name}.json"):
            found.append(pid.parent.name)
    return sorted(found)


def last_end(out: Path) -> float | None:
    """The newest gate result's end (`at`), whole run or `--only`."""
    ends = []
    for path in out.glob("*.json"):
        if RESULT.match(path.name):
            try:
                ends.append(float(json.loads(path.read_text(encoding="utf-8"))["at"]))
            except (OSError, ValueError, KeyError, TypeError):
                continue
    return max(ends, default=None)


def idle(out: Path, now: float, night: dict, live=live_gates, cpu=None) -> str:
    """Why the machine is not idle, "" when it is; the CPU (a 3 s sample) is asked last."""
    if gates := live(out, now):
        return f"a gate lives ({', '.join(gates[:3])})"
    end = last_end(out)
    if end is not None and now - end < night["idle_minutes"] * 60:
        return f"the last gate ended {(now - end) / 60:.0f} min ago, under nightly.idle_minutes {night['idle_minutes']}"
    busy = (cpu or core.CPU)()
    return f"the CPU is at {busy:.0f}%, not under nightly.idle_cpu {night['idle_cpu']}%" \
        if busy >= night["idle_cpu"] else ""


def due(state: dict, head: str, now: float, hour: int, night: dict, idle_why) -> str:
    """Why a tick does not start the nightly now, "" when it does; `idle_why()` is asked last."""
    runs = state.get("runs") or []
    last = runs[-1] if runs else None
    if not in_hours(hour, night["hours"]):
        return f"{hour:02d}h is outside nightly.hours {night['hours'][0]:02d}-{night['hours'][1]:02d}h"
    if last and last["sha"] == head:
        return f"main has not moved since {head[:8]}"
    if last and now - last["started"] < DAY_S - SLACK_S:
        return f"the last began {(now - last['started']) / 3600:.1f} h ago"
    return idle_why()


def facts(config: dict, head: str, last: str, now: float) -> dict:
    """The range since the last nightly (its first: `main`'s first-parent commit of a day before), its merges, and
    per part the range's own plan ran (`gate.build_plan`, as a lane's gate of it would): its picked files, or None
    (whole). `picked` is None when the plan could not be made: no misses are counted then."""
    import gate
    main = config["main"]
    day_ago = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now - DAY_S))
    old = last or core.git("rev-list", "-1", "--first-parent", f"--before={day_ago}", head, cwd=main) or head
    merges = int(core.git("rev-list", "--count", "--merges", "--first-parent", f"{old}..{head}", cwd=main))
    try:
        plan = gate.build_plan(config, head, old, None, None, None)
        picked = {p["name"]: p.get("picked") if "picked" in p else None for p in plan["parts"]}
    except (SystemExit, OSError, KeyError, TypeError, ValueError):
        picked = None
    return {"old": old, "merges": merges, "picked": picked}


def missed(result: dict, picked: dict | None) -> list[str]:
    """The trip wire's misses: `part:file` (or `part:id`) of each NEW red the range's plan did not run: its part
    skipped, or its file not in the part's pick."""
    import gate_history
    if picked is None:
        return []
    out = []
    for p in result.get("parts") or []:
        for item in p.get("new") or []:
            name, held = p.get("name", "?"), picked.get(p.get("name"), [])
            if name in picked and (held is None or gate_history.file_of(item, held)):
                continue
            miss = f"{name}:{item.get('file') or item.get('id', '?')}"
            out += [] if miss in out else [miss]
    return out


def settle(run: dict, result: dict | None, now: float) -> dict | None:
    """The run's result: kept, else from its gate's json written after its start, else NO-RESULT after NO_RESULT_S;
    None while its gate may still run."""
    if run.get("result"):
        return run["result"]
    if result and str(result.get("sha", ""))[:8] == run["sha"][:8] and result.get("at", 0) >= run["started"]:
        return {"verdict": result.get("verdict", "?"), "at": result["at"],
                "new": [i.get("id", "?") for p in result.get("parts") or [] for i in p.get("new") or []],
                "missed": missed(result, run.get("picked"))}
    if now - run["started"] > NO_RESULT_S:
        return {"verdict": "NO-RESULT", "at": round(now), "new": [], "missed": []}
    return None


def short(red: str) -> str:
    """A red by its file (`tests/test_x.py::T::t` is `test_x.py`); an id with no `::` as it is."""
    return red.split("::")[0].replace("\\", "/").split("/")[-1] if "::" in red else red


def line(run: dict, result: dict) -> str:
    word = result["verdict"]
    if word == "NEW-RED":
        named = list(dict.fromkeys(short(r) for r in result["new"]))[:NAMED]
        word += f" {len(result['new'])} ({', '.join(named)})"
    return f"NIGHTLY {run['sha'][:8]} {word} merges {run['old'][:8]}..{run['sha'][:8]} ({run['merges']})"


def trip(runs: list[dict], now: float) -> list[str]:
    n = sum(len(r["result"].get("missed") or []) for r in runs
            if r.get("result") and r["result"].get("at", 0) >= now - WEEK_S)
    return [f"NIGHTLY trip: {n} NEW reds this week in tests the lanes' plans did not run"] if n > TRIP else []


def gate_argv(head: str, config_path: str | None) -> list[str]:
    """The whole gate of `head`: every part, none reused (a night's run is the whole suite), in the gate line."""
    more = ["--config", config_path] if config_path else []
    return [sys.executable, "-I", "-X", "utf8", str(HERE / "gate.py"), *more, "run", head, "--all", "--fresh", "--queue"]


def start(config: dict, state: dict, head: str, now: float, spawn, config_path: str | None = None) -> str:
    runs = state.setdefault("runs", [])
    f = facts(config, head, runs[-1]["sha"] if runs else "", now)
    spawn(gate_argv(head, config_path))
    runs.append({"sha": head, **f, "started": round(now)})
    del runs[:-KEEP]
    return (f"nightly: started {head[:8]}, merges {f['old'][:8]}..{head[:8]} ({f['merges']}), "
            f"its result: gate.py wait {head[:8]}")


def tick(config: dict, now: float, hour: int, spawn=None, live=live_gates, cpu=None, force: bool = False,
         dry: bool = False, config_path: str | None = None) -> str:
    """Settles the runs whose gate json came in, then starts the nightly when `due` (`force`: now); one line, kept
    as the state's `tick`. `dry`: the line a tick now would say, nothing started or written."""
    out = core.out_dir(config)
    state, night = load(out / STATE), settings(config)
    for run in state.get("runs") or []:
        if not run.get("result") and (got := settle(run, load(out / f"{run['sha'][:8]}.json") or None, now)):
            run["result"] = got
    head = core.git("rev-parse", "refs/heads/main", cwd=config["main"])
    why = "" if force else due(state, head, now, hour, night, lambda: idle(out, now, night, live, cpu))
    if dry:
        runs = state.get("runs") or []
        since = f"main moved since {runs[-1]['sha'][:8]}" if runs else "no nightly yet"
        return f"nightly --dry: not due, {why}" if why else f"nightly --dry: due, would start {head[:8]} ({since}, idle)"
    if not spawn:
        from autodeploy import spawn
    said = f"nightly: not due, {why}" if why else start(config, state, head, now, spawn, config_path)
    state["tick"] = f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(now))} {said}"
    save(out / STATE, state)
    return said


def status(config: dict, now: float) -> str:
    out = core.out_dir(config)
    state = load(out / STATE)
    runs = state.get("runs") or []
    lines = []
    if runs:
        last = runs[-1]
        got = settle(last, load(out / f"{last['sha'][:8]}.json") or None, now) or {"verdict": "RUNNING", "new": []}
        lines = [line(last, got)] + trip(runs[:-1] + [{**last, "result": got}], now)
    lines = lines or ["nightly: none yet"]
    if state.get("tick"):
        lines.append(f"last tick: {state['tick']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    config_path = None
    if len(argv) == 3 and argv[1] == "--config":
        argv, config_path = argv[:1], argv[2]
    if argv not in (["tick"], ["--dry"], ["start"], ["status"]):
        print(f"{USAGE} [--config <machine.json>]", file=sys.stderr)
        return 2
    config, now = core.load(config_path), time.time()
    os.chdir(config["main"])  # the plan's git runs in the main tree
    if argv[0] == "status":
        print(status(config, now))
        return 0
    try:
        print(tick(config, now, time.localtime(now).tm_hour, force=argv[0] == "start", dry=argv[0] == "--dry",
                   config_path=config_path))
        return 0
    except Exception as exc:  # noqa: BLE001 - a scheduler shows nothing: the error goes into the state
        said = f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(now))} ERROR {type(exc).__name__}: {exc}"
        if argv[0] != "--dry":
            state = load(core.out_dir(config) / STATE)
            state["tick"] = said
            save(core.out_dir(config) / STATE, state)
        print(said, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
