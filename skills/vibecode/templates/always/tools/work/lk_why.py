"""Why a pytest run's reds are red (`lk why <saved output>`): pytest's output, its lines already stripped of colour,
read into rows. Pure: text in, lines out.

Each red's row is its summary line, `FAILED|ERROR|SUBFAILED<label> <id> - <reason>`: the id whole (a space in its brackets too), the
reason cut. `--why` gives the first red's block instead: its `E` lines and the `file:line` lines under them, from the
first head after whichever of `= FAILURES =` or `= ERRORS =` stands first, then `+<n> more reds`.
"""
import re

IDS_SHOWN = 15  # failing test ids shown without --all
WHY_LINES = 30  # lines of the first red's block that `--why` shows

RED = re.compile(r"^(FAILED|ERROR|SUBFAILED(?:\[.*?\])?(?: ?\(.*?\))?) (\S.*?)(?: - (.*))?$")  # split at the first
# ` - `; `ERROR    <logger>` is a log line; a failed subtest is only `SUBFAILED[<msg>] (<k=v>) <id>`, kind and label
# kept, lazy: a label may hold `]` or `)`
SECTION = re.compile(r"^=+ (FAILURES|ERRORS) =+$")
HEAD = re.compile(r"^_{3,} .+ _{3,}$")
WHERE = re.compile(r"^[^\s>].*:\d+: \S")  # `<file>:<line>: <error>`, or `: in <function>` of a frame above it
KIND = {"FAILURES": "FAILED", "ERRORS": "ERROR"}


def reds(lines: list[str]) -> list[tuple[str, str, str]]:
    """Each red of the summary: its kind, its id, its reason ("" when pytest gave none)."""
    return [(found[1], found[2], found[3] or "") for line in lines if (found := RED.match(line))]


def block(lines: list[str]) -> tuple[str, list[str]]:
    """The first red's kind and its `E` and `file:line` lines, at most WHY_LINES; ("", []) with no section."""
    start = next((n for n, line in enumerate(lines) if SECTION.match(line)), None)
    if start is None:
        return "", []
    kept, heads = [], 0
    for line in lines[start + 1:]:
        if HEAD.match(line):
            heads += 1
            if heads > 1:
                break
        elif line.startswith("="):
            break
        elif heads and (line == "E" or line.startswith("E ") or WHERE.match(line)):
            kept.append(line)
    return KIND[SECTION.match(lines[start])[1]], kept[:WHY_LINES]


def red_rows(lines: list[str], every: bool, why: bool, clip, reason_chars: int) -> list[str]:
    """One row a red, its reason through `clip` at `reason_chars`. With `why`: the row of the red whose block stands
    first, its block's lines through `clip`, then `+<n> more reds` (`every`: their rows)."""
    found = reds(lines)
    rows = [f"  {kind} {name}" + (f" - {clip(reason, reason_chars)}" if reason else "") for kind, name, reason in found]
    if why and rows:
        kind, shown = block(lines)
        first = next((n for n, red in enumerate(found) if re.sub(r"^SUB|[\[ (].*", "", red[0]) == kind), 0)
        rest = rows[:first] + rows[first + 1:]
        more = rest if every or not rest else [f"  +{len(rest)} more reds"]
        return [rows[first]] + [f"    {clip(line)}" for line in shown] + more
    if not every and len(rows) > IDS_SHOWN:
        return rows[:IDS_SHOWN] + [f"  +{len(rows) - IDS_SHOWN} more (--all)"]
    return rows
