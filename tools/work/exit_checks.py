"""A lane's exit checks before READY: deterministic code that names each missing item, so a weak model's report cannot
claim what its head does not hold. `run(git, batch, head, base, tree, main, report)` gives one row per check.

  siblings        each `Sweep: <regex>` line of the brief, grepped at the head (`git grep -P`): the report's
                  `## Siblings` names every hit (its `file:line`, its file or the file's base name) on a line saying
                  `fixed`, or `skipped` and a why
  removed-checks  each `raise`, `except`, `assert`, `check=` or `returncode` line the diff's `.py` files lose (one
                  added back word for word elsewhere is a move): quoted under `## Removed checks` with a why
  tokens          `integrate.py`'s decision-token scan (`merge_text.unrowed`) on the lines the diff adds and the
                  report: each decision token with a row in the head's `docs/DECISIONS.md`, so the merge takes it
  cited           each `file:line` the report cites: the file at the head (a bare name: any tracked file ending in
                  it, or the batch's `.work/<id>/` file) and the line within it
  results         each test summary the report quotes (`3 failed, 57 passed`, `Ran 12 tests`, `12 tests: OK`): within
                  a summary of a run this checker made, of the batch's gate logs or of its `runs.log` (`lk test`'s
                  summaries, `lk_test.logged`)
  red-green       the Python tests the diff adds or changes in a scope of the head's `ready_tests`: red on the base,
                  green on the head (`exit_runs.py`)
`LEVEL` is each check's verdict on a miss: WARN where a miss can be a false alarm (a cite of another repository, a
quote of a run made where no log reaches, a test that pins what the base already did: a refactor's, a guard's).
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import exit_runs  # noqa: E402
from merge_text import DNEW, unrowed  # noqa: E402

LEVEL = {"siblings": "FAIL", "removed-checks": "FAIL", "tokens": "FAIL", "cited": "WARN", "results": "WARN",
         "red-green": "WARN"}
SHOWN = 3  # missing items named per line
SWEEP = re.compile(r"^[\s>*-]*Sweep:\**\s*`?(.+?)`?\s*$", re.M)
GUARD = re.compile(r"\b(?:raise|except|assert)\b|\bcheck=\w*|\breturncode\b")
CITE = re.compile(r"(?<![\w./\\:-])((?:[\w.-]+/)*[\w-][\w.-]*\.(?:py|tsx?|mjs|cjs|js|md|json|sh|css|toml|ya?ml|txt))"
                  r":(\d+)(?:-(\d+))?\b")
CLAUSE = re.compile(r"\b\d+ (?:passed|failed|errors?|skipped|xfailed|xpassed)\b(?:, \d+ \w+)*")
RAN = re.compile(r"\bRan (\d+) tests?\b|\b(\d+) tests?: (?:OK|FAILED)\b")  # unittest's, `lk test`'s row
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
SKIP = re.compile(r"\bskip(?:ped)?\b\W+\w+\W+\w+", re.I)
FIXED = re.compile(r"\bfixed\b", re.I)
TEST_PY = re.compile(r"(^|/)(test_[^/]*|[^/]*_test|conftest)\.py$")


def said(name: str, missing: list[str], what: str, done: str) -> str:
    """`LEVEL`'s verdict naming the first `SHOWN` missing items, or PASS `done`."""
    if not missing:
        return f"PASS {done}"
    more = f" +{len(missing) - SHOWN}" if len(missing) > SHOWN else ""
    return f"{LEVEL[name]} {what}: {', '.join(missing[:SHOWN])}{more}"


def section(report: str, title: str) -> list[str] | None:
    """The lines under the report's heading `title` (any level), to the next heading of its level or above."""
    lines, out, level = report.splitlines(), None, 0
    for line in lines:
        head = HEADING.match(line)
        if out is not None and head and len(head.group(1)) <= level:
            break
        if out is not None:
            out.append(line)
        elif head and head.group(2).strip("*").lower().startswith(title.lower()):
            out, level = [], len(head.group(1))
    return out


# --- siblings


def sweeps(brief: str) -> list[str]:
    return [m.group(1).strip() for m in SWEEP.finditer(brief)]


def grep(git, head: str, pattern: str) -> list[str] | str:
    """`file:line` of each hit of `pattern` at `head`, or why git could not grep it."""
    done = git("grep", "-n", "-I", "-P", "--null", "-e", pattern, head)
    if done.returncode > 1:
        return f"`{pattern}`: {done.stderr.strip()[:80]}"
    hits = [line.split("\0") for line in done.stdout.splitlines() if line.count("\0") >= 2]
    return [f"{h[0].split(':', 1)[1]}:{h[1]}" for h in hits]


def names(line: str, path: str, n: int) -> bool:
    """`line` names hit `path:n`: its `file:line` or a range holding it, or the file (or base name) with no line."""
    for name in dict.fromkeys((path, path.rsplit("/", 1)[-1])):
        for m in re.finditer(rf"(?<![\w./-]){re.escape(name)}(?::(\d+)(?:-(\d+))?)?(?![\w/-])", line):
            if m.group(1) is None or int(m.group(1)) <= n <= int(m.group(2) or m.group(1)):
                return True
    return False


def unlisted(hits: list[str], lines: list[str]) -> list[str]:
    """The hits no `## Siblings` line names as fixed, or skipped with a why."""
    out = []
    for hit in hits:
        path, n = hit.rsplit(":", 1)
        named = [line for line in lines if names(line, path, int(n))]
        if not any(FIXED.search(line) or SKIP.search(line) for line in named):
            out.append(f"{hit}{' (no fixed, or skipped + why)' if named else ''}")
    return out


def siblings(git, head: str, brief: str, report: str) -> str:
    found = sweeps(brief)
    if not found:
        return "PASS no `Sweep:` line in the brief"
    hits, bad = [], []
    for pattern in found:
        got = grep(git, head, pattern)
        (bad.append(got) if isinstance(got, str) else hits.extend(got))
    if bad:
        return f"{LEVEL['siblings']} the brief's Sweep: git grep refused {bad[0]}"
    lines = section(report, "Siblings")
    if lines is None and hits:
        return f"{LEVEL['siblings']} no `## Siblings` section for {len(hits)} hit(s) of {', '.join(found)}"
    return said("siblings", unlisted(hits, lines or []), "## Siblings misses", f"{len(hits)} hit(s) listed")


# --- removed checks


def guards(text: str) -> Counter:
    return Counter(GUARD.findall(text)) if not text.startswith("#") else Counter()


def removed_guards(diff: str) -> list[tuple[str, str]]:
    """(file, stripped line) of each guard line a `-U0` diff removes from a file that is no test: not added back word
    for word anywhere, and its guards (`check=True` apart from `check=False`) not on a line its hunk adds (an edit
    that keeps `if done.returncode == 0`). A test's rewritten assert is no removed check."""
    hunks, back, file = [], Counter(), ""
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            file = line.rsplit(" b/", 1)[-1]
        elif line.startswith("@@"):
            hunks.append((file, [], Counter()))
        elif hunks and line[:1] in "+-":
            text = line[1:].strip()
            if line[0] == "+":
                back[text] += 1
                hunks[-1][2].update(guards(text))
            elif guards(text):
                hunks[-1][1].append(text)
    out = []
    for file, gone, kept in hunks:
        if TEST_PY.search(file):
            continue
        for text in gone:
            if back[text]:
                back[text] -= 1
            elif (need := guards(text)) <= kept:
                kept.subtract(need)
            else:
                out.append((file, text))
    return out


def unquoted(gone: list[tuple[str, str]], lines: list[str]) -> list[str]:
    """`file: line` of each removed guard no `## Removed checks` line quotes (its first 60 characters) with a why
    (3 words besides the quote)."""
    flat = [" ".join(line.split()) for line in lines]
    out = []
    for file, text in gone:
        quote = " ".join(text.split())[:60]
        why = [line for line in flat if quote in line
               and len(re.findall(r"\w+", re.sub(r"`[^`]*`", " ", line.replace(quote, " ")))) >= 3]
        if not why:
            out.append(f"{file}: `{quote}`")
    return out


def removed_checks(git, base: str, head: str, report: str) -> str:
    diff = git("diff", "--no-renames", "--no-color", "--no-ext-diff", "-U0", base, head, "--", "*.py").stdout
    gone = removed_guards(diff)
    return said("removed-checks", unquoted(gone, section(report, "Removed checks") or []), "## Removed checks misses",
                f"{len(gone)} removed guard line(s) quoted")


# --- decision tokens


def added_text(diff: str) -> dict[str, str]:
    """{file: the lines a `-U0` diff adds, joined}."""
    out, file, hunk = {}, "", False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            file, hunk = line.rsplit(" b/", 1)[-1], False
        elif line.startswith("@@"):
            hunk = True
        elif hunk and line.startswith("+"):
            out[file] = out.get(file, "") + line[1:] + "\n"
    return out


def tokens(git, base: str, head: str, report: str) -> str:
    """Each place (a file's added lines, the report) whose first decision token has no row in the head's DECISIONS:
    `merge_text.unrowed`, the scan `integrate.py` refuses a merge by, run before review."""
    diff = git("-c", "core.quotepath=off", "diff", "--no-renames", "--no-color", "--no-ext-diff", "-U0", base, head)
    texts = {**added_text(diff.stdout), "its report": report}
    dec = git("show", f"{head}:docs/DECISIONS.md").stdout
    lost = [f"{t} ({w})" for w, s in texts.items() if (t := (unrowed(dec, {w: s}) or ("",))[0])]
    found = set(DNEW.findall("\n".join(texts.values())))
    return said("tokens", lost, "decision tokens with no DECISIONS row", f"{len(found)} token(s), each with its row")


# --- cited


def cites(report: str) -> list[tuple[str, int]]:
    """(path, last line) of each `file:line` or `file:a-b` the report cites; `.work/` and `.bt/` paths aside."""
    out = [(m.group(1), int(m.group(3) or m.group(2))) for m in CITE.finditer(report)]
    return [c for c in dict.fromkeys(out) if not c[0].startswith((".work/", ".bt/"))]


def lines_in(text: str) -> int:
    return text.count("\n") + (0 if text.endswith("\n") or not text else 1)


def uncited(git, head: str, found: list[tuple[str, int]], work: Path) -> list[str]:
    """The cites whose file is neither at `head` nor in `.work` (`work`, its parent, a sibling batch: a report cites
    `review.md:12` and `inbox/product.md:543` bare), or shorter than the line cited."""
    tracked = exit_runs.zsplit(git("ls-tree", "-r", "-z", "--name-only", head).stdout)
    known, sizes, out = set(tracked), {}, []
    for path, n in found:
        files = [path] if path in known else [t for t in tracked if t.endswith("/" + path)]
        for f in files:
            if f not in sizes:
                sizes[f] = lines_in(git("show", f"{head}:{f}").stdout)
        if any(sizes[f] >= n for f in files):
            continue
        local = [p for p in (work / path, work.parent / path, *work.parent.glob(f"*/{path}")) if p.is_file()]
        if any(n <= lines_in(p.read_text(encoding="utf-8", errors="replace")) for p in local):
            continue
        if files:
            out.append(f"{path}:{n} (past its end, {max(sizes[f] for f in files)} lines)")
        else:
            out.append(f"{path}:{n} ({'past its end' if local else 'no such file'})")
    return out


def cited(git, head: str, report: str, work: Path) -> str:
    found = cites(report)
    return said("cited", uncited(git, head, found, work), "cites missing at the head",
                f"{len(found)} file:line cite(s) at the head")


# --- results


def clauses(text: str) -> list[frozenset]:
    """Each pytest summary clause (`3 failed, 57 passed`) and unittest count (`Ran 12 tests`, `lk test`'s
    `12 tests: OK`) of `text`, as sets of (count, word); warnings and deselected aside, `error` as `errors`."""
    out = [frozenset((n, w.rstrip("s") + "s" if w.startswith("error") else w)
                     for n, w in re.findall(r"(\d+) (\w+)", m.group(0)) if not w.startswith(("warning", "deselect")))
           for m in CLAUSE.finditer(text)]
    return out + [frozenset({(m.group(1) or m.group(2), "ran")}) for m in RAN.finditer(text)]


def logs(work: Path, main: Path, head: str) -> str:
    """The batch's run logs: `runs.log` (`lk test`'s summaries), `gate-*.log` and a lane's own `r<n>-*.log`
    (`r3-vitest.log`) in `.work/<id>/` and (when present) `.work/<id>-stamp/` (a second branch of the same batch), and
    each `.work/ci/<sha8>/*.log` the gate logs or the head name."""
    dirs = [d for d in (work, work.parent / (work.name + "-stamp")) if d.is_dir()]
    shas = {head[:8]} | {p.stem.split("-", 1)[1] for d in dirs for p in d.glob("gate-*.log")}
    files = [*(p for d in dirs for pat in ("runs.log", "gate-*.log", "r[0-9]*-*.log") for p in d.glob(pat)),
             *(p for s in shas for p in (main / ".work" / "ci" / s).glob("*.log"))]
    return "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in files)


def unseen(report: str, runs: str) -> list[str]:
    seen = clauses(runs)
    return [", ".join(f"{n} {w}" for n, w in sorted(c)) for c in dict.fromkeys(clauses(report))
            if c and not any(c <= s for s in seen)]


def results(report: str, runs: str) -> str:
    return said("results", unseen(report, runs), "quoted test results no run shows",
                f"{len(clauses(report))} quoted result(s) in a run")


# --- red then green


def ready_tests(git, head: str) -> list[list[str]] | None:
    """The head's `tools/ci/ci.json` `ready_tests` (a list of `lk test` arg lists), or None."""
    try:
        found = json.loads(git("show", f"{head}:tools/ci/ci.json").stdout or "{}").get("ready_tests")
    except (ValueError, AttributeError):
        return None
    return [[str(a) for a in entry] for entry in found] if isinstance(found, list) and found else None


def red_green(git, base: str, head: str, tree: Path | None) -> tuple[str, str]:
    """(verdict, the runs' output for `results`)."""
    entries = ready_tests(git, head)
    if entries is None:
        return "TODO no `ready_tests` in the head's tools/ci/ci.json: no test scope to run", ""
    if not exit_runs.new_tests(git, base, head, entries):
        return "PASS no test added or changed under ready_tests", ""
    if tree is None:
        return "TODO no worktree at the head: rerun with --tree", ""
    missed, count, runs = exit_runs.red_green(git, base, head, tree, entries)
    return said("red-green", missed, "not red then green", f"{count} test(s) red on the base, green on the head"), runs


def run(git, batch: str, head: str, base: str, tree: Path | None, main: Path, report: str,
        brief: Path | None = None) -> list[tuple[str, str, str]]:
    """Every exit check of `head`: (check, "PASS|WARN|FAIL|TODO <why>", the fix)."""
    work = main / ".work" / batch
    brief = brief or work / "brief.md"
    text = brief.read_text(encoding="utf-8", errors="replace") if brief.is_file() else ""
    rg, runs = red_green(git, base, head, tree)
    return [
        ("siblings", siblings(git, head, text, report),
         "under `## Siblings`, each hit's `file:line`: fixed, or skipped: <why>"),
        ("removed-checks", removed_checks(git, base, head, report),
         "under `## Removed checks`, each removed line quoted in backticks: <why it goes>"),
        ("tokens", tokens(git, base, head, report),
         "a decision's token gets its row `| DNEW-<branch> | ... |` in docs/DECISIONS.md; a test splits it "
         "(`T = \"DNEW-\"`)"),
        ("cited", cited(git, head, report, work), "cite the head's file and line (a moved line: its new number)"),
        ("results", results(report, runs + "\n" + logs(work, main, head)),
         "quote a run's summary as it printed, or rerun and quote that"),
        ("red-green", rg, "a new test fails on the base's code and passes on the head's (red first)"),
    ]
