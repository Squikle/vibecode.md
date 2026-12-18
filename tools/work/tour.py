"""The first-run tour: one step of `.work/first-run.md` at a time, so a start never reads the whole note.

Usage: python3 -I tools/work/tour.py [done | skip] [--now YYYY-MM-DDTHH:MM]
- no verb, a start: counts it; past MAX_STARTS starts or MAX_DAYS days after the first start it deletes the note and
  prints one line; else it prints the step due (its moment, its text, the roles it names that are `on`) and the tail.
- done: marks the step said and prints the next one; after the last it deletes the note.
- skip: deletes the note (the owner said to skip the tour, in any words).
No note: every verb prints nothing and exits 0. Line 1 of the note is its state, written by this tool alone.
Role lines come from tools/work/roles.json when the tour runs (`agent.description`, else `when`), never from the note.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import datetime, json, os, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NOTE = ROOT / ".work" / "first-run.md"
REGISTRY = ROOT / "tools" / "work" / "roles.json"
MAX_STARTS, MAX_DAYS = 10, 14  # the note expires after 10 starts or 14 days from the first start that read it
CAP = 700  # bytes a start reads of the tour
ROLE_CUT = 100  # bytes of a role's line
STATE = re.compile(r"^tour: done=(\d+) starts=(\d+) first=(\S+)")
ROLE = re.compile(r"\{role:([\w-]+)\}")
OVER = "The first-run tour is over ({why}): .work/first-run.md is deleted. Say so in one line."
TAIL = ("Said: `python3 -I tools/work/tour.py done` (the next; due too: join, at most 120 words)."
        " Owner says skip: `tour.py skip`.")


def parse(text: str) -> tuple[dict, list[dict]]:
    first, _, body = text.partition("\n")
    m = STATE.match(first)
    state = {"done": int(m.group(1)), "starts": int(m.group(2)), "first": m.group(3)} if m else \
        {"done": 0, "starts": 0, "first": "-"}
    steps = []
    for part in re.split(r"^## ", body, flags=re.M)[1:]:
        head, _, rest = part.partition("\n")
        moment = re.search(r"^when: (.+)$", rest, re.M)
        text = re.sub(r"^when: .+\n?", "", rest, flags=re.M).strip()
        steps.append({"n": head.strip(), "when": moment.group(1).strip() if moment else "",
                      "roles": ROLE.findall(text), "text": ROLE.sub("", text).strip()})
    return state, steps


def save(state: dict, text: str) -> None:
    line = f"tour: done={state['done']} starts={state['starts']} first={state['first']}"
    tmp = NOTE.with_suffix(".tmp")
    tmp.write_text(line + "\n" + text.partition("\n")[2], encoding="utf-8", newline="\n")
    os.replace(tmp, NOTE)


def cut(text: str, limit: int) -> str:
    raw = text.encode("utf-8")
    return text if len(raw) <= limit else raw[:limit - 3].decode("utf-8", "ignore").rstrip() + "..."


def role_lines(ids: list[str]) -> list[str]:
    try:
        roles = json.loads(REGISTRY.read_text(encoding="utf-8"))["roles"]
    except (OSError, ValueError, KeyError):
        return []
    out = []
    for rid in ids:
        r = roles.get(rid)
        if r and r.get("mode") == "on":
            line = (r.get("agent") or {}).get("description") or r.get("when") or ""
            line = re.sub(r" \(was: [^)]*\)|,? by [\w/.#-]+\.md", "", line)  # what it does, not where its brief is
            out.append(cut(f"- {rid}: {line}", ROLE_CUT))
    return out


def show(step: dict, total: int) -> str:
    """The step whole, then the role lines that fit under CAP, then the tail."""
    out = [f"Tour step {step['n']}/{total}, due {step['when']}: end your reply with it (not due: say nothing).",
           step["text"]]
    room = CAP - len("\n".join([*out, TAIL, "Roles, a clause each:"]).encode("utf-8")) - 1
    kept = []
    for line in role_lines(step["roles"]):
        if len(line.encode("utf-8")) + 1 > room:
            break
        kept.append(line)
        room -= len(line.encode("utf-8")) + 1
    return "\n".join([*out, *(["Roles, a clause each:", *kept] if kept else []), TAIL])


def end(why: str) -> str:
    NOTE.unlink(missing_ok=True)
    NOTE.with_suffix(".tmp").unlink(missing_ok=True)
    return OVER.format(why=why)


def when(s: str) -> datetime.datetime:
    """`fromisoformat` reading on 3.10 what 3.11 reads too: a `Z` suffix, a fraction of any length; else ValueError."""
    s = re.sub(r"\.(\d+)", lambda m: "." + (m[1] + "00000")[:6], re.sub(r"[Zz]$", "+00:00", s), count=1)
    t = datetime.datetime.fromisoformat(s)
    return t.astimezone().replace(tzinfo=None) if t.tzinfo else t  # the note's clock: local, no zone


def run(verb: str, now: datetime.datetime) -> str:
    if not NOTE.is_file():
        return ""
    text = NOTE.read_text(encoding="utf-8")
    state, steps = parse(text)
    if verb == "skip":
        return end("skipped")
    if verb == "done":
        state["done"] += 1
    else:
        state["starts"] += 1
        if state["first"] == "-":
            state["first"] = now.strftime("%Y-%m-%dT%H:%M")
        try:
            age = now - when(state["first"])
        except ValueError:  # a hand-edited first=: the clock starts again at this start, never a crash
            state["first"], age = now.strftime("%Y-%m-%dT%H:%M"), datetime.timedelta(0)
        if state["starts"] > MAX_STARTS or age >= datetime.timedelta(days=MAX_DAYS):
            return end("expired")
    if state["done"] >= len(steps):
        return end("all steps said")
    save(state, text)
    return show(steps[state["done"]], len(steps))


def main(argv: list[str]) -> int:
    now, args = datetime.datetime.now(), list(argv)
    if "--now" in args:
        i = args.index("--now")
        now, args = when(args[i + 1]), args[:i] + args[i + 2:]
    if len(args) > 1 or (args and args[0] not in ("done", "skip")):
        print("usage: tour.py [done | skip] [--now YYYY-MM-DDTHH:MM]", file=sys.stderr)
        return 2
    out = run(args[0] if args else "", now)
    if out:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
