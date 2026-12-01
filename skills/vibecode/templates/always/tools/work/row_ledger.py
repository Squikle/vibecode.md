"""The row ledger: one untracked file in the main tree records each new BACKLOG row's name once, for every worktree,
so two sessions never add the same row. `order.py reserve` and `order.py check` call it.

The `#` column of docs/BACKLOG.md is the build position (`order.py word` renumbers it), so the ledger's number is the
row's id across worktrees, never its `#`. The file, for a person and the tool: a head line `First number: <n>`, then
`| # | Name | By | When | Note |`, one line a name, appended and never rewritten by the tool. A line that starts
`| <digits> |` is taken, whatever follows. `start` records every name already in the table, so from then on a table
row with no line here was added without `reserve`. The lock is the system's, on `<ledger>.lock` (never the ledger
itself: a byte lock would stop a reader); the system frees it when its holder dies.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import contextlib
import os
import re
import time
from pathlib import Path

HOME = Path("watch/row-numbers.md")  # under the main tree's .work
FIRST = re.compile(r"^First number: (\d+)\s*$")
TAKEN = re.compile(r"^\|\s*(\d+)\s*\|")
NAMES = re.compile(r"`([^`\n]+)`")
KNOWN = re.compile(r"^(\s*|\|\s*#\s*\|.*|\|[-|: ]+)$")  # a blank line, the table's head, its rule
TABLE_HEAD = "| # | Name | By | When | Note |\n|---|---|---|---|---|\n"
TRY_S, WAIT_S = 0.05, 10
START = "python3 -I -X utf8 tools/work/order.py reserve --start <n>"


class LedgerError(Exception):
    """What the caller prints; nothing was handed out."""


def default_path(root):
    """`<main tree>/.work/watch/row-numbers.md`: the main tree holds the git directory every worktree shares."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves it off
    import role_data
    return role_data.main_work(root) / HOME


def line(n, name, by, note=""):
    return f"| {n} | `{name}` | {by} | {time.strftime('%Y-%m-%d %H:%M')} | {note} |\n"


def start(path, first, names=()):
    """Create the ledger with a line for each name in the table now; `open(.., "x")` refuses a second start."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8", newline="\n") as f:
            f.write(f"First number: {first}\n\n{TABLE_HEAD}")
            f.writelines(line(first + i, n, "start", "in the table at the start") for i, n in enumerate(names))
    except FileExistsError:
        raise LedgerError(f"the ledger exists, not started again: {path}") from None


def need(path):
    if not path.is_file():
        raise LedgerError(f"no row ledger at {path}; start it once: {START}")


def read(path):
    """(first number, {number: [names]}, {name: (by, when)}, [(line number, text)] of lines not understood)."""
    need(path)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as e:
        raise LedgerError(f"cannot read {path} ({e})") from None
    first, taken, who, odd = None, {}, {}, []
    for i, row in enumerate(text.splitlines(), 1):
        if m := TAKEN.match(row):
            cells = [c.strip() for c in row.split("|")]
            names = NAMES.findall(cells[2]) if len(cells) > 2 else []
            taken.setdefault(int(m.group(1)), []).extend(names)
            for n in names:
                who.setdefault(n, (cells[3] if len(cells) > 3 else "?", cells[4] if len(cells) > 4 else "?"))
        elif m := FIRST.match(row):
            first = int(m.group(1))
        elif not KNOWN.match(row):
            odd.append((i, row))
    if first is None:
        raise LedgerError(f"no `First number: <n>` line in {path}")
    return first, taken, who, odd


@contextlib.contextmanager
def lock(path):
    """The system's lock on `<ledger>.lock`, tried every 50 ms for at most 10 s."""
    fd = os.open(str(path) + ".lock", os.O_RDWR | os.O_CREAT, 0o644)
    try:
        if os.name == "nt":
            import msvcrt
            take = lambda: msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)  # noqa: E731
            free = lambda: (os.lseek(fd, 0, os.SEEK_SET), msvcrt.locking(fd, msvcrt.LK_UNLCK, 1))  # noqa: E731
        else:
            import fcntl
            take = lambda: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # noqa: E731
            free = lambda: fcntl.flock(fd, fcntl.LOCK_UN)  # noqa: E731
        end = time.monotonic() + WAIT_S
        while True:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                take()
                break
            except OSError:
                if time.monotonic() > end:
                    raise LedgerError(f"busy: {path}.lock held for {WAIT_S} s") from None
                time.sleep(TRY_S)
        try:
            yield
        finally:
            free()
    finally:
        os.close(fd)


def reserve(path, name, by, note=""):
    """The number of `name`: its own when the ledger holds it under the same `by` (nothing written), refused under
    another `by` (two sessions chose one name), else the next, recorded first."""
    if not name.strip() or any(c in s for s in (name, by, note) for c in "|`\r\n"):
        raise LedgerError("refused: a name, a --by or a --note is empty or holds a |, a ` or a line break")
    need(path)  # before the lock: no ledger, no file made
    with lock(path):
        first, taken, who, _ = read(path)
        if name in who:
            if who[name][0] != by:
                raise LedgerError(f"`{name}` is taken by {who[name][0]} ({who[name][1]}): pick another name")
            return next(n for n, names in taken.items() if name in names)
        n = max(first, max(taken, default=first - 1) + 1)
        raw = path.read_bytes()
        with open(path, "ab") as f:
            f.write((b"" if raw.endswith(b"\n") else b"\n") + line(n, name, by, note).encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
    return n


def reds(path, ids):
    """`check`'s part: (red lines, warn lines, first number) for the table's row names."""
    first, taken, who, odd = read(path)
    out = [f"`{r}`: no line in the ledger (added without `order.py reserve`)" for r in ids if r and r not in who]
    numbers = {}
    for n, names in taken.items():
        for x in names:
            numbers.setdefault(x, []).append(n)
    out += [f"`{x}`: the ledger gives it {len(ns)} numbers ({', '.join(map(str, sorted(ns)))})"
            for x, ns in sorted(numbers.items()) if len(ns) > 1]
    return out, [f"ledger line {i} not read: {text}" for i, text in odd], first
