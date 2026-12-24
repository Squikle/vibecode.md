"""Where a change may have made a test weaker, so that the reviewer reads those lines before the code: a test gone from a file, a
skip or a focus put in, fewer asserts than before, an assert that now expects something else. Signs, no verdicts. Hunks in
(`change.hunks`), lines out."""
import re

from pack import reading

ASSERT = re.compile(reading.ASSERT.pattern + r"|\bassert\w*|\.to(?:Be|Equal|Throw|Match|Contain|Have|Strict)\w*\(|\bpytest\.raises\b|\bself\.fail\(")
SKIP = re.compile(reading.SKIP.pattern + r"|\.only\(")
TEST = re.compile(r"^\s*(?:async\s+)?def\s+(test\w*)|^\s*(?:it|test)(?:\.\w+(?:\([^)]*\))?)*\s*\(\s*([\"'`])(.+?)\2|^\s*func\s+(Test\w+)")
SHOWN = 3  # lines quoted for each sign of a file
FILES = 12  # files named with their signs; the others by name
QUOTE = 160


def names(lines):
    return [m[1] or m[3] or m[4] for _, text in lines if (m := TEST.match(text))]


def cut(text):
    text = text.strip()
    return text if len(text) <= QUOTE else text[:QUOTE - 4] + " ..."


def signs(path, hunks):
    """(the file's signs, lines with an assert that went out, that came in)."""
    minus, plus = [x for gone, _ in hunks for x in gone], [x for _, came in hunks for x in came]
    removed, added = ([x for x in some if ASSERT.search(x[1])] for some in (minus, plus))
    out = []
    if gone := [n for n in names(minus) if n not in set(names(plus))]:
        out.append(f"  - tests gone: {', '.join(f'`{n}`' for n in gone[:FILES])}{f' and {len(gone) - FILES} more' if len(gone) > FILES else ''}")
    skips = [x for x in plus if SKIP.search(x[1])]
    if len(skips) > sum(1 for x in minus if SKIP.search(x[1])):
        out += [f"  - skip or focus put in: `{path}:{n}` `{cut(t)}`" for n, t in skips[:SHOWN]] + _more(skips)
    if len(removed) > len(added):
        out += [f"  - assert taken out ({len(removed)} out, {len(added)} in): line {n} before `{cut(t)}`" for n, t in removed[:SHOWN]] + _more(removed)
    edited = [(g, c) for some, new in hunks if (g := [x for x in some if ASSERT.search(x[1])]) and (c := [x for x in new if ASSERT.search(x[1])])]
    out += [f"  - assert edited: line {g[0][0]} before `{cut(g[0][1])}` -> `{path}:{c[0][0]}` `{cut(c[0][1])}`" for g, c in edited[:SHOWN]] + _more(edited)
    return out, len(removed), len(added)


def _more(rows):
    return [f"    and {len(rows) - SHOWN} more"] if len(rows) > SHOWN else []


def _names(paths):
    return ", ".join(f"`{p}`" for p in paths[:FILES * 3]) + (f" and {len(paths) - FILES * 3} more" if len(paths) > FILES * 3 else "")


def section(tests, less, rows=None, olds=()):
    """`tests`: {test file: its hunks}; `less`: `reading.weakened`'s names; `rows`: {test file: rows of its tables before and now};
    `olds`: the files that were there before and are changed. Each of those has its name here, with a sign or without."""
    if not tests:
        return ["(no test file changed)"]
    out, quiet, more = [f"- checks less than before: `{name}`" for name in less[:FILES]], [], []
    if len(less) > FILES:
        out.append(f"- and {len(less) - FILES} more that check less")
    shown, named = 0, {name.split("::")[0] for name in less[:FILES]}
    for path, hunks in tests.items():
        lines, gone, came = signs(path, hunks)
        before, now = (rows or {}).get(path, (0, 0))
        if now < before:
            lines.append(f"  - table rows: {before} before, {now} now")
        if not lines:
            quiet += [(path, gone, came)] * (path not in named)
        elif shown >= FILES:
            more.append(path)
        else:
            shown += 1
            out += [f"- `{path}`: {gone} lines with an assert out, {came} in", *lines]
    if more:
        out.append(f"- with a sign too: {_names(more)}")
    for says, some in (("changed, no sign, so read its diff below", [p for p, _, _ in quiet if p in olds and reading.CODE.search(p)]),
                       ("a fixture, a snapshot or a setting that tests go by is changed, and with it maybe what they expect", [p for p, _, _ in quiet if p in olds and not reading.CODE.search(p)])):
        if some:
            out.append(f"- {says}: {_names(some)}")
    if quiet := [x for x in quiet if x[0] not in olds]:
        out.append(f"- no sign in {len(quiet)} {'other ' if out else ''}test files ({sum(r for _, r, _ in quiet)} lines with an assert out, {sum(a for _, _, a in quiet)} in)")
    return out
