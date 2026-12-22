"""The review pack's "Test-diff highlight" (`tools/work/review-pack.py`, near its top): where a branch's test diff may
have made a test weaker, so the reviewer reads those lines before the code. Per test file, from its `-U0` diff: the
tests it removes (a name gone, not renamed), the skips and focuses it adds (`@unittest.skip`, `it.skip`, `.only(`),
fewer assertions than it had, and the hunks that both drop and add an assertion (an expected value edited to fit the
code). A sign, not a verdict: a refactor removes tests too; the merge's own TEST GONE check stays the hard one
(`integrate.py`). Above it, untruncated: each existing test and gate file the branch edits, whole
(`existing_part`). Pure: diff text in, lines out."""
from __future__ import annotations

import re

from kept_tests import SKIP as HARD_SKIP  # tools/work/kept_tests.py: the skips a merge refuses on an existing file

ASSERT = re.compile(r"\bassert\w*|\bexpect\s*\(|\.to(?:Be|Equal|Throw|Match|Contain|Have|Strict)\w*\(|"
                    r"\bpytest\.raises\b|\bself\.fail\(|\bt\.(?:Error|Fatal)f?\(")
SKIP = re.compile(HARD_SKIP.pattern + r"|\.only\(")  # and any `.only(`: a sign here, never a refusal
TEST = re.compile(r"^\s*(?:async\s+)?def\s+(test\w*)|^\s*(?:it|test)\s*\(\s*([\"'`])(.+?)\2|^\s*func\s+(Test\w+)")
HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
TITLE = ("## Test-diff highlight (`tools/work/weak_tests.py`: where a test may have got weaker; read each line it "
         "names before the code)")
EXISTING = ("## Existing tests & gates modified (each whole, never cut: check each against the spec, then write "
            "`Existing tests check: OK` or `BLOCK` in the review)")
SHOWN = 3  # lines quoted per sign and file
FILES = 12  # files named with their signs; the rest counted
QUOTE = 160  # characters of a quoted line


def hunks(diff: str) -> list[tuple[list[tuple[int, str]], list[tuple[int, str]]]]:
    """Each hunk's ([(base line, removed text)], [(head line, added text)])."""
    out = []
    for line in diff.splitlines():
        if m := HUNK.match(line):
            out.append(([], []))
            old, new = int(m.group(1)), int(m.group(2))
        elif out and line.startswith("-") and not line.startswith("---"):
            out[-1][0].append((old, line[1:]))
            old += 1
        elif out and line.startswith("+") and not line.startswith("+++"):
            out[-1][1].append((new, line[1:]))
            new += 1
    return out


def names(lines: list[tuple[int, str]]) -> list[str]:
    return [next(g for g in (m.group(1), m.group(3), m.group(4)) if g) for _, t in lines if (m := TEST.match(t))]


def signs(path: str, diff: str) -> tuple[list[str], int, int]:
    """(the file's sign lines, assertions removed, added)."""
    parts = hunks(diff)
    minus = [x for gone, _ in parts for x in gone]
    plus = [x for _, came in parts for x in came]
    cut = lambda t: t.strip()[:QUOTE]
    removed, added = [x for x in minus if ASSERT.search(x[1])], [x for x in plus if ASSERT.search(x[1])]
    out = []
    if gone := [n for n in names(minus) if n not in set(names(plus))]:
        out.append(f"  - tests gone: {', '.join(f'`{n}`' for n in gone[:FILES])}{' ...' if len(gone) > FILES else ''}")
    skips = [x for x in plus if SKIP.search(x[1])]
    if len(skips) > sum(1 for x in minus if SKIP.search(x[1])):
        out += [f"  - skip or focus added: `{path}:{n}` `{cut(t)}`" for n, t in skips[:SHOWN]]
    if len(removed) > len(added):
        out += [f"  - assertion dropped ({len(removed)} out, {len(added)} in): base line {n} `{cut(t)}`"
                for n, t in removed[:SHOWN]]
    edited = [(g, c) for out_, in_ in parts if (g := [x for x in out_ if ASSERT.search(x[1])])
              and (c := [x for x in in_ if ASSERT.search(x[1])])]
    for g, c in edited[:SHOWN]:
        out.append(f"  - assertion edited: base line {g[0][0]} `{cut(g[0][1])}` -> `{path}:{c[0][0]}` `{cut(c[0][1])}`")
    return out, len(removed), len(added)


def section(diffs: dict[str, str], is_test) -> list[str]:
    """The pack's lines: each test file with a sign, then a count of the quiet ones. `diffs`: path -> its `-U0`
    diff (git's header lines may stay); `is_test(path)`: a test file."""
    tests = [p for p in diffs if is_test(p)]
    if not tests:
        return [TITLE, "(no test file changed)"]
    out, quiet, more, shown = [TITLE], [], [], 0
    for p in tests:
        lines, r, a = signs(p, diffs[p])
        if not lines:
            quiet.append((r, a))
        elif shown >= FILES:
            more.append(p)
        else:
            shown += 1
            gone = " (file deleted)" if "\n+++ /dev/null" in f"\n{diffs[p]}" else ""
            out += [f"- `{p}`{gone}: {r} assertion line(s) out, {a} in", *lines]
    if more:
        out.append(f"- with a sign too: {', '.join(f'`{p}`' for p in more)}")
    if quiet:
        out.append(f"- no sign in {len(quiet)} {'other ' if len(out) > 1 else ''}test file(s) "
                   f"({sum(a for _, a in quiet)} assertion line(s) in, {sum(r for r, _ in quiet)} out)")
    return out


def existing_part(paths: list[str], diff_of) -> list[tuple[str, list[str]]]:
    """(a head line with the assertion lines out and in, the `-U3` diff body lines `diff_of(path)` gives) of each
    existing test or gate file the branch edits (`kept_tests.existing`)."""
    out = []
    for p in paths:
        lines = diff_of(p).splitlines()
        gone, came = (sum(1 for line in lines if line.startswith(s) and ASSERT.search(line)) for s in "-+")
        out.append((f"### {p}: {gone} assertion line(s) out, {came} in", lines))
    return out
