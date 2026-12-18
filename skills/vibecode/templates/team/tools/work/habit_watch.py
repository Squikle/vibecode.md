"""The coordinator's own token habits, for `coord-watch.py`'s `main`: `WATCH[habits]` when its live session's last
WINDOW turns (`session-audit.habits`, read from OpenCode's database) pass a smell of `session-audit.py`'s SMELLS
line: ONE_CALL_SHARE or more of its tool steps with one call (at least ONE_CALL_MIN steps), POLLS or more
sleep-between-checks calls, or a mean context over AVG_CTX (session-audit's constants, so both lines judge by the
same thresholds; this one skips ONE_CALL_RUN and judges only the last WINDOW turns). Why: one coordinator ran 3,567 of
4,167 steps with one call, 65 polling steps and ~174k context per step for 3 days; the SMELLS line showed it, and only
a retired session's audit printed it.

Audited at most every AUDIT_MIN per coordinator session (`.work/watch/habits.json`: {session: {"at", "line"}});
between audits the last line repeats, so the watchdog's repeat and an ack (`coord-watch.py ack habits ...`) see one
stable key. Each write drops the entries due again (an ended session's too), so the file never grows. Zero LLM; it
writes only that file and never raises.
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import importlib.util
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
AUDIT_MIN = 60   # a whole session is read from the database: hourly is enough for a habit
WINDOW = 200     # the last turns judged: an old habit already fixed stops showing
STATE = Path("watch") / "habits.json"


def sa():
    """`session-audit.py`, beside this file."""
    spec = importlib.util.spec_from_file_location("session_audit", HERE / "session-audit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_session(sid: str):
    """The session's export shape from OpenCode's database, None when it is not there (no `opencode` export call)."""
    return sa().from_db(sid)


def line(h: dict) -> str | None:
    """The `WATCH[habits]` line for `session-audit.habits`' counts, None when none passes its constant."""
    a, bad = sa(), []
    if h["steps"] >= a.ONE_CALL_MIN and h["one"] / h["steps"] >= a.ONE_CALL_SHARE:
        bad.append(f"{h['one']}/{h['steps']} tool steps with one call (>= {a.ONE_CALL_SHARE:.0%}): put independent "
                   "calls in one step, a planned sequence in one script")
    if h["polls"] >= a.POLLS:
        bad.append(f"{h['polls']} sleep-between-checks calls (>= {a.POLLS}): one foreground run with a long timeout")
    if h["avg_ctx"] > a.AVG_CTX:
        bad.append(f"mean context {h['avg_ctx'] / 1e3:.0f}k (> {a.AVG_CTX / 1e3:.0f}k): hand big reads to `helper`, "
                   "write the checkpoint and resume fresh")
    return f"WATCH[habits]: your last {h['turns']} turns: " + "; ".join(bad) if bad else None


def load_state(work: Path) -> dict:
    try:
        got = json.loads((work / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def fresh(seen, now: float) -> bool:
    """A state entry audited less than AUDIT_MIN ago: its line repeats; any other is audited again."""
    return isinstance(seen, dict) and isinstance(seen.get("at"), (int, float)) and now - seen["at"] < AUDIT_MIN * 60


def watch(work: Path, now: float, parent: str | None, load=None) -> list[str]:
    """The coordinator `parent`'s habits line (a list of at most one), audited again once AUDIT_MIN passed since its
    last audit; `load(sid)`: the session's export shape (default `load_session`)."""
    if not parent:
        return []
    state = load_state(work)
    seen = state.get(parent)
    if fresh(seen, now):
        return [seen["line"]] if isinstance(seen.get("line"), str) and seen["line"] else []
    try:
        o = (load or load_session)(parent)
        got = line(sa().habits(o, WINDOW)) if o else None
    except Exception:  # the watchdog never crashes: an unreadable session is no line
        return []
    state = {k: v for k, v in state.items() if fresh(v, now)}  # a stale entry is audited again anyway: no growth
    state[parent] = {"at": now, "line": got}
    try:
        path = work / STATE
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass
    return [got] if got else []
