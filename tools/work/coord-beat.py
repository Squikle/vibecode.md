#!/usr/bin/env python3
"""The coordinator's heartbeat in at most 25 lines: `python3 -I -X utf8 tools/work/coord-beat.py [--parent ses_..]`.

One call instead of five: the pacer's usage line (`pacer.py status --json` from the opt-in kit, skipped when
missing), the alerts not done (`.work/jobs/alerts.md`), the spawn gate's skips in 7 days
(`.work/telemetry/spawn-gate.log`), the `helper` calls refused in the last 24 h (through `cost.py`), a tracked file
changed in the main tree outside `docs/` (a lane's stray write; those four: `beat_lines.py`), the latest gate verdict
per sha (`.work/ci/<sha8>.json` and `.only.json`, a run folder with no verdict yet, a run `gate.py cancel` killed), the
machine locks
(`.work/<name>.lock`, `tools/ci/lock.py`'s: holder and age; a running or failed autodeploy too), the gates waiting for
a lock or a CPU slot (`beat_waits.py`: the `waiting for` lines of each run's `gate.log`; not a gate whose `gate.pid` is
gone), the coordinator's child sessions (not archived) with how long each has been quiet and its last turn's
context in k, `HEAVY` over its role's ceiling (`role_ctx.py`: a follow-up gets a fresh session, unless its prompt holds a
`Needs its context:` line) (the opencode database
read-only for the children; with no database, `opencode session list --format json` for the top level), the head of
`.work/integrator-queue.md`, and a nudge from `.work/kmap/review.json`.

Read-only but for `.work/watch/coordinator-id`: it takes no lock and starts nothing but `git`, the pacer and
`opencode session list`.
The standard library only, so it runs the same on every OS. `--selftest` checks it on a scratch `.work`.
The coordinator is `--parent`, else `$OPENCODE_SESSION_ID` when that session has children; either is written to
`.work/watch/coordinator-id` (not a `--parent` naming another session than the beat's own), where the core-keep plugin
looks for the coordinator's session. Else a guess, which writes nothing: that file's session when the top level lists
it, else the newest top-level session titled "coordinator", each only when updated within `LIVE_H` hours.
Unknown arguments are an error."""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python -I` leaves it off
from beat_lines import (COORDINATOR_ID, DAY_MS, ago, alerts, checkpoint, coordinator_id, gate_skips,  # noqa: E402,F401
                        helper_refused, main_status, name_coordinator, queue, review, stray)  # COORDINATOR_ID: tests
from beat_waits import gone, waiting, waits  # noqa: E402,F401  (`waits`, `gone`: coord-watch.py)
import oc_cli  # noqa: E402
import role_ctx  # noqa: E402
import role_data  # noqa: E402  (pi's sessions beside opencode's: `connect`)
MAX_LINES = 25
GATES, KIDS = 5, 8  # gate rows, child rows
RUNNING_S = 3600  # a run folder with no verdict counts as running this long
LIVE_H = 6  # a guessed coordinator was updated within this many hours
USAGE = "usage: coord-beat.py [--parent ses_<id>] [--work <main tree>/.work] [--selftest]"


def run(cmd: list[str], timeout: int = 60) -> str:
    """A command's stdout, or "" when it is missing, fails or hangs. By its path: Windows can't start a `.cmd` shim
    (npm's `opencode`) by its bare name."""
    try:
        out = subprocess.run([shutil.which(cmd[0]) or cmd[0], *cmd[1:]], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout if out.returncode == 0 else ""


def main_work() -> Path:
    """`<main tree>/.work`: the parent of the git common dir of this script's checkout."""
    common = run(["git", "-C", str(HERE), "rev-parse", "--path-format=absolute", "--git-common-dir"], 20).strip()
    return (Path(common).parent if common else HERE.parents[1]) / ".work"


def pacer() -> list[str]:
    """The pacer's usage line from `pacer.py status --json` (it writes nothing): `$PACER_PY` when set, else the
    opt-in kit's install, `<config>/opencode/plugins/pacer/pacer.py`. No pacer: no line."""
    conf = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode" / "plugins" / "pacer"
    script = Path(os.environ.get("PACER_PY") or conf / "pacer.py")
    if not script.is_file():
        return []
    out = run([sys.executable, "-I", str(script), "status", "--json"], 30).strip().splitlines()
    try:
        d = json.loads(out[-1])
    except (IndexError, ValueError):
        d = {}
    if d.get("ok") and d.get("line"):
        return [str(d["line"])[:200]]
    return ["PACE ? (no usage reading: pacer.py failed or no valid token)"]


def red_name(red) -> str:
    """A new red as `file::test`, cut short: the gate writes a dict with its `id` (or a plain name)."""
    name = str(red.get("id") or red.get("name") or red) if isinstance(red, dict) else str(red)
    return name.rsplit("/", 1)[-1][:48]


def gates(ci: Path, now_ms: float) -> list[str]:
    """The newest GATES shas: the full run's verdict (else the `--only` one), its age, its new reds."""
    if not ci.is_dir():
        return [f"gates: no {ci}"]
    runs: dict[str, dict] = {}
    for f in ci.glob("*.json"):
        m = re.fullmatch(r"([0-9a-f]{8})(\.only)?\.json", f.name)
        if not m:
            continue
        r = runs.setdefault(m[1], {"t": 0.0})
        r["t"] = max(r["t"], f.stat().st_mtime)
        r["only" if m[2] else "full"] = f
    for d in ci.iterdir():
        mark = d / "cancelled"  # `gate.py cancel` (`gate_cancel.py`): newer than the json, the run's last word
        if d.is_dir() and re.fullmatch(r"[0-9a-f]{8}", d.name) and mark.is_file() \
                and mark.stat().st_mtime >= runs.get(d.name, {}).get("t", 0):
            runs[d.name] = {"t": mark.stat().st_mtime, "cancelled": True}
        elif d.is_dir() and re.fullmatch(r"[0-9a-f]{8}", d.name) and d.name not in runs:
            t = max((p.stat().st_mtime for p in d.iterdir()), default=d.stat().st_mtime)
            if now_ms / 1000 - t < RUNNING_S:
                runs[d.name] = {"t": t, "running": True}
    rows = []
    for sha, r in sorted(runs.items(), key=lambda kv: -kv[1]["t"])[:GATES]:
        if r.get("running"):
            rows.append(f"  {sha} RUNNING? (no verdict yet, logs {ago(r['t'] * 1000, now_ms)} old)")
            continue
        if r.get("cancelled"):
            rows.append(f"  {sha} CANCELLED ({ago(r['t'] * 1000, now_ms)} ago, gate.py cancel)")
            continue
        f = r.get("full") or r["only"]
        try:
            g = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rows.append(f"  {sha} UNREADABLE {f.name}")
            continue
        new = sorted({red_name(n) for p in g.get("parts", []) for n in p.get("new", [])})
        tail = f" new: {', '.join(new[:2])}{' +%d' % (len(new) - 2) if len(new) > 2 else ''}" if new else ""
        kind = "" if "full" in r else " (--only)"
        shipped = " shipped" if g.get("shipped") else ""
        rows.append(f"  {sha} {g.get('verdict', '?')}{kind}{shipped} {ago(r['t'] * 1000, now_ms)} ago{tail}")
    return [f"gates (newest {len(rows)}):"] + rows if rows else ["gates: none yet"]


def locks(work: Path, now_ms: float) -> list[str]:
    """Each machine lock: the file `<name>.lock` (`tools/ci/lock.py`), holding `<who> <time>`."""
    found = sorted(p for p in work.glob("*.lock") if p.is_file()) if work.is_dir() else []
    parts = deploy(work / "deploy", now_ms)
    if not found and not parts:
        return ["locks: none held"]
    for p in found:
        try:
            text = p.read_text(encoding="utf-8", errors="replace").split()
        except OSError:
            text = []
        parts.append(f"{p.name} {text[0] if text else '?'} {ago(p.stat().st_mtime * 1000, now_ms)}")
    return ["locks: " + " | ".join(parts)]


def deploy(d: Path, now_ms: float) -> list[str]:
    """Autodeploy (`tools/ci/autodeploy.py`, opt-in): a running deploy and a failed last one; nothing when quiet."""
    out = []
    if (d / "run.lock").is_file():
        out.append(f"deploy running {ago((d / 'run.lock').stat().st_mtime * 1000, now_ms)}")
    try:
        s = json.loads((d / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {}
    if s.get("word") == "FAIL":
        out.append(f"deploy FAIL {str(s.get('head', '?'))[:8]} at {str(s.get('at', '?'))[11:16]} "
                   f"(tools/ci/autodeploy.py status)")
    return out


def top_sessions() -> list[dict]:
    try:
        rows = json.loads(run([oc_cli.which() or "opencode", "session", "list", "--format", "json", "-n", "40"])
                          or "[]")
    except ValueError:
        return []
    return [r for r in rows if isinstance(r, dict) and "id" in r]


def opencode_db() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or "")  # relative: invalid (XDG spec); `/x`: absolute to Node
    return (base if base.root else Path.home() / ".local" / "share") / "opencode" / "opencode.db"


def children(db: Path, parent: str) -> list[tuple] | None:
    """(id, title, updated, busy, outcome) of `parent`'s children not archived, newest first; None when the db can't
    say (no file, another schema: the caller falls back to the CLI list). Archiving sets `time_updated` to now: an
    archived dead lane read as "ended 2 min ago"."""
    if not role_data.have_db(db):
        return None
    try:
        con = role_data.connect(db, timeout=2)
        try:
            rows = con.execute("select id, title, time_updated, time_busy, time_idle, idle_outcome from session_v2 "
                               "where parent_id = ? and coalesce(time_archived, 0) = 0 "
                               "order by time_updated desc limit 40", (parent,)).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    return [(i, t or "", u or 0, bool(b) and (not idle or b > idle), o) for i, t, u, b, idle, o in rows]


def pick_parent(arg: str | None, top: list[dict], db: Path, work: Path | None = None,
                now_ms: float | None = None) -> str | None:
    """The coordinator (the module's rule). A push updates the session it lands in, so a guess by `updated` alone fed
    itself: a retired coordinator got every alert."""
    env = os.environ.get("OPENCODE_SESSION_ID")
    known = arg or (env if env and children(db, env) else None)
    if known:
        if work and (not arg or not env or arg == env):  # `--parent <old id>`: a look at its children, no naming
            name_coordinator(work, known)
        return known
    now_ms = time.time() * 1000 if now_ms is None else now_ms
    live = [s for s in top if now_ms - s.get("updated", 0) < LIVE_H * 3600 * 1000]
    named = coordinator_id(work) if work else None
    if named in {s["id"] for s in live}:
        return named
    coords = [s for s in live if "coordinator" in str(s.get("title", "")).lower()]
    return max(coords, key=lambda s: s.get("updated", 0))["id"] if coords else None


def sessions(parent_arg: str | None, now_ms: float, top: list[dict] | None = None, db: Path | None = None,
             work: Path | None = None) -> list[str]:
    top = top_sessions() if top is None else top
    db = opencode_db() if db is None else db
    parent = pick_parent(parent_arg, top, db, work, now_ms)
    kids = children(db, parent) if parent else None
    if kids is None:  # no database: the top level only, as the CLI lists it
        recent = [s for s in top if now_ms - s.get("updated", 0) < DAY_MS][:KIDS]
        if not recent:
            return ["sessions: none in the last day" if top else "sessions: opencode gave no list"]
        return ["sessions (top level, quiet for):"] + [
            f"  {s['id'][-8:]} {ago(s.get('updated', 0), now_ms):>4} {str(s.get('title', ''))[:60]}" for s in recent]
    live = [k for k in kids if k[3]] + [k for k in kids if not k[3] and now_ms - k[2] < DAY_MS]
    if not live:
        return [f"children of {parent[-8:]}: none in the last day"]
    ctx = role_ctx.contexts(db, [k[0] for k in live[:KIDS]], HERE / "roles.json")
    rows = [" ".join(w for w in (f"  {i[-8:]} {'BUSY' if busy else (o or 'idle')[:9]:>9} quiet {ago(u, now_ms):>4}",
                                 role_ctx.cell(ctx.get(i, (None, None))), t[:46]) if w)
            for i, t, u, busy, o in live[:KIDS]]
    more = f" (+{len(live) - KIDS} more)" if len(live) > KIDS else ""
    return [f"children of {parent[-8:]} ({sum(k[3] for k in kids)} busy){more}:"] + rows


def beat(work: Path, parent: str | None, now_ms: float, top=None, db=None, status=False) -> list[str]:
    """`status`: the main tree's porcelain status as given (the selftest's); False reads it (`main_status`)."""
    top = top_sessions() if top is None else top
    db = opencode_db() if db is None else db
    tree = stray(main_status(HERE) if status is False else status)
    out = pacer() + alerts(work) + checkpoint(work) + gate_skips(work, now_ms) + helper_refused(db, now_ms) + tree
    out += review(work, now_ms)
    out += gates(work / "ci", now_ms) + locks(work, now_ms)
    out += waiting(work / "ci", now_ms)
    out += sessions(parent, now_ms, top, db, work) + queue(work / "integrator-queue.md")
    return out[:MAX_LINES]


def scratch(tmp: str, now: float) -> tuple[Path, Path, Path, Path]:
    """The selftest's scratch `.work`, a killed gate's run, a session database and a fake pacer under `tmp`."""
    work = Path(tmp) / ".work"
    (work / "ci" / "deadbeef").mkdir(parents=True)
    (work / "ci" / "deadbeef" / "unit.log").write_text("x", encoding="utf-8")
    (work / "ci" / "deadbeef" / "gate.log").write_text(
        "e2e: waiting for e2e or e2e2, held by ci-x since 1 and ci-y since 2\nunit: waiting for 3 of 3 cpu slots\n"
        "$ unit\n", encoding="utf-8")
    (work / "ci" / "deadbeef" / "gate.pid").write_text(f"pid {os.getpid()}\n", encoding="utf-8")  # alive: kept
    dead = Path(tmp) / "w2" / "ci" / "0badc0de"  # a killed gate: its pid is gone (no real pid is that odd high)
    dead.mkdir(parents=True)
    (dead / "gate.log").write_text("unit: waiting for 1 of 1 cpu slots\n", encoding="utf-8")
    (dead / "gate.pid").write_text("pid 4194303\nsession ses_x\n", encoding="utf-8")
    for i in range(7):
        new = [{"id": "e2e/a.spec.ts::b"}] if i == 0 else []
        g = {"verdict": "GREEN" if i else "NEW-RED", "parts": [{"new": new}]}
        f = work / "ci" / f"{i:08x}.json"
        f.write_text(json.dumps(g), encoding="utf-8")
        os.utime(f, (now / 1000 - 60 * (i + 1),) * 2)
    (work / "ci" / "00000002").mkdir()  # its gate cancelled after its older run's json
    (work / "ci" / "00000002" / "cancelled").write_text("by ses_a\n", encoding="utf-8")
    (work / "ci" / "00000003").mkdir()  # cancelled, then run again: its json is the newer word
    (work / "ci" / "00000003" / "cancelled").write_text("by ses_a\n", encoding="utf-8")
    os.utime(work / "ci" / "00000003" / "cancelled", (now / 1000 - 3600,) * 2)
    f = work / "ci" / "00000001.only.json"
    f.write_text('{"verdict": "KNOWN-RED"}', encoding="utf-8")
    os.utime(f, (now / 1000 - 600,) * 2)
    (work / "e2e.lock").write_text("RV16 2026-11-24T12:19:22-05:00", encoding="utf-8")
    (work / "perf.lock").write_text("LANE2 2026-11-24", encoding="utf-8")
    (work / "e2e.lock.d").mkdir()  # the old shell script's folder lock: not a hold any more
    (work / "deploy").mkdir()
    (work / "deploy" / "state.json").write_text(
        '{"word": "FAIL", "head": "cafef00d99", "at": "2026-11-24 13:05:00"}', encoding="utf-8")
    (work / "integrator-queue.md").write_text("# q\n\nrules\n\n## Next job\n\nmerge x\n\n## Last job\n\nINT9 ok\n",
                                             encoding="utf-8")
    (work / "jobs").mkdir()
    (work / "jobs" / "alerts.md").write_text("2026-11-29 06:45 ALERT a: x\ndone 2026-11-29 07:00 ALERT b: y\n",
                                            encoding="utf-8")
    (work / "telemetry").mkdir()
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now / 1000 - 60))
    (work / "telemetry" / "spawn-gate.log").write_text(f"{stamp} ses_a builder fresh pass\n"
                                                      f"{stamp} ses_a builder fresh ERROR (crash: OSError)\n",
                                                      encoding="utf-8")
    db = Path(tmp) / "oc.db"
    con = sqlite3.connect(db)
    con.execute("create table session_v2 (id, parent_id, title, time_updated, time_busy, time_idle, idle_outcome,"
                " time_archived)")
    kids = [("ses_kid1", "ses_boss", "LANE1 build", now - 60000, now - 9e5, None, None, None),
            ("ses_kid2", "ses_boss", "RV1 review", now - 3e6, now - 9e6, now - 3e6, "succeeded", None),
            ("ses_old", "ses_boss", "OLD", now - 3 * DAY_MS, 1, 2, "succeeded", None),
            ("ses_gone", "ses_boss", "GONE", now, 1, 2, "failed", now)]
    con.executemany("insert into session_v2 values (?,?,?,?,?,?,?,?)", kids)
    con.execute("alter table session_v2 add column agent")
    con.execute("update session_v2 set agent = 'builder' where id in ('ses_kid1', 'ses_kid2')")
    con.execute("create table session_message (session_id, type, seq, data)")
    con.executemany("insert into session_message values (?, 'assistant', 1, ?)", [
        (sid, json.dumps({"tokens": {"input": 2, "cache": {"read": n, "write": 1000}}}))
        for sid, n in (("ses_kid1", 155000), ("ses_kid2", 40000))])
    con.commit()
    con.close()
    fake = Path(tmp) / "fake_pacer.py"
    fake.write_text('print(\'{"ok": true, "line": "PACE 12:00 | mode GO lanes<=5"}\')\n', encoding="utf-8")
    return work, dead, db, fake


def selftest() -> int:
    now = time.time() * 1000
    with tempfile.TemporaryDirectory() as tmp:
        work, dead, db, fake = scratch(tmp, now)
        before = sorted((p, p.stat().st_mtime) for p in Path(tmp).rglob("*"))
        top = [{"id": "ses_boss", "title": "project coordinator", "updated": now}]
        os.environ.pop("OPENCODE_SESSION_ID", None)
        os.environ["PACER_PY"] = str(Path(tmp) / "none.py")
        out = beat(work, None, now, top, db, " M src/x.py\n M docs/BACKLOG.md\n")
        flat = "\n".join(out)
        os.environ["PACER_PY"] = str(fake)
        paced = pacer()
        checks = {
            "at most 25 lines": len(out) <= MAX_LINES,
            "no pacer, no line": not flat.startswith("PACE"),
            "pacer's usage line": paced == ["PACE 12:00 | mode GO lanes<=5"],
            "newest five gates": "gates (newest 5)" in flat and "00000003" in flat and "00000004" not in flat,
            "a running gate": "deadbeef RUNNING?" in flat,
            "a cancelled gate": "00000002 CANCELLED" in flat and "00000002 GREEN" not in flat,
            "a run after its cancel": "00000003 GREEN" in flat and "00000003 CANCELLED" not in flat,
            "a new red named": "00000000 NEW-RED" in flat and "a.spec.ts" in flat,
            "full verdict over --only": "00000001 GREEN" in flat and "--only" not in flat,
            "locks": "e2e.lock RV16" in flat and "perf.lock LANE2" in flat and ".lock.d" not in flat,
            "a gate waiting": "waiting: deadbeef e2e: e2e or e2e2, held by ci-x and ci-y (0m)" in flat,
            "a started part no longer waits": "cpu slots" not in flat,
            "a dead gate's waits dropped": waits(dead.parent, now) == [],
            "deploy FAIL in locks": "deploy FAIL cafef00d at 13:05" in flat,
            "busy child": "BUSY" in flat and "LANE1 build" in flat,
            "a child over its ceiling is HEAVY": "156k HEAVY LANE1 build" in flat,
            "a child under it shows its context": " 41k RV1 review" in flat and "41k HEAVY" not in flat,
            "idle child with outcome": "succeeded" in flat and "RV1 review" in flat,
            "old child dropped": "OLD" not in flat,
            "archived child dropped": "GONE" not in flat,
            "alerts not done": "alerts: 1 not done" in out,
            "a gate skip or ERROR": "WARN gate: 0 skipped, 1 ERROR in 7 days, a spawn went unchecked "
                                    "(.work/telemetry/spawn-gate.log)" in out,
            "a stray write named": "main tree: 1 changed, not a planning path: src/x.py" in out,
            "queue next and last": "queue next: merge x" in flat and "queue last: INT9 ok" in flat,
            "read-only": before == sorted((p, p.stat().st_mtime) for p in Path(tmp).rglob("*")),
            "no db: top level": "top level" in "\n".join(sessions(None, now, top, Path(tmp) / "none.db")),
            "no locks": locks(Path(tmp) / "nowhere", now) == ["locks: none held"],
            "unknown arg refused": main(["--bogus"]) == 2 and main(["x"]) == 2,
        }
    bad = [k for k, ok in checks.items() if not ok]
    if bad:
        print(flat)
    print(f"SELFTEST {'FAIL: ' + '; '.join(bad) if bad else 'OK'} ({len(checks)} checks)")
    return 1 if bad else 0


def main(argv: list[str]) -> int:
    opts, it = {}, iter(argv)
    for a in it:
        if a == "--selftest" and not opts:
            opts["selftest"] = True
        elif a in ("--parent", "--work") and a not in opts:
            opts[a] = next(it, None)
            if not opts[a] or opts[a].startswith("--"):
                print(f"{a} needs a value\n{USAGE}", file=sys.stderr)
                return 2
        else:
            print(f"unknown argument: {a}\n{USAGE}", file=sys.stderr)
            return 2
    if opts.get("selftest"):
        if len(opts) > 1:
            print(USAGE, file=sys.stderr)
            return 2
        return selftest()
    work = Path(opts["--work"]) if "--work" in opts else main_work()
    print("\n".join(beat(work, opts.get("--parent"), time.time() * 1000)))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
