"""Empty capacity while work waits, for `coord-watch.py`'s `main` (a builder once sat idle 77 min with work in the
inbox, and the watchdog watched only stuck children, gates and locks). Zero LLM, read-only but for MERGED_SEEN; each
key holds no count, so an ack outlives a count's change.

- idle-builder: the coordinator's children of agent `builder`, adopted ones too (OpenCode db `session_v2`, not
  archived; `children`) busy (in a turn, idle on a background shell of their own: `ready.shelled`, or parked on their
  gate: `coord-watch.parked_sessions`), under the cap (`cap`), no builder spawned, started or ended a turn for
  IDLE_MIN (so the count held that long) and the coordinator itself IDLE_MIN old, while `<work>/inbox/product.md`
  holds a startable row: stamped (`- YYYY-MM-DD HH:MM (<who>) <id>: ...`, `HH:Mx` and `` `<id>` `` too) under
  `ready.READY_H` old, not held (its line says `After v3`, `parked` or `folded into`: `HELD`), no
  `<work>/<id>/report*.md`, no builder child titled with `<id>` or touching its report (`ready.reports`), and no other
  batch's report under a day old, as new as the row, opening (before its first `## `) with `<id>`: folded there. A
  fix round (`<batch>-r2`, `-3`, `-minor`, or a row naming `.work/<batch>/review`) is given while a builder names
  `<batch>` or `<batch>`'s folder has a report or review newer than the row. Not "newer than the last turn start":
  any builder's turn resets that. The cap unread: `idle-builder-cap`.
- idle-integrator-<batch>: the batch's newest `review*.md` (`ready.newest`) whose verdict (`ready.first`: its line 1 when final,
  else `ready.judged`) is READY TO MERGE, IDLE_MIN (INTEGRATOR_MIN while an `integrator` child of the coordinator is
  busy, shelled or parked: its queue can run past an hour) to `ready.READY_H` old, and not merged by git (`ready.done`:
  its `head=` or branch in main, a round's `-r<n>`/`-rev` merge too) nor closed (`CLOSED <batch>` in its newest
  report); the line ends in the verdict's `(head=<sha>)`. Git, not a log `MERGED <id>` line:
  the log is the coordinator's own word, the one that lapsed; git is the merge itself.
- merge-drought: no first-parent merge on the main tree's `main` for DROUGHT_H while DROUGHT_BUILDERS or more `ses_`
  keys of `<work>/watch/expect.json` owe a `READY <batch>` (a reviewer's `READY TO MERGE` is no builder's); it names
  the nearest READY (`drought`). READYs once stacked up for hours while more builders were spawned.
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import importlib.util
import json
import re
import sqlite3
import subprocess
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `-I` leaves it off
import role_data  # noqa: E402  (pi's sessions beside opencode's: `connect`)

HERE = Path(__file__).resolve().parent
IDLE_MIN = 15  # 3 runs of the 5-min watchdog
INTEGRATOR_MIN = 60  # a busy integrator quiets a READY TO MERGE this long: past it, its queue is stuck
DROUGHT_H, DROUGHT_BUILDERS = 2, 2  # merge-drought: hours without a merge, builders owing a READY
CORE = HERE.parents[1] / "docs" / "workflow" / "coordinator-core.md"  # the cap's one place
CAP = re.compile(r"At most \**(\d+) executors at once")  # its line
INBOX = Path("inbox") / "product.md"
MERGED_SEEN = Path("watch") / "idle-merged.json"  # [`<batch> <verdict line>`] seen merged or closed: never re-asked
# stamp (local time; `HH:Mx`, the minute's ten), id (bare or backticked), the row's own line
ROW = re.compile(r"^- (\d{4}-\d\d-\d\d \d\d:\d[\dx]) \([^)\n]*\) `?([\w.-]+)`?:([^\n]*)", re.M)
HELD = re.compile(r"\bafter v3\b|\bparked\b|\bfold(?:ed|s)? into\b", re.I)  # the inbox's words for a row on hold
FIX = re.compile(r"-(?:r\d+|(?<=[a-z]-)\d|minor)$")  # -r<N>, -minor, or one digit after a word (not -310, -1210)
PARENT = re.compile(r"\.work[\\/]+([\w.-]+)[\\/]+review")  # a row naming the review it fixes: its parent batch
ADOPTED = ("select json_extract(data, '$.state.input.sessionID') from session_part where session_id = ? and "
           "type = 'tool' and json_extract(data, '$.name') = 'subagent'")  # a follow-up by id: adopted (handover)


def _ready():
    """`ready.py` beside this file (`sys.path` holds no tool folder under `-I`)."""
    spec = importlib.util.spec_from_file_location("ready", HERE / "ready.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ready = _ready()


def cap(core: Path | None = None) -> int | None:
    """The executors' cap: the coordinator core's "At most N executors at once"; None when the line is gone."""
    try:
        m = CAP.search((core or CORE).read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    return int(m[1]) if m else None


def children(db: Path, parent: str, now: float, parked: set[str]):
    """([(id, agent, title, created, busy start, idle, busy)] in ms of `parent`'s `builder` and `integrator` children
    not archived, `parent`'s own created ms or 0), or None when the db can't say. Busy as `coord-beat.children` reads
    it, idle on a background shell of its own (`ready.shelled`: a builder whose suites run an hour sits idle in the
    db, and read as idle it would fire this all day), or parked on its gate. `parent`'s children include the ones it
    adopted: a `subagent` call of its own naming their `sessionID` (an adopted child keeps its first parent in the
    db)."""
    if not role_data.have_db(db):
        return None
    try:
        con = role_data.connect(db, timeout=2)
        try:
            rows = con.execute("select id, agent, title, time_created, time_busy, time_idle from session_v2 where "
                               "agent in ('builder', 'integrator') and coalesce(time_archived, 0) = 0 and "
                               f"(parent_id = ? or id in ({ADOPTED}))", (parent, parent)).fetchall()
            boss = con.execute("select time_created from session_v2 where id = ?", (parent,)).fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    turn = {r[0]: bool(r[4]) and (not r[5] or r[4] > r[5]) or r[0] in parked for r in rows}
    shell = ready.shelled(db, [sid for sid, on in turn.items() if not on], now * 1000)
    return ([(sid, agent, title or "", c or 0, b or 0, i or 0, turn[sid] or sid in shell)
             for sid, agent, title, c, b, i in rows], (boss[0] or 0) if boss else 0)


def startable(work: Path, now: float, db: Path, kids) -> list[tuple[str, str]]:
    """[(stamp, id)] of the inbox's startable rows (the module's rule)."""
    try:
        found = ROW.findall((work / INBOX).read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []
    rows = [(s, i, t, said) for s, i, said in found if not HELD.search(said) and not any((work / i).glob("report*.md"))
            and now - (t := time.mktime(time.strptime(s.replace("x", "0"), "%Y-%m-%d %H:%M"))) <= ready.READY_H * 3600]
    if not rows:
        return []
    named = "\n".join(t for _, _, t, *_ in kids) + "\n" + "\n".join(ready.reports(db, [k[0] for k in kids]).values())
    heads = []  # (mtime, folder, text before the first `## `): a report's opening names the rows it builds
    for p in work.glob("*/report*.md"):
        try:
            if now - (m := p.stat().st_mtime) <= ready.READY_H * 3600:
                heads.append((m, p.parent.name, re.split(r"^## ", p.read_text(encoding="utf-8", errors="replace"),
                                                         maxsplit=1, flags=re.M)[0]))
        except OSError:
            continue
    word = lambda i: re.compile(rf"(?<![\w.-]){re.escape(i)}(?![\w-])")  # noqa: E731

    def taken(i, t, said):
        if word(i).search(named) or any(m >= t and f != i and word(i).search(h) for m, f, h in heads):
            return True  # a builder named with it or touching its report; folded: another batch's report opens with it
        parent = (PARENT.search(said) or [None, FIX.sub("", i) if FIX.search(i) else None])[1]
        if not parent or parent == i or not (work / parent).is_dir():
            return False
        later = [p for g in ("report*.md", "review*.md") for p in (work / parent).glob(g) if p.stat().st_mtime > t]
        return bool(word(parent).search(named) or later)  # its owner lives, or the round was answered or judged
    return [(s, i) for s, i, t, said in rows if not taken(i, t, said)]


def idle_builder(work: Path, now: float, db: Path, team, n: int | None) -> list[str]:
    """The `idle-builder` line, or none (the module's rule); `team` as `children` gives it."""
    if team is None:
        return []  # coord-watch.py already says WATCH[db]
    if n is None:
        return ["WATCH[idle-builder-cap]: no \"At most N executors at once\" line in docs/workflow/coordinator-core.md: "
                "the idle-builder check has no cap (tools/work/idle_watch.py CAP)"]
    kids, boss = [k for k in team[0] if k[1] == "builder"], team[1]
    busy = sum(1 for *_, b in kids if b)
    since = max([boss / 1000] + [max(c, b, i) / 1000 for *_, c, b, i, _ in kids])  # the count's last change
    if busy >= n or (now - since) / 60 < IDLE_MIN:
        return []
    rows = startable(work, now, db, kids)
    if not rows:
        return []
    hm = lambda t: time.strftime("%H:%M", time.localtime(t))  # noqa: E731
    return [f"WATCH[idle-builder]: {busy} of {n} builders busy for {int((now - since) // 60)} min (since {hm(since)}) "
            f"while .work/inbox/product.md has {len(rows)} row(s) under {ready.READY_H} h with no report and no "
            f"builder, newest {max(rows)[1]} ({max(rows)[0][11:]}): give the next job"]


def idle_integrator(work: Path, now: float, merged, team=None) -> list[str]:
    """The `idle-integrator-<batch>` lines (the module's rule); `merged(rev)` as `ready.in_main`, `team` as `children`
    gives it (None: no coordinator named, no integrator known). A verdict line seen done is kept in
    `<work>/MERGED_SEEN` and never asked again: asking git each run took seconds cold."""
    busy = bool(team and any(k[1] == "integrator" and k[-1] for k in team[0]))
    out, seen = [], work / MERGED_SEEN
    try:
        was = set(json.loads(seen.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        was = set()
    kept = set()
    for folder in sorted({p.parent for p in work.glob("*/review*.md")}):
        review, batch = ready.newest(folder, "review"), folder.name
        try:
            age = (now - review.stat().st_mtime) / 60 if review else -1
            if not IDLE_MIN <= age <= ready.READY_H * 60:
                continue
            said = ready.first(review.read_text(encoding="utf-8", errors="replace"))
            report = ready.newest(folder, "report")
            text = report.read_text(encoding="utf-8", errors="replace") if report else ""
        except OSError:
            continue
        if not said or said[1] != "READY TO MERGE":
            continue
        if (key := f"{batch} {said[0].strip()}") in was:
            kept.add(key)  # only this window's: the file stays as small as the window
            continue
        if busy and age < INTEGRATOR_MIN:
            continue  # it works through its queue
        if ready.done(batch, said[0], merged, text):
            kept.add(key)
            continue
        sha = f" ({m[0]})" if (m := ready.SHA.search(said[0])) else ""
        out.append(f"WATCH[idle-integrator-{batch}]: {review} says READY TO MERGE {int(age)} min ago and main has no "
                   f"merge of it: start the integrator, or log CLOSED {batch} in its report{sha}")
    if kept != was:
        try:
            seen.parent.mkdir(parents=True, exist_ok=True)
            seen.write_text(json.dumps(sorted(kept)), encoding="utf-8")
        except OSError:
            pass  # the watchdog never crashes: the next run asks git again
    return out


def watch(work: Path, now: float, parent, db: Path, merged, core: Path | None = None, parked: set[str] = frozenset()) \
        -> list[str]:
    """Both checks' lines; the builders only with a coordinator (`parent`) named. `parked`: the sessions on a live
    gate (`coord-watch.parked_sessions`); `core`: the coordinator core holding the cap (CORE)."""
    team = children(db, parent, now, set(parked)) if parent else None
    return ((idle_builder(work, now, db, team, cap(core)) if parent else []) + idle_integrator(work, now, merged, team)
            + drought(work, now, merged))


def last_merge(repo: Path) -> float | None:
    """When main's newest first-parent merge was made; None outside a main tree (a test's tmp folder sits inside a
    worktree, whose git would answer) or with no merge."""
    if not (repo / ".git").is_dir():
        return None
    try:
        out = subprocess.run(["git", "-C", str(repo), "log", "-1", "--merges", "--first-parent", "--format=%ct", "main"],
                             capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return float(out) if out.isdigit() else None


def drought(work: Path, now: float, merged, last=None) -> list[str]:
    """The `WATCH[merge-drought]` line (module docstring). The nearest READY: a batch's newest report with a final READY
    line (`ready.ready_line`) up to `ready.READY_H` old, not done (`ready.done`); one whose newer review says CHANGES is
    out; a review newer than it saying READY TO MERGE or GREEN first, else the oldest. `last()`: the merge's time."""
    try:
        expect = json.loads((work / "watch" / "expect.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    n = sum(1 for k, v in (expect.items() if isinstance(expect, dict) else ())
            if k.startswith("ses_") and re.match(r"READY (?!TO MERGE\b)", str(v)))
    t = (last or (lambda: last_merge(work.parent)))() if n >= DROUGHT_BUILDERS else None
    if t is None or now - t < DROUGHT_H * 3600:
        return []
    near = []
    for folder in sorted({p.parent for p in work.glob("*/report*.md")}):
        report, review = ready.newest(folder, "report"), ready.newest(folder, "review")
        if report is None:
            continue  # only an off-pattern name (`report2.md`): `newest` takes none
        try:
            at, text = report.stat().st_mtime, report.read_text(encoding="utf-8", errors="replace")
            said, age = ready.ready_line(text), (now - at) / 60
            verdict = (ready.first(review.read_text(encoding="utf-8", errors="replace"))
                       if review and review.stat().st_mtime >= at else None)
        except OSError:
            continue
        if not said or age > ready.READY_H * 60 or verdict and verdict[1].startswith("CHANGES") or ready.done(
                folder.name, said[0], merged, text):
            continue
        good = bool(verdict) and verdict[1] in ("READY TO MERGE", "GREEN WITH NOTES", "GREEN")
        near.append((not good, -age, folder.name, f"its review says {verdict[1]}" if good
                     else f"READY {int(age)} min, no review verdict"))
    h, m = divmod(int((now - t) / 60), 60)
    pick = f"{min(near)[2]} ({min(near)[3]})" if near else "none open"
    return [f"WATCH[merge-drought]: no merge for {h} h {m} min, {n} builders in flight (expect.json): spawn no new "
            f"builder or gate A/B; land the nearest READY: {pick}"]
