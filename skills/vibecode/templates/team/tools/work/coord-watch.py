#!/usr/bin/env python3
"""The coordinator's watchdog: zero LLM, prints `OK hh:mm` or one `WATCH[key]: ...` line per problem. Exit 0 (2 on a
usage error). Run it beside each beat, or from any scheduler every 5 min; it reads `.work` and the opencode database
and writes only `.work/watch/ack.json` (`ack`), `watch/ready-quiet.json` (`ready.py`) and its own beat.

python3 -I -X utf8 tools/work/coord-watch.py [--parent ses_...] [--work <main tree>/.work]
python3 -I -X utf8 tools/work/coord-watch.py ack <key> <HH:MM|+90m|+2h|+1d|YYYY-MM-DDTHH:MM|off> ["<why>"]

Problems (each one a lane that sat unseen for hours):
- quiet-<id>:    a child session BUSY but silent >= QUIET_MIN (a hung shell)
- stopped-<id>:  a child that ended without success (an aborted turn, an error) in the last 6 h
- owes-<id>:     a child idle >= OWE_MIN that still owes its line (`.work/watch/expect.json`
                 {"ses_...": "READY FOR REVIEW", "ses_..": "the verdict @2026-01-02T09:00"}: quiet till then),
                 unless a live gate names its session (`<run>/gate.pid`: it waits on that gate)
- verdict-<sha8>: each new gate verdict, for 15 min: a result no lane owes still gets an owner
- parked-<item>: an item set aside in `.work/watch/parked.json` ([{"item", "why", "due": "2026-01-02T09:00"}]) past due
- unshipped:     main ahead of origin/main, its oldest unpushed first-parent commit UNSHIPPED_MIN old or more
- worktrees:     over TREES_MAX worktrees
- off-<name>:    a heartbeat stale or missing (`alive.py`): each job of `tools/jobs/jobs.json` this checkout runs,
                 and each system of the optional `tools/work/critical.json`;
                 this watchdog's own beat, `watch/alive/watchdog`, is written after its lines
- guards-owed-<N>: N owed guards of the lessons not shown built on main (`guards_owed.py`)
- python-stub:   the first `python` on PATH is a store stub (`python_stub.py`; `main` only: tests never run it)
- ready-<batch>: its newest report's last final READY line READY_MIN old, unreviewed, not done (merged or a line
                 `CLOSED <batch>`), no reviewer live (busy, on a gate or idle on its own background shell,
                 `ready.shelled`); ready-shape-<batch>: a newest report with no final READY line whose lane ended
                 (`ready.py`, state `watch/ready-quiet.json`)
- unrouted-<batch>: a review's verdict no line of `.work/coordinator-log.md` routed (`ready.unrouted`)
- cause-<batch>: a READY report whose merge `integrate.py` would refuse NO CAUSE (`ready.causeless`)
- ready-try-<batch>, ready-base-<batch>: a READY report `integrate.py` would refuse (its Try, its HANDOVER row), or
                 whose `base=` is not its merge-base with main (`ready.refused`)
- main-dirty, pins-stale-<N>: the main tree changed with no merge running; open pins a log line or a merge may have
                 settled (`tree_watch.py`, `news_pins.py`)
- hold-, lock-hog-, gate-slot<k>, wait-, idle-: a lock held long, a gate slot hung, a gate part that waits
                 (`lock_watch.py`); vault: `.work/vault-alert.json` (a vault conflict or miss, `tools/vault`)
- backlog-stale-<N>: N BACKLOG rows `needs grooming` now and 7 days ago (`backlog_stale.py`)
`ack` quiets a known key until a time (`off` drops it); a note instead of a time quiets it for good.
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import importlib.util
import json
import os
import re
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
QUIET_MIN, OWE_MIN = 70, 30    # a full gate runs in one foreground shell; a lane idle this long owes its line
UNSHIPPED_MIN = 360            # main unpushed this long
TREES_MAX = 40                 # merged worktrees pile up: `lane.py remove` the merged clean ones
ACK = Path("watch") / "ack.json"
USAGE = ("usage: coord-watch.py [--parent ses_<id>] [--work <main tree>/.work]\n"
         "       coord-watch.py ack <key> <HH:MM|+90m|+2h|+1d|YYYY-MM-DDTHH:MM|off> [\"<why>\"]")


def tool(name: str, file: str | None = None):
    """A tool beside this file, by its module name (`file`: its file name when that differs)."""
    spec = importlib.util.spec_from_file_location(name, HERE / (file or f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def beat():
    """`coord-beat.py`: the main tree's `.work`, the children, the parked gates."""
    return tool("coord_beat", "coord-beat.py")


# --- ack -----------------------------------------------------------------------------------------------------------

def load_ack(work: Path) -> dict:
    try:
        got = json.loads((work / ACK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def until_of(value) -> str:
    """The time an entry quiets until, `YYYY-MM-DDTHH:MM` (an object's `until`); a note as it is."""
    v = str(value.get("until", "")) if isinstance(value, dict) else str(value)
    return re.sub(r"^(\d{4}-\d\d-\d\d) (\d\d:\d\d)", r"\1T\2", v)


def quieted(work: Path, now: float, lines: list[str]) -> list[str]:
    """The `WATCH[key]` lines `ack.json` does not quiet at `now`; other lines pass."""
    ack, stamp = load_ack(work), time.strftime("%Y-%m-%dT%H:%M", time.localtime(now))
    key = lambda p: p[6:p.index("]")] if p.startswith("WATCH[") and "]" in p else None
    return [p for p in lines if p and not (key(p) in ack and stamp < until_of(ack[key(p)]))]


def parse_until(text: str, now: float) -> str:
    """`HH:MM` (the next one), `+90m`, `+2h`, `+1d`, `YYYY-MM-DD[T ]HH:MM` -> `YYYY-MM-DDTHH:MM`; ValueError else."""
    if m := re.fullmatch(r"\+(\d+)([mhd])", text):
        return time.strftime("%Y-%m-%dT%H:%M", time.localtime(now + int(m[1]) * {"m": 60, "h": 3600, "d": 86400}[m[2]]))
    if m := re.fullmatch(r"(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d)", text):
        return f"{m[1]}T{m[2]}"
    if re.fullmatch(r"\d\d:\d\d", text):
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        if f"{day}T{text}" <= time.strftime("%Y-%m-%dT%H:%M", time.localtime(now)):
            day = time.strftime("%Y-%m-%d", time.localtime(now + 86400))
        return f"{day}T{text}"
    raise ValueError(f"a time ack can't read: {text!r} (HH:MM, +90m, +2h, +1d or YYYY-MM-DDTHH:MM)")


def put_ack(work: Path, key: str, until: str | None, why: str = "") -> None:
    """Sets `key` (an object with `why`, else the bare time) or drops it (`until` None); a temp file and a rename."""
    ack = load_ack(work)
    if until is None:
        ack.pop(key, None)
    else:
        ack[key] = {"until": until, "why": why} if why else until
    path = work / ACK
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(ack, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# --- problems ------------------------------------------------------------------------------------------------------

def ahead(repo: Path):
    """(commits main has that origin/main lacks, the time its oldest first-parent one landed), None when even or
    there is no origin/main."""
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=30).stdout.split()
    try:
        landed = git("log", "--first-parent", "--reverse", "--format=%ct", "origin/main..main")
        return (int(git("rev-list", "--count", "origin/main..main")[0]), float(landed[0])) if landed else None
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def kids(parent: str):
    try:
        b = beat()
        return b.children(b.opencode_db(), parent) or []
    except Exception:  # the watchdog never crashes
        return None


def parked_sessions(work: Path) -> set[str]:
    """The sessions a live gate names in its `gate.pid` (a lane that waits on its gate owes nothing yet); a dead
    gate's (`coord-beat.gone`) parks no one."""
    out, b = set(), beat()
    for pid in (work / "ci").glob("*/gate.pid"):
        if b.gone(pid.parent):
            continue
        try:
            out |= set(re.findall(r"ses_\w+", pid.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            pass
    return out


def problems(work: Path, parent, now: float, kids=None, ahead=None, merged=None, asks=None, again=None,
             shells=None) -> list[str]:
    """The WATCH lines. `kids`: the children's rows (None: unread); `ahead`: main's lead on origin/main (`ahead()`);
    `merged(rev)`: the sha or `refs/heads/<batch>` is in main (`ready.in_main`; None: never); `asks(ids)`: {id: the
    batches whose report those children touched} (`ready.reports`; None: none); `again()`: a wait before a free lock
    is called idle (`lock_watch.watch`; None: none); `shells(ids)`: those idle on a background shell of their own
    (`ready.shelled`; None: none)."""
    hm = lambda t: time.strftime("%H:%M", time.localtime(t))
    mins = lambda t: int((now - t) // 60)
    stamp = time.strftime("%Y-%m-%dT%H:%M", time.localtime(now))
    name = lambda line: (re.match(r"ALERT critical off: ([\w.-]+),", line) or [0, "registry"])[1]
    probs = [f"WATCH[off-{name(line)}]: {line}" for line in tool("alive").alerts(work, now, skip=("watchdog",))]
    try:
        expect = json.loads((work / "watch" / "expect.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        expect = {}
    if parent:
        if kids is None:
            probs.append("WATCH[db]: couldn't read the children from the opencode db")
        waiting = parked_sessions(work)
        for i, title, upd, busy, outcome in kids or []:
            q = mins(upd / 1000)
            owes = str(expect.get(i, ""))
            until = re.search(r"@(\d{4}-\d\d-\d\dT\d\d:\d\d)", owes)  # local time, full stamp (no midnight wrap)
            if busy and q >= QUIET_MIN:
                probs.append(f"WATCH[quiet-{i[-8:]}]: {title[:50]} BUSY but quiet {q} min")
            elif not busy and outcome and outcome != "succeeded" and q < 360:
                probs.append(f"WATCH[stopped-{i[-8:]}]: {title[:50]} ended '{outcome}' {q} min ago")
            elif not busy and owes and q >= OWE_MIN and not (until and stamp < until[1]) and i not in waiting:
                probs.append(f"WATCH[owes-{i[-8:]}]: {title[:50]} idle {q} min, still owes {owes.split('@')[0].strip()}")
    for f in sorted((work / "ci").glob("*.json")):
        if not re.fullmatch(r"[0-9a-f]{8}\.json", f.name):
            continue
        try:
            if now - f.stat().st_mtime > 900:
                continue
            v = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        red = [f"{p.get('name')} {p.get('failed', 0)}" + (" ERROR" if p.get("error") else "")
               for p in v.get("parts", []) if isinstance(p, dict) and (p.get("failed") or p.get("error"))]
        probs.append(f"WATCH[verdict-{f.stem}]: gate {f.stem} {v.get('verdict')} at {hm(f.stat().st_mtime)}"
                     f"{': ' + ', '.join(red) if red else ''}. Whose? Make sure its lane acts on it")
    try:
        for p in json.loads((work / "watch" / "parked.json").read_text(encoding="utf-8")):
            if str(p.get("due", "")) < stamp:
                slug = re.sub(r"[^a-z0-9]+", "-", str(p.get("item", "?")).lower()).strip("-")[:40]
                probs.append(f"WATCH[parked-{slug}]: {p.get('item')} parked ({p.get('why', '?')}), due "
                             f"{p.get('due', '?')}: bring it back, or move its due in .work/watch/parked.json")
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, AttributeError) as e:
        probs.append(f"WATCH[parked]: .work/watch/parked.json can't be read ({e}); a list of item, why, due")
    if ahead and mins(ahead[1]) >= UNSHIPPED_MIN:
        probs.append(f"WATCH[unshipped]: main is {ahead[0]} commits ahead of origin/main since {hm(ahead[1])} "
                     f"({mins(ahead[1]) // 60} h): push it after a full gate")
    linked = work.parent / ".git" / "worktrees"  # the main tree's own + each linked one, no git call
    trees = 1 + sum(1 for _ in linked.iterdir()) if linked.is_dir() else 0
    if trees > TREES_MAX:
        probs.append(f"WATCH[worktrees]: {trees} worktrees (> {TREES_MAX}): `lane.py remove` the merged clean ones")
    ready, merged = tool("ready"), merged or (lambda rev: False)
    parked = (parked_sessions(work) if parent else set()) | (shells or (lambda ids: set()))([k[0] for k in kids or []])
    ids = ready.live_ids(kids or [], parked)
    probs += ready.lines(work, now, ready.live(kids or [], parked), merged,
                         lambda: list((asks or (lambda sids: {}))(ids).values()),
                         sure=bool(parent) and kids is not None)  # no children read: a seen quiet holds
    probs += ready.unrouted(work, now, merged) + ready.causeless(work, now, merged)
    probs += ready.refused(work, now, merged)
    probs += tool("guards_owed").watch(work) + tool("tree_watch").watch(work, now)  # main's, a few git calls each
    probs += tool("lock_watch").watch(work, now, beat().waits(work / "ci", now * 1000), again)
    probs += tool("backlog_stale").watch(work.parent, now)
    if (work / "vault-alert.json").exists():
        probs.append("WATCH[vault]: .work/vault-alert.json exists (a vault conflict or miss): `tools/vault/README.md`")
    return quieted(work, now, probs)


def main(argv: list[str]) -> int:
    now = time.time()
    if argv[:1] == ["ack"]:
        if len(argv) not in (3, 4):
            print(USAGE, file=sys.stderr)
            return 2
        work = beat().main_work()
        try:
            until = None if argv[2] == "off" else parse_until(argv[2], now)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        put_ack(work, argv[1], until, argv[3] if len(argv) == 4 else "")
        print(f"ack {argv[1]}: {'dropped' if until is None else 'quiet until ' + until}")
        return 0
    opts, it = {}, iter(argv)
    for a in it:
        if a in ("--parent", "--work") and a not in opts:
            opts[a] = next(it, None)
            if not opts[a] or opts[a].startswith("--"):
                print(f"{a} needs a value\n{USAGE}", file=sys.stderr)
                return 2
        else:
            print(f"unknown argument: {a}\n{USAGE}", file=sys.stderr)
            return 2
    work = Path(opts["--work"]) if "--work" in opts else beat().main_work()
    parent = opts.get("--parent") or beat().coordinator_id(work)
    ready = tool("ready")
    probs = problems(work, parent, now, kids=kids(parent) if parent else [], ahead=ahead(work.parent),
                     merged=lambda rev: ready.in_main(work.parent, rev),
                     asks=lambda sids: ready.reports(beat().opencode_db(), sids), again=lambda: time.sleep(20),
                     shells=lambda sids: ready.shelled(beat().opencode_db(), sids))
    probs += quieted(work, now, tool("python_stub").lines())  # this machine's: not in `problems`
    print("\n".join(probs) if probs else f"OK {time.strftime('%H:%M', time.localtime(now))}")
    tool("alive").beat(work, "watchdog")  # after its lines: a run that crashes before them never beats
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
