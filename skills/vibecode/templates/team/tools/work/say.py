"""`flow.py say <role or job> "<text>"`: one message from the agent that runs it into another agent's session, by the
watchdog's `send`: agents ask each other directly, not through the coordinator.

`<role or job>`: a role (`architect`), a whole word or phrase of a session title, or a full session id; looked up
among the coordinator's agents (`sessions.Real`), never the sender and never a `helper`. Several at work fit: listed,
nothing sent. Idle over `cold.COLD_MIN` (60) min: refused, a message would re-read its whole context. An id finds any
agent of this project (`projectID`; the server holds every project's sessions), so an answer reaches a sender that is not
the coordinator's child (`ANSWER`, the last line, names it).
Line 1 of the message is always `From: <role>, another agent, not the owner`, the role read from OpenCode by
`OPENCODE_SESSION_ID`; no session there: nothing is sent. A text with backticks goes in single quotes.
Each message sent is one line of `<main tree>/.work/flow/say.log`: when, who, to whom, the text.
Exit 0 sent; 1 nothing sent, and why; 2 usage."""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import os
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `-I` leaves it off
import cold  # noqa: E402
import flow  # noqa: E402
import sessions  # noqa: E402
import watchdog  # noqa: E402

ANSWER = ('Your reply here does not reach that agent. If it asks something, answer by running '
          '`python3 -I -X utf8 tools/work/flow.py say {} "<answer>"`.')


def name(s: dict) -> str:
    return f"{s.get('agent')} {s['id']} \"{s.get('title') or ''}\""


def find(who: str, rows: list[dict]) -> list[dict]:
    """The sessions `who` names: by its whole title, else its role, else a whole word or phrase of its title."""
    low = who.casefold()
    for fits in (lambda s: (s.get("title") or "").casefold() == low, lambda s: s.get("agent") == low,
                 lambda s: flow.token(who, s.get("title"))):
        if hits := [s for s in rows if fits(s)]:
            return hits
    return []


def refuse(why: str, rows=()) -> int:
    print("\n".join([f"say: nothing sent: {why}", *(f"  {name(s)}" for s in rows)]), file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    if len(argv) != 2 or not all(a.strip() for a in argv) or argv[0].startswith("-"):
        print('usage: flow.py say <role or job> "<text>"', file=sys.stderr)
        return 2
    who, text, real, now = argv[0].strip(), argv[1].strip(), sessions.Real(), time.time()
    sid = os.environ.get("OPENCODE_SESSION_ID", "")
    me = real.get(sid) if sid else "no OPENCODE_SESSION_ID"
    if isinstance(me, str) or not me.get("agent"):
        return refuse(f"who sends it is unknown ({me if isinstance(me, str) else 'a session without a role'})")
    if who.startswith("ses_"):
        got = real.get(who)
        if isinstance(got, str) or not got.get("agent") or not me.get("projectID") or got.get("projectID") != me["projectID"]:
            return refuse(f"no other agent of this project fits '{who}'")
        rows = hits = [got]
    else:
        parent = real.coordinator()
        rows = real.sessions(parent) if parent else None
        if rows is None:
            return refuse("the coordinator's agents can't be listed")
        rows = [s for s in rows if s["id"] != sid and s.get("agent") != "helper"]
        hits = find(who, rows)
    warm = [s for s in hits if cold.verdict(s, now)[0] != "COLD"]
    if not hits or who == sid:
        return refuse(f"no other agent fits '{who}'; at work:",
                      [s for s in rows if cold.verdict(s, now)[0] != "COLD"])
    if not warm:
        return refuse(f"idle over {cold.COLD_MIN} min, ask the coordinator:", hits[:5])
    if len(warm) > 1:
        return refuse(f"{len(warm)} fit '{who}', name one by its title or id:", warm)
    to = warm[0]
    ok, out = watchdog.send(to["id"], f"From: {me['agent']}, another agent, not the owner\n{text}\n\n{ANSWER.format(sid)}")
    if not ok:
        return refuse(f"the send to {name(to)} failed: {out}")
    log = flow.main_work(real.repo) / "flow" / "say.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8", newline="\n") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {name(me)} -> {name(to)}: {' '.join(text.split())}\n")
    print(f"sent to {name(to)}; an answer comes as a message, go on with your work")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
