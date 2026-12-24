"""A planning pass: its rows wait until a fresh reviewer has compared the plan with the owner's words.

All of it stands in `.work/plan/<pass>/pass.md`, in the form of the older kit: `**ROWS:** 12 `sign-in`` names what the pass
plans, `**PLANNED:** ...` what may be built, `**CHECKED:** ...` is one line for each review, `**MORE:** ...` why there is one more than
usual. A row in no pass is not held.
`at=<time>` on a `ROWS` line says when the row came in: of two passes the one it came into last counts."""
import datetime
import hashlib
import re
import time
from pathlib import Path

import common

VERDICT = re.compile(r"PLAN (OK WITH NOTES|OK|CHANGES)\b")
LINE = re.compile(rf"[\s>#*_`-]*(?:(?:the )?verdict[\s*_`:]*)?{VERDICT.pattern}[\s*_`]*(?:$|[.:;(–—-].*)", re.I)  # a line that is one
AT = re.compile(r" at=(\S+)$")
ROUNDS = 2  # a third look mostly finds what the second one could have; then the architect decides, or somebody says why one more
BY_ARCHITECT = " architect, "


def folder():
    return common.work() / "plan"


def file(name):
    if not re.fullmatch(r"\w[\w.-]{0,79}", name):
        common.refuse(f"{name!r} cannot name a pass", "letters, digits, . _ -", 2)
    return folder() / name / "pass.md"


def _marked(text, mark):
    return [x.strip() for x in text.splitlines() if x.strip().startswith(f"**{mark}:**")]


def _ids(lines):
    """The names in backticks, each once, in order."""
    return list(dict.fromkeys(x for line in lines for x in re.findall(r"`([^`\n]+)`", line)))


def _by_name(name):
    """Each run of digits as a number: `-10` stands after `-9`."""
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", name) if x]


def _stand(text):
    """{row: (when it came into this pass or 0, does it wait for a review)}. A row that came in again after a yes waits again."""
    planned, out = set(_ids(_marked(text, "PLANNED"))), {}
    for line in map(str.strip, text.splitlines()):
        if line.startswith("**ROWS:**"):
            try:
                at = datetime.datetime.fromisoformat(AT.search(line)[1]).timestamp()
            except (TypeError, ValueError):
                at = 0  # by the older kit, which gave no time
            out.update({x: (at, bool(at) or x not in planned) for x in _ids([line])})
        elif line.startswith("**PLANNED:**"):
            out.update({x: (out.get(x, (0,))[0], False) for x in _ids([line])})
    return out


def _waiting():
    """{row: the pass that holds it}: the one it came into last, by the time; by the name of the pass only where none has a time."""
    best = {}
    for path in folder().glob("*/pass.md"):
        name = path.parent.name
        for row, (at, waits) in _stand(common.read(path) or "").items():
            best[row] = max(best.get(row, ((-1, []), "", False)), ((at, _by_name(name)), name, waits))
    return {row: name for row, (_, name, waits) in best.items() if waits}


def held():
    """{name of a row: why it may not start}"""
    return {row: f"the plan {name} is not checked yet" for row, name in _waiting().items()}


def rounds(name):
    """How many reviews this pass has had, whatever they said. What the architect decided after them is none. No such pass: 0."""
    return sum(BY_ARCHITECT not in x for x in _marked(common.read(file(name)) or "", "CHECKED"))


def most(name):
    """How many it may have: each line why there is one more adds one."""
    return ROUNDS + len(_marked(common.read(file(name)) or "", "MORE"))


def full(name):
    return rounds(name) >= most(name)


def ways(name):
    return f'the architect decides: kit plan checked {name} --verdict <file> --architect. Or one more review: kit plan pass {name} --more "<why>"'


def more(name, why):
    """One more review of this pass than it may have, with the reason in it."""
    why = " ".join(why.split())
    if not why.strip("<>.- ") or why == "<why>":
        common.refuse("it does not say why", f'kit plan pass {name} --more "<what the next review can find that the last one could not>"', 2)
    with common.lock("plan", 60):
        if not full(name):
            common.refuse(f"{name} had {rounds(name)} of {most(name)} reviews: there is one left", "start it; no --more")
        path = file(name)
        common.write(path, common.read(path).rstrip("\n") + f"\n\n**MORE:** {time.strftime('%Y-%m-%d %H:%M')} {why}\n")


def room(name, rows):
    """Refuses rows that this pass cannot take: nobody would check them, or they had their reviews elsewhere."""
    if full(name):
        common.refuse(f"the plan {name} had its {most(name)} reviews, so nobody would check a new row in it",
                      f'put it into a pass of another name, or give this one a review more: kit plan pass {name} --more "<why>"')
    there = _waiting()
    if stuck := [x for x in rows if there.get(x, name) != name and full(there[x])]:
        common.refuse(f"`{stuck[0]}` had its {most(there[stuck[0]])} reviews in the plan {there[stuck[0]]}, and another name is no reason for one more", ways(there[stuck[0]]))


def join(name, rows):
    """Puts rows, [(number, name)], into the pass, which is made when it is not there. Those that wait in it already stay as they are."""
    path, there = file(name), _waiting()
    room(name, [x for _, x in rows])
    if new := [f"{n if n is not None else ''} `{x}`".strip() for n, x in rows if there.get(x) != name]:
        text = common.read(path)
        at = datetime.datetime.now().astimezone().isoformat(timespec="microseconds")
        common.write(path, (f"# Plan {name}\n" if text is None else text).rstrip("\n") + f"\n\n**ROWS:** {', '.join(new)} at={at}\n")


def verdict(path):
    """What the review says: a line that begins with it, or with "Verdict:". `Not PLAN OK` in the middle of a line is none."""
    text = common.read(path)
    if text is None:
        common.refuse(f"no file {path}", "write the review first, then name it with --verdict")
    lines = [x for x in text.splitlines() if LINE.fullmatch(x)]
    said = {x for line in ([x for x in lines if "verdict" in x.lower()] or lines) for x in VERDICT.findall(line)}
    if len(said) != 1:
        common.refuse(f"{path} has " + ("no line that is a verdict" if not said else "more than one verdict"),
                      "one line: **Verdict:** `PLAN OK`, `PLAN OK WITH NOTES` or `PLAN CHANGES`")
    return f"PLAN {said.pop()}", hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()[:8]


def check(name, review, architect=False):
    """Takes the verdict of a review. (what it says, the rows of the pass that were held, the round)"""
    with common.lock("plan", 60):
        return _check(name, review, architect)


def _check(name, review, architect):
    path = file(name)
    text = common.read(path)
    if text is None or not _marked(text, "ROWS"):
        have = ", ".join(sorted((p.parent.name for p in folder().glob("*/pass.md")), key=_by_name, reverse=True)[:5])
        common.refuse(f"no pass {name} with rows", f"open ones: {have}" if have else "kit plan add <id> \"<title>\" --pass <pass>")
    says, mark = verdict(review)
    had = rounds(name)
    if any(x.endswith(f" {mark}") for x in _marked(text, "CHECKED")):
        common.refuse("this very review was counted already", "a new review of the plan as it is now, in a file of its own")
    if architect and had < ROUNDS:
        common.refuse(f"{name} had {had} of {ROUNDS} reviews: the architect decides only after them", "leave --architect out", 2)
    if not architect and full(name):
        common.refuse(f"{name} had its {had} reviews", ways(name))
    waits = {x for x, (_, still) in _stand(text).items() if still}
    rows = {x: n for line in _marked(text, "ROWS") for n, x in re.findall(r"(\d*) ?`([^`\n]+)`", line) if x in waits}
    who = BY_ARCHITECT if architect else f" round {had + 1}, "
    text = text.rstrip("\n") + f"\n\n**CHECKED:** {time.strftime('%Y-%m-%d %H:%M')}{who}{says}, {Path(review).name}, {mark}\n"
    if rows and says != "PLAN CHANGES":
        text += f"\n**PLANNED:** {', '.join(f'{n} `{x}`'.strip() for x, n in rows.items())} review={says}\n"
    common.write(path, text)
    return says, list(rows), had + (not architect)
