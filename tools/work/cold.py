"""`flow.py prompt <ses_id> [--warm "<why>"]`: may a follow-up go to this session? The prompt cache lives about 60 min,
so a session idle longer re-reads its whole context on the follow-up (a cold resume costs about 2 fresh prompts).

  RUNNING   busy after its last idle, or no `time.idle`: a follow-up joins its run; exit 0
  WARM <m>  idle COLD_MIN or less, or longer with `--warm "<why>"` (logged in `<work>/flow/warm.log`); exit 0
  COLD <m>  idle over COLD_MIN: refused, and the fresh prompt of its batch (`flow-templates/resume.md`; a reviewer's
            title: `review.md`), its first read `progress.md` or the newest report; exit 1
`verdict` is the one rule: a spawn check may call it too.
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import re
import sqlite3
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `-I` leaves it off
import flow  # noqa: E402
import role_data  # noqa: E402  (pi's sessions beside opencode's: `connect`)

COLD_MIN = 60    # the prompt cache's life
REVIEWER = re.compile(r"^\s*(?:delta\s+|re-)?review\b", re.I)
TITLE = re.compile(r"^\s*(?:lane:?|build|review|delta review|re-review|resume|merge)\s+([\w.-]+)", re.I)  # no worktree's


def verdict(session: dict, now: float) -> tuple[str, int]:
    """A `session.list` row's state: (`RUNNING`, 0), or (`WARM`|`COLD`, minutes idle)."""
    t = session.get("time") or {}
    busy, idle = t.get("busy"), t.get("idle")
    if not idle or (busy and busy > idle):
        return "RUNNING", 0
    m = int(max(0.0, now - idle / 1000) // 60)
    return ("COLD" if m > COLD_MIN else "WARM"), m


def session(db: Path, sid: str) -> dict | None:
    """`sid`'s `session_v2` row in `session.list`'s shape; None when it has none or the database is unreadable."""
    try:
        con = role_data.connect(db, timeout=2)
        try:
            row = con.execute("select id, title, time_updated, time_busy, time_idle from session_v2 where id = ?",
                              (sid,)).fetchone()
        finally:
            con.close()
    except (sqlite3.Error, SystemExit):  # SystemExit: no database at all (role_data.connect)
        return None
    if not row:
        return None
    return {"id": row[0], "title": row[1] or "", "time": dict(zip(("updated", "busy", "idle"), row[2:]))}


def batch(repo, title: str) -> str:
    """The batch of a title: a worktree's branch that is a whole token of it, else the word after its role."""
    tree = flow.branch_of(title, [w for w in flow.worktrees(repo) if w.get("branch") not in (None, *flow.QUIET)])
    m = TITLE.match(title)
    return tree["branch"] if tree else m[1] if m else "<fill: batch>"


def check(repo, work: Path, sid: str, warm: str = "", db: Path | None = None,
          now: float | None = None) -> tuple[int, str]:
    """(exit code, what to print) for `flow.py prompt <sid>`."""
    now = now or time.time()
    if db is None:
        db = flow.load("coord_beat", HERE / "coord-beat.py").opencode_db()
    if not db or not role_data.have_db(db):
        return 1, (f"flow prompt: no opencode database at {db}: set XDG_DATA_HOME to the folder that holds "
                   "opencode/opencode.db\n")
    s = session(Path(db), sid)
    if not s:
        return 1, f"flow prompt: no session {sid} in the opencode database ({db})\n"
    state, m = verdict(s, now)
    if state == "RUNNING":
        return 0, f"RUNNING {sid} ({s['title']}): a follow-up joins its run\n"
    if state == "COLD" and warm:
        (work / "flow").mkdir(parents=True, exist_ok=True)
        with (work / "flow" / "warm.log").open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M', time.localtime(now))} {sid} idle {m} min "
                    f"({s['title']}): {warm}\n")
        return 0, f"WARM {m} min (--warm: {warm}): send the follow-up to {sid}\n"
    if state == "WARM":
        return 0, f"WARM {m} min: send the follow-up to {sid} (the subagent tool's sessionID)\n"
    kind = "review" if REVIEWER.match(s["title"]) else "resume"
    text = flow.prompt(kind, flow.facts(repo, work, batch(repo, s["title"])))
    return 1, (f"COLD {m} min: {sid} ({s['title']}) idle over {COLD_MIN} min; a follow-up re-reads its whole "
               f"context. Spawn a fresh session with:\n\n{text}")


def main(argv: list[str], repo: Path | None = None) -> int:
    args, warm = list(argv), ""
    if "--warm" in args:
        k = args.index("--warm")
        warm = args[k + 1].strip() if k + 1 < len(args) else ""
        if not warm:
            return usage()
        del args[k:k + 2]
    if len(args) != 1 or not args[0].startswith("ses_"):
        return usage()
    repo = repo or Path.cwd()
    code, text = check(repo, flow.main_work(repo), args[0], warm)
    if missing := sorted(set(flow.FILL.findall(text))):
        print("flow prompt: not found, fill by hand: " + ", ".join(missing), file=sys.stderr)
    print(text, end="")
    return code


def usage() -> int:
    print('usage: flow.py prompt <ses_id> [--warm "<why its context is needed>"]', file=sys.stderr)
    return 2
