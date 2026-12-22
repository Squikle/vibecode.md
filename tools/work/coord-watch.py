#!/usr/bin/env python3
"""The coordinator's watchdog: zero LLM, prints `OK hh:mm` or one `WATCH[key]: ...` line per problem. Exit 0 (2 on a
usage error). Run it beside each beat, or from any scheduler every 5 min; it reads `.work` (a pi seat's children:
`.work/pi-children`, `pi_sessions.py`) and the opencode database
and writes only `.work/watch/ack.json` (`ack`), `watch/ready-quiet.json` (`ready.py`), `watch/idle-merged.json`
(`idle_watch.py`) and its own beat.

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
- disk-low:      the main tree's drive under DISK_GB GB free (a build cache or old worktrees fill it unseen)
- off-<name>:    a heartbeat stale or missing (`alive.py`): each job of `tools/jobs/jobs.json` this checkout runs,
                 and each system of the optional `tools/work/critical.json`;
                 this watchdog's own beat, `watch/alive/watchdog`, is written after its lines
- guards-owed:   N owed guards of the lessons not shown built on main (`guards_owed.py`)
- python-stub:   the first `python` on PATH is a store stub (`python_stub.py`; `main` only: tests never run it)
- ready-<batch>: its newest report's last final READY line READY_MIN old, unreviewed, not done (merged or a line
                 `CLOSED <batch>`), no reviewer live (busy, on a gate or idle on its own background shell,
                 `ready.shelled`); ready-shape-<batch>: a newest report with no final READY line whose lane ended
                 (`ready.py`, state `watch/ready-quiet.json`)
- unrouted-<batch>: a review's verdict no line of `.work/coordinator-log.md` routed (`ready.unrouted`)
- cause-<batch>: a READY report whose merge `integrate.py` would refuse NO CAUSE (`ready.causeless`)
- ready-try-<batch>, ready-base-<batch>: a READY report `integrate.py` would refuse (its Try, its HANDOVER row), or
                 whose `base=` is not its merge-base with main (`ready.refused`)
- main-dirty, pins-stale: the main tree changed with no merge running; open pins a log line or a merge may have
                 settled (`tree_watch.py`, `news_pins.py`)
- hold-, lock-hog-, gate-slot<k>, wait-, idle-: a lock held long, a gate slot hung, a gate part that waits
                 (`lock_watch.py`); vault: `.work/vault-alert.json` (a vault conflict or miss, `tools/vault`)
- backlog-stale: N BACKLOG rows `needs grooming` now and 7 days ago (`backlog_stale.py`)
- retire-<id>:   the coordinator, or a child busy or active in the last CTX_MIN, past its role's retire
                 (`budget.retire`, `role_ctx.watch`): no follow-up to it passes the spawn gate; compaction-off: one
                 ran uncompacted past `role_ctx.compact_off` (the owner's config sets no compaction point)
- lessons-unfiled: N LESSON lines, report candidates or bad tags no lesson settles (`lessons.py check`)
- idle-builder, idle-integrator-<batch>, merge-drought: capacity idle while work waits (`idle_watch.py`)
- habits:        the coordinator's own last turns: mostly one call per step, polling or a big mean context
                 (`habit_watch.py`, audited hourly)
`ack` quiets a known key until a time (`off` drops it); a note instead of a time quiets it for good. A COUNTED key
(`guards-owed`, `pins-stale`, `backlog-stale`, `lessons-unfiled`) is stable and its line leads with its count: its ack holds while the
count is at most the acked one (`quieted`).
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
import shutil
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
QUIET_MIN, OWE_MIN = 70, 30    # a full gate runs in one foreground shell; a lane idle this long owes its line
UNSHIPPED_MIN = 360            # main unpushed this long
TREES_MAX = 40                 # merged worktrees pile up: `lane.py remove` the merged clean ones
DISK_GB = 20                   # the main tree's drive: a full one fails every gate and build at once
CTX_MIN = 360                  # a child's context is watched while it is busy or was active this recently
ACK = Path("watch") / "ack.json"
# each producer's line leads with its count (`tests/test_coord_watch.py::test_no_watch_key_holds_a_count`)
COUNTED = ("backlog-stale", "guards-owed", "pins-stale", "lessons-unfiled")
LEAD = re.compile(r"WATCH\[[^\]]+\]:? *(\d+)\b")  # a counted line's count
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


def base(key: str) -> tuple[str, int | None]:
    """`pins-stale-9` -> (`pins-stale`, 9) for a COUNTED base (the old shape, a count in the key: it killed the ack
    on any change, a drop too); any other key -> (key, None)."""
    m = re.fullmatch(r"(.+)-(\d+)", key)
    return (m[1], int(m[2])) if m and m[1] in COUNTED else (key, None)


def held(ack: dict, key: str, stamp: str):
    """(the live entry's key, its count or None) for `key` at `stamp`, or None: no live ack. A COUNTED key: its own
    entry, else the highest count of its live old-shape entries."""
    if key in ack and stamp < until_of(ack[key]):
        return key, (ack[key].get("count") if isinstance(ack[key], dict) else None)
    if key in COUNTED:
        old = [(n, k) for k in ack if (b := base(k))[0] == key and (n := b[1]) is not None and stamp < until_of(ack[k])]
        if old:
            return max(old)[1], max(old)[0]
    return None


def quieted(work: Path, now: float, lines: list[str]) -> list[str]:
    """The `WATCH[key]` lines `ack.json` does not quiet at `now`; other lines pass, an empty one not. A COUNTED line
    shows when its count grows past the acked one; an ack with no count gets this line's. The ack holds a count, not
    the set: one item settled and one new keeps the count, so the line stays quiet."""
    ack, stamp, out = load_ack(work), time.strftime("%Y-%m-%dT%H:%M", time.localtime(now)), []
    key = lambda p: p[6:p.index("]")] if p.startswith("WATCH[") and "]" in p else None  # noqa: E731
    for p in filter(None, lines):
        on, m = held(ack, key(p), stamp), LEAD.match(p)
        if on and m and key(p) in COUNTED:
            if on[1] is None:  # only an entry of the key itself lacks a count
                v = ack[on[0]]
                put_ack(work, on[0], until_of(v), v.get("why", "") if isinstance(v, dict) else "", int(m[1]))
                ack = load_ack(work)
            elif int(m[1]) > on[1]:
                on = None
        if not on:
            out.append(p)
    return out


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


def put_ack(work: Path, key: str, until: str | None, why: str = "", count: int | None = None) -> None:
    """Sets `key` (an object with `why` or `count`, else the bare time) or drops it (`until` None); a COUNTED key drops
    its old-shape entries too. A temp file and a rename."""
    ack = load_ack(work)
    for k in [k for k in ack if k == key or key in COUNTED and base(k) != (k, None) and base(k)[0] == key]:
        ack.pop(k)
    if until is not None:
        more = {k: v for k, v in (("why", why), ("count", count)) if v not in ("", None)}
        ack[key] = {"until": until, **more} if more else until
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


def kids(parent: str, work: Path):
    """`parent`'s children: OpenCode's from its database, pi's from `.work/pi-children` (`pi_sessions`); a pi seat's
    from `.work` only."""
    try:
        own = tool("pi_sessions").children(work, parent)
        if parent == tool("pi_sessions").seat(work):
            return own
        b = beat()
        return (b.children(b.opencode_db(), parent) or []) + own
    except Exception:  # the watchdog never crashes
        return None


def watched(parent, rows, now):
    """The sessions whose context the watchdog reads: the coordinator's own, then each child busy or active in the
    last CTX_MIN (`kids`' rows: id, title, updated in ms, busy, outcome); none without a coordinator."""
    if not parent:
        return []
    return [parent, *(k[0] for k in rows or [] if k[3] or now - k[2] / 1000 < CTX_MIN * 60)]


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
             shells=None, disk_gb=None, ctxs=None) -> list[str]:
    """The WATCH lines. `kids`: the children's rows (None: unread); `ahead`: main's lead on origin/main (`ahead()`);
    `merged(rev)`: the sha or `refs/heads/<batch>` is in main (`ready.in_main`; None: never); `asks(ids)`: {id: the
    batches whose report those children touched} (`ready.reports`; None: none); `again()`: a wait before a free lock
    is called idle (`lock_watch.watch`; None: none); `shells(ids)`: those idle on a background shell of their own
    (`ready.shelled`; None: none); `disk_gb`: GB free on the main tree's drive (None: unknown); `ctxs`:
    `role_ctx.contexts` of the coordinator and its recent children (None: none)."""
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
    if disk_gb is not None and disk_gb < DISK_GB:
        probs.append(f"WATCH[disk-low]: the main tree's drive has {disk_gb} GB free (< {DISK_GB}): no new gate or "
                     f"builder until a build cache or merged worktrees (`flow.py prune --yes`) are cleared")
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
    probs += beat().role_ctx.watch(ctxs or {}, parent) + tool("lessons").watch(work.parent, work, now)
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
        key, count = base(argv[1].removeprefix("WATCH[").rstrip(":").removesuffix("]"))  # `pins-stale-9`: count 9
        put_ack(work, key, until, argv[3] if len(argv) == 4 else "", count)
        print(f"ack {key}: {'dropped' if until is None else 'quiet until ' + until}")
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
    parent = opts.get("--parent") or tool("pi_sessions").seat(work, now) or beat().coordinator_id(work)
    ready, db = tool("ready"), beat().opencode_db()
    merged = lambda rev: ready.in_main(work.parent, rev)  # noqa: E731
    rows = kids(parent, work) if parent else []
    ids = watched(parent, rows, now)
    ctxs = beat().role_ctx.contexts(db, ids, HERE / "roles.json") if ids else {}
    probs = problems(work, parent, now, kids=rows, ahead=ahead(work.parent), merged=merged,
                     asks=lambda sids: ready.reports(db, sids), again=lambda: time.sleep(20),
                     shells=lambda sids: ready.shelled(db, sids), ctxs=ctxs,
                     disk_gb=round(shutil.disk_usage(work.parent).free / 1073741824, 1))
    parked = parked_sessions(work) if parent else set()
    probs += quieted(work, now, tool("idle_watch").watch(work, now, parent, db, merged, parked=parked))
    probs += quieted(work, now, tool("habit_watch").watch(work, now, parent))
    stub = tool("python_stub").lines() if (HERE / "python_stub.py").is_file() else []  # the win-compat pack's
    probs += quieted(work, now, stub)  # this machine's: not in `problems`
    print("\n".join(probs) if probs else f"OK {time.strftime('%H:%M', time.localtime(now))}")
    tool("alive").beat(work, "watchdog")  # after its lines: a run that crashes before them never beats
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
