"""What stands on top of every order, of a chat that the owner opens, and of what a shortened one is told (both: `view/words.py`): the goal of all the work, then the core
values. The goal is `.work/goal.md`, which the first session writes and the coordinator keeps true; a heading `## Core values` in it
holds the owner's own, which no update of the kit touches. The kit's are `values.md` beside this file, the one copy. Each is read at
that moment. A small reader gets no goal and only some lines of the kit's (`values` in roles.json, `only` here). `kit spawn` and
`kit pulls look` put it there, and for the tool `subagent` the guard does (`guard/starts.mjs`), with what `kit roles start` prints
behind `MARK`."""
import json
import re
import sys
from pathlib import Path

import common

VALUES = Path(__file__).with_name("values.md")
# Under any heading that says so: one that is missed stands in the goal, above the kit's. It ends at the next heading of its level or above.
OWN = re.compile(r"(?ims)^ {0,3}(?P<level>#{1,6})[ \t]+[^\w\n]*(?:our |my |the )?core values[^\w\n]*$(?P<own>.*?)(?=^ {0,3}(?!(?P=level)#)#{1,6}[ \t]|\Z)")
MOST = 4000  # characters, about 1,000 tokens. More of the goal, or of the owner's values, comes whole, with a warning
LINE = 30000  # of 32,767 that Windows gives a command: `kit spawn` sends a message as one argument. Only here is anything cut
MARK = "\n== the goal, for the top of the order ==\n"
RANK = "They add to those above; where they clash, those above hold until they are changed there on the owner's word"  # else a line in goal.md, which roles may write, beats a value
ORDER = "\n---\nYour order:\n\n"  # `view/words.py` finds the order behind it again


def text():
    """The goal without the owner's values, or ""."""
    return OWN.sub("", _file()).strip()


def head(order="", line=False, then=ORDER, only=None):
    """What goes above this order. `line`: the whole is sent as one argument of a command. `then`: what stands under it. `only`: how
    each line of the kit's values begins that this role gets, and then it gets no goal. The goal gives way first. Values of the owner's own
    that no command can carry even without it are named with their file, else no order would go out."""
    file = _file()
    whole, below = "" if only else OWN.sub("", file).strip(), f"{_values(file, only)}\n{then}"
    for what, text in ("the goal", whole), ("your own values", _own(file)):
        if len(text) > MOST:
            print(f"kit: {common.work() / 'goal.md'}: {what}: {len(text)} characters; each chat reads them at its start and after each shortening", file=sys.stderr)
    if line and _own(file) and _size(_above("", whole) + below + order) > LINE:
        below = f"{_values('', only)}\n\n(The owner's own values are too long for this message. Read them first, whole: `## Core values` in {common.work() / 'goal.md'}. {RANK}.)\n{then}"
    goal = "" if whole in order else whole[:LINE]
    while goal and line and _size(_above(goal, whole) + below + order) > LINE:
        goal = goal[:len(goal) * 9 // 10]
    return (_above(goal, whole) if whole not in order else "") + below


def on(order):
    return head(order, line=True) + order


def _file():
    path = common.work() / "goal.md"
    try:
        return common.read(path) or ""
    except (common.Refused, OSError, ValueError) as e:  # no order waits for it
        print(f"kit: {path} cannot be read, so the goal is left out: {e}", file=sys.stderr)
        return ""


def _above(goal, whole):
    cut = "" if goal == whole else f"\n(Cut here. All of it: {common.work() / 'goal.md'})"
    return f"The goal that all work here serves:\n\n{goal}{cut}\n\n"


def _own(file):
    return "\n".join(x["own"].strip("\r\n") for x in OWN.finditer(file)).strip()


def _values(file, only=None):
    try:
        kits = (common.read(VALUES) or "").strip()
    except (common.Refused, OSError, ValueError):
        kits = ""
    kits = kits or f"(The core values that hold for every task cannot be read: {VALUES}. Say so to the owner.)"
    some = [next((x for x in kits.splitlines() if x.startswith(start)), "") for start in only or ()]
    if some and all(some):  # else a text that changed would take a line away in silence
        kits = "\n\n".join(some)
    own = _own(file)
    return kits + (f"\n\nThe owner's own values. {RANK}:\n\n{own}" if own else "")


def _size(text):
    return len(json.dumps(json.dumps(text)))  # as an argument each quotation mark and backslash is written out once more
