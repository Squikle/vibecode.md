"""What the output of a pytest or a unittest run says: its counts, and why its reds are red. Pure: lines in, rows out.

**Only the words of a good end are known as good** (`FINE`). Any other word in a summary makes the run red and is shown, so
a word that a runner brings new is never taken for a pass.

Each red is one row, `<kind> <id> - <reason>`: the id whole, the reason cut. With `why` the first red comes with its error
and `file:line` lines, then `+<n> more reds`."""
import re
from typing import NamedTuple

from lookup.texts import ERROR_CHARS, clip

IDS_SHOWN = 15  # reds shown without --all
WHY_LINES = 30  # lines of the first red that --why shows

FINE = {"passed", "skipped", "deselected", "xfailed", "xpassed", "rerun", "warning", "warnings",  # pytest's
        "expected failures"}  # unittest's, beside `skipped`
BAD = {"failed", "error", "errors", "failures", "unexpected successes",  # known: the summary itself says enough
       "fail", "cancelled"}  # node's
RAN_WORDS = {"passed", "failed", "error", "errors", "xfailed", "xpassed"}  # not skipped, deselected or a warning
TALLY = r"\d+ [^\s,][^,]*"  # `4 passed`; pytest 9's `3 subtests passed`
SUMMARY = re.compile(rf"^(=*)\s*({TALLY}(?:, {TALLY})*|no tests ran) in \d[\d.]*s(?: \([^)]*\))?\s*=*$")  # pytest's last line
RED = re.compile(r"^(FAILED|ERROR|SUBFAILED(?:\[.*?\])?(?: ?\(.*?\))?) ([^\s(].*?)(?: - (.*))?$")  # split at the first
# ` - `; `ERROR    <logger>` is a log line; a failed subtest is only `SUBFAILED[<msg>] (<k=v>) <id>`, kind and label
# kept, lazy: a label may hold `]` or `)`
SECTION = re.compile(r"^=+ (FAILURES|ERRORS) =+$")
HEAD = re.compile(r"^_{3,} .+ _{3,}$")
WHERE = re.compile(r"^[^\s>].*:\d+: \S")  # `<file>:<line>: <error>`, or `: in <function>` of a frame above it
KIND = {"FAILURES": "FAILED", "ERRORS": "ERROR"}

RAN = re.compile(r"^Ran (\d+) tests? in ")  # unittest's
VERDICT = re.compile(r"^(OK|FAILED|NO TESTS RAN)(?: \((.*)\))?$")
UNIT_RED = re.compile(r"^(FAIL|ERROR|UNEXPECTED SUCCESS): (\S+) \(([^)]*)\)")
UNEXPECTED = "it passed, but it is marked as an expected failure"
FRAME = re.compile(r'^\s+(?:\| +)?File ".*", line \d+')  # Python draws the frames of an exception group behind a `|`
GROUP = re.compile(r"^  \| (?!Traceback)(\S.*)$")  # the error line of such a group
RULE = re.compile(r"^[=-]{20,}$")
TRACE = "Traceback (most recent call last)"
CHAIN = re.compile(r"^(?:During handling of the above exception, another|The above exception was the direct cause)")

BANG = re.compile(r"^!{3,} (.+?) !{3,}$")  # pytest stopped: `!!! KeyboardInterrupt !!!`
PROGRESS = re.compile(r"^(?=.*[.FEsxXR])[.FEsxXRu,-]+(?:\s+\[\s*\d+%\])?$")


class Run(NamedTuple):
    """One summary, at line `at`, over `total` tests. `kind`: pytest, short (its `-q`), unittest, vitest or node. `red`: it
    holds a word that is not known as good; `odd`: what of it has to be explained."""
    kind: str
    at: int
    total: int
    said: str
    ran: int
    skipped: int
    red: bool
    odd: list


def reds(lines):
    """Each red of a pytest summary: its kind, its id, its reason ("" when pytest gave none)."""
    return [(m[1], m[2], m[3] or "") for line in lines if (m := RED.match(line))]


def block(lines):
    """The first red's kind and its `E` and `file:line` lines; ("", []) with no section. It is the first head after
    whichever of `= FAILURES =` or `= ERRORS =` stands first."""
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


def rows_of(found, first, shown, every, why):
    """A row for each of `found`, (kind, id, reason); with `why` the one at `first` leads, with its lines `shown`."""
    rows = [f"  {kind} {name}" + (f" - {clip(reason, ERROR_CHARS)}" if reason else "") for kind, name, reason in found]
    if why and rows:
        rest = rows[:first] + rows[first + 1:]
        more = rest if every or not rest else [f"  +{len(rest)} more reds"]
        return [rows[first]] + [f"    {clip(line)}" for line in shown] + more
    if not every and len(rows) > IDS_SHOWN:
        return rows[:IDS_SHOWN] + [f"  +{len(rows) - IDS_SHOWN} more (--all)"]
    return rows


def pytest_rows(lines, every, why):
    found, (kind, shown) = reds(lines), block(lines) if why else ("", [])
    first = next((n for n, red in enumerate(found) if re.sub(r"^SUB|[\[ (].*", "", red[0]) == kind), 0)
    return rows_of(found, first, shown, every, why)


def error_line(part):
    """The error that ends the last traceback of a red's chain. A traceback which its message quotes is no part of it."""
    at, said = next((n for n, line in enumerate(part) if line.startswith(TRACE)), -1), ""
    while at is not None:
        end = next((n for n in range(at + 1, len(part)) if not part[n][0].isspace() and not RULE.match(part[n])), None)
        if end is None:
            break
        said = part[end]
        at = next((n + 1 for n in range(end + 1, len(part) - 1)
                   if CHAIN.match(part[n]) and part[n + 1].startswith(TRACE)), None)
    return said or next((m[1] for line in part if (m := GROUP.match(line))), "")


def unit_reds(lines):
    """Each red of a unittest report: its kind, its id, its reason and its `File ... line` and error lines."""
    out, k = [], 0
    while k < len(lines):
        found = UNIT_RED.match(lines[k])
        k += 1
        if not found:
            continue
        name, where, part = found[2], found[3], []
        while k < len(lines) and not UNIT_RED.match(lines[k]) and not RAN.match(lines[k]):
            part.append(lines[k])
            k += 1
        said = UNEXPECTED if found[1].startswith("U") else error_line(part)
        shown = [line.strip(" |") for line in part if FRAME.match(line)] + [said] * bool(said)
        full = where if where.endswith("." + name) else f"{where}.{name}"
        out.append((found[1], full, said, shown[-WHY_LINES:]))
    return out


def unit_rows(lines, every, why):
    found = unit_reds(lines)
    return rows_of([red[:3] for red in found], 0, found[0][3] if found else [], every, why)


def judged(kind, at, said, words, ran, skipped, fine=FINE):
    """`words`: how many of what, in one summary."""
    odd = [f"{n} {word}".strip() for n, word in words if word not in fine | BAD]
    return Run(kind, at, ran + skipped, said, ran, skipped, bool(odd) or any(word in BAD for _, word in words), odd)


def pytest_runs(lines):
    """Each pytest summary, without its time."""
    out = []
    for at, found in ((n, m) for n, line in enumerate(lines) if (m := SUMMARY.match(line))):
        parts = [] if found[2] == "no tests ran" else [part.split(" ", 1) for part in found[2].split(", ")]
        words = [(int(n), word.removeprefix("subtests ")) for n, word in parts]
        if words and not found[1] and not any(word in FINE | BAD for _, word in words):
            continue  # `12 files copied in 0.3s`
        out.append(judged("pytest" if found[1] else "short", at, found[2], words,
                          sum(int(n) for n, word in parts if word in RAN_WORDS),
                          sum(int(n) for n, word in parts if word == "skipped")))
    return out


def unit_runs(lines, whole=None):
    """Each `Ran <n> tests` with its verdict. `whole`: the tests skipped whole, where `start.py` counted them; without it
    a test ran only where the numbers or a dot say so. Python 3.10 says `OK` to no test at all."""
    out, starts = [], [n for n, line in enumerate(lines) if RAN.match(line)]
    for k, at in enumerate(starts):
        count = int(RAN.match(lines[at])[1])
        verdict = next((m for line in lines[at + 1:(starts + [len(lines)])[k + 1]] if (m := VERDICT.match(line))), None)
        if verdict is None:
            out.append(Run("unittest", at, count, f"{count} tests: no verdict", 0, 0, True,
                           ["no verdict after `Ran`, so it may have broken off"]))
            continue
        words = [(n, word) for word, _, n in (part.partition("=") for part in (verdict[2] or "").split(", ") if part)]
        skipped = sum(int(n) for n, word in words if word == "skipped" and n.isdigit())
        if whole is None:
            before = lines[starts[k - 1] + 1 if k else 0:at]
            passed = sum(line.split()[0].count(".") if PROGRESS.match(line) else line.endswith(" ... ok") for line in before)
            ran = max(count - skipped, min(count, passed), 0)
        else:
            ran = count - min(whole, skipped, count)
        said = "NO TESTS RAN" if verdict[0] == "OK" and not count else verdict[0]
        words += [(1, "failed")] * (verdict[1] == "FAILED")
        out.append(judged("unittest", at, f"{count} tests: {said}", words, ran, skipped)._replace(total=count))
    return out
