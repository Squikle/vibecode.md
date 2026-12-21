"""The heartbeat's lines that read one file, one git status or the session database each (`coord-beat.py` imports
them and stays under its 400 lines): the integrator's queue, the knowledge map's review nudge, the main tree's stray
changes, the alerts not done, the checkpoint over its cap, the spawn gate's skips, the `helper` calls refused today and
the live coordinator's id (`watch/coordinator-id`: the beat's one write). The standard library only, but for
`checkpoint` and `gate_skips` (`role_gate.py`) and `helper_refused` (`cost.py`, `role_data.py`), all of this folder."""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import sqlite3
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DAY_MS = 24 * 3600 * 1000
PLANNING = ("docs/",)  # what the planning sessions and the coordinator edit in the main tree
STRAY_SHOWN = 5
ALERTS = Path("jobs") / "alerts.md"  # under the main tree's .work (tools/jobs/jobs.py)
COORDINATOR_ID = Path("watch") / "coordinator-id"  # under the main tree's .work


def here_on_path() -> None:
    if str(HERE) not in sys.path:  # `python -I` leaves it off
        sys.path.insert(0, str(HERE))


def ago(ms_then: float, now_ms: float) -> str:
    m = max(0, int((now_ms - ms_then) / 60000))
    return f"{m}m" if m < 120 else f"{m // 60}h" if m < 2880 else f"{m // 1440}d"


def queue(path: Path) -> list[str]:
    """The `## Next job` section's first lines and the `## Last job` line; else the file's first lines."""
    if not path.is_file():
        return [f"queue: no {path.name}"]
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    sections: dict[str, list[str]] = {}
    cur = None
    for ln in lines:
        if ln.startswith("## "):
            cur = ln[3:].strip().lower()
            sections[cur] = []
        elif cur is not None and ln.strip():
            sections[cur].append(ln.strip())
    nxt, last = sections.get("next job"), sections.get("last job")
    if nxt is None and last is None:
        return ["queue:"] + ["  " + ln[:110] for ln in lines if ln.strip()][:4]
    out = ["queue next: " + ((nxt or ["(none)"])[0][:100])] + ["  " + ln[:110] for ln in (nxt or [])[1:3]]
    return out + ["queue last: " + ((last or ["(none)"])[0][:100])]


def review(work: Path, now_ms: float) -> list[str]:  # kmap_review.write_due; `size`: the log's bytes at its count
    try:
        r = json.loads((work / "kmap" / "review.json").read_text(encoding="utf-8"))
        n, since = r["unreviewed"], r["since"] * 1000 or now_ms
        c, due = work / "kmap" / "candidates.jsonl", n > r["max"] or (n and now_ms - since >= r["days"] * DAY_MS)
        n = f"{n}+" if c.is_file() and c.stat().st_size != r.get("size") else n      # lines appended since its count
        if not due:
            return []
        return [f"kmap: {n} candidate links to review ({ago(since, now_ms)}): `kmap.py candidates --review`"]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def stray(status: str | None) -> list[str]:
    """One line naming each changed tracked file of the main tree outside the planning paths (a lane that wrote into
    the main tree instead of its worktree), from `git status --porcelain --untracked-files=no`. Report only; [] when
    there is none or the status could not be read (None)."""
    files = []
    for ln in (status or "").splitlines():
        path = ln[3:].split(" -> ")[-1].strip('"')
        if path and not path.startswith(PLANNING):
            files.append(path)
    if not files:
        return []
    more = " ..." if len(files) > STRAY_SHOWN else ""
    return [f"main tree: {len(files)} changed, not a planning path: {', '.join(files[:STRAY_SHOWN])}{more}"]


def main_status(here: Path) -> str | None:
    """`git status --porcelain --untracked-files=no` of the worktree on branch `main`; None when git fails or no
    worktree holds `main`."""
    def git(*a: str, cwd: Path) -> str | None:
        try:
            d = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=30, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None
        return d.stdout if d.returncode == 0 else None
    for block in (git("worktree", "list", "--porcelain", cwd=here) or "").split("\n\n"):
        lines = block.splitlines()
        if "branch refs/heads/main" in lines and lines[0].startswith("worktree "):
            return git("status", "--porcelain", "--untracked-files=no", cwd=Path(lines[0][9:]))
    return None


def alerts(work: Path) -> list[str]:
    """One line while `jobs/alerts.md` holds a pin not done: an ` ALERT ` line not starting `done `, as `jobs.py`
    counts them (a pin the push missed, its coordinator idle, shows nowhere else)."""
    try:
        lines = (work / ALERTS).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    n = sum(1 for ln in lines if " ALERT " in ln and not ln.startswith("done "))
    return [f"alerts: {n} not done"] if n else []


def checkpoint(work: Path) -> list[str]:
    """A warning while `.work/coordinator-now.md` (read whole at each start, pushed into each compaction) is over
    `role_gate.NOW_CAP`; the spawn gate refused every spawn past it, and no spawn waits on a scratch file's size."""
    here_on_path()
    import role_gate
    try:
        size = (work / "coordinator-now.md").stat().st_size
    except OSError:
        return []
    if size <= role_gate.NOW_CAP:
        return []
    return [f"WARN checkpoint: .work/coordinator-now.md is {size} B, over {role_gate.NOW_CAP} B: trim it (done parts to "
            "an archive with a pointer); no spawn is refused for it"]


def gate_skips(work: Path, now_ms: float) -> list[str]:
    """A warning while the spawn gate let a call through unchecked in 7 days: a `skip` (no database) or an `ERROR`
    (a crash), from `role_gate.records` (`.work/telemetry/spawn-gate.log`)."""
    here_on_path()
    import role_gate
    n = {"skip": 0, "error": 0}
    for r in role_gate.records(work, now_ms / 1000):
        if r["decision"] in n:
            n[r["decision"]] += 1
    if not (n["skip"] or n["error"]):
        return []
    return [f"WARN gate: {n['skip']} skipped, {n['error']} ERROR in 7 days, a spawn went unchecked "
            f"(.work/{role_gate.LOG.as_posix()})"]


def coordinator_id(work: Path) -> str | None:
    """The session the last beat that knew its parent named (`name_coordinator`); None when there is none."""
    try:
        return (work / COORDINATOR_ID).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def name_coordinator(work: Path, sid: str) -> None:
    """Write `sid` down as the live coordinator, where `jobs.py` pushes alerts; untouched when it already says so. A
    failed write leaves the beat a beat."""
    if coordinator_id(work) == sid:
        return
    try:
        (work / COORDINATOR_ID).parent.mkdir(parents=True, exist_ok=True)
        (work / COORDINATOR_ID).write_text(sid + "\n", encoding="utf-8")
    except OSError:
        pass


def helper_refused(db: Path, now_ms: float) -> list[str]:
    """`HELPER refused <n> (first: <role>, <time>)`: the `helper` calls the setup refused in this project's sessions
    written in the last 24 h (`cost.helper_of`); none, or a database it cannot read: no line."""
    here_on_path()
    import cost
    import role_data
    if not role_data.have_db(db):
        return []
    try:
        con = role_data.connect(db)
        try:
            found = role_data.sessions(con, int(now_ms - DAY_MS))
            calls = cost.helper_of(con, list(found))
        finally:
            con.close()
    except sqlite3.Error:
        return []
    refused = sorted((h["first"][0], found[sid]["role"], h["refused"]) for sid, h in calls.items() if h["refused"])
    if not refused:
        return []
    first = time.strftime("%m-%d %H:%M", time.localtime(refused[0][0] / 1000))
    return [f"HELPER refused {sum(r[2] for r in refused)} (first: {refused[0][1]}, {first})"]
