"""Each row's name and number, given once for all lanes: two sessions never add the same row, and a number that was used never
comes back. One file under `.work/`, in the form of the older kit; a project that has one from there goes on with it.

`| # | Name | By | When | Note |`, one line for each name, only ever added to. A merge
gives numbers too, and holds no lock of the plan: `take` has one of its own."""
import re
import time

import common

OLDER, OWN = "watch/row-numbers.md", "kit/row-numbers.md"
FIRST = re.compile(r"^First number: (\d+)\s*$", re.M)
TAKEN = re.compile(r"^\|\s*(\d+)\s*\|([^|\n]*)\|([^|\n]*)\|([^|\n]*)\|", re.M)
AT_START = "start"  # who a name is by, when its row was there before this file


def path():
    older = common.work() / OLDER
    return older if older.is_file() else common.work() / OWN


def read():
    """(first number, [(number, name, by, when)]), or None when there is no such file yet."""
    text = common.read(path())
    if text is None:
        return None
    if not (first := FIRST.search(text)):
        common.refuse(f"no line `First number: <n>` in {path()}", "put it back as its first line")
    return int(first[1]), [(int(number), name, by.strip(), when.strip()) for number, names, by, when in TAKEN.findall(text)
                           for name in re.findall(r"`([^`\n]+)`", names) or [""]]


def _line(number, name, by, note):
    return f"| {number} | `{name}` | {by} | {time.strftime('%Y-%m-%d %H:%M')} | {' '.join(note.replace('|', '/').split())} |\n"


def take(name, by, note, rows, again=False):
    """The number for a new row. `rows`: [(number or None, name)] of the table as it stands. The same name again by the same
    one gives the number it has: a command that was cut off can run again. `again`: also when it was somebody else's."""
    with common.lock("row-numbers"):
        return _take(name, by, note, rows, again)


def _take(name, by, note, rows, again):
    have = read()
    used = [n for n, _ in rows if n is not None]
    if have is None:
        have = (max(used, default=0) + 1, [])
        text = f"First number: {have[0]}\n\n| # | Name | By | When | Note |\n|---|---|---|---|---|\n"
        text += "".join(_line(n or 0, x, AT_START, "in the table at the start") for n, x in rows if x)
    else:
        text = common.read(path())
    if there := next((x for x in have[1] if x[1] == name), None):
        if there[2] != by and not again:
            common.refuse(f"`{name}` is taken since {there[3]} by {there[2]}", f'another name; or, when it is that very row, add --by "{there[2]}"')
        return there[0]
    number = max([have[0] - 1, *(x[0] for x in have[1]), *used]) + 1
    common.write(path(), text + "\n" * (not text.endswith("\n")) + _line(number, name, by, note))
    return number


def faults(rows):
    """What `kit plan check` says: a row that nobody announced, a name with two numbers. Without the file: nothing."""
    have = read()
    if have is None:
        return []
    first, taken = have
    whole = any(by == AT_START for _, _, by, _ in taken)  # else rows older than the file have no line in it
    known = {name for _, name, _, _ in taken}
    out = [f"`{name}` was added by hand: {path().name} does not know it, so another lane may take the same name"
           for number, name in rows if name and name not in known and (whole or number is not None and number >= first)]
    for name in sorted(known - {""}):
        if len(numbers := sorted({n for n, x, _, _ in taken if x == name})) > 1:
            out.append(f"`{name}` has {len(numbers)} numbers in {path().name}: {', '.join(map(str, numbers))}")
    return out
