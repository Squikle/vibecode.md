#!/usr/bin/env python3
"""`flow.py backlog-stale [--days N]`: each `docs/BACKLOG.md` row whose Status starts `needs grooming` now (the file
as it stands) and already did `DAYS` days ago (the file at main's last commit before then), so a move, a reword or a
`Waits on` edit never restarts its clock; oldest first: its number, its line's last touch by then (`git blame`'s author
time) and its Batch cell (at most `TITLE` characters). The product lead's pass grooms, merges or retires each, with
why (`docs/PLANNING.md`); `watch` gives the coordinator's watchdog its `WATCH[backlog-stale-<N>]` line while there is
one. Exit 0: it only reports; 2 a usage error.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import re, subprocess, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DAYS = 7      # a row a week in grooming: the product lead's pass owes it a word
TITLE = 60
STATUS = 3    # the cell: `| # | Batch | What | Status | Waits on | Same files as | Spec |`
ROW = re.compile(r"^\| (\d+) \|")
HEADER = re.compile(r"^[0-9a-f]{40} \d+ \d+")
FILE = "docs/BACKLOG.md"
HEAD = "| # | Batch | What | Status |"
USAGE = "usage: flow.py backlog-stale [--days N]"
GIT_S = 30    # a watchdog calls this each run: a hung git never stops its other keys


def git(repo: Path, *args: str) -> str:
    """Its stdout; "" when git is missing or runs over `GIT_S`."""
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=GIT_S).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def blame(repo: Path, rev: str, depth: int = 3) -> list[tuple[int, str]]:
    """(author time, text) of each line of `repo`'s `FILE` at `rev`; none without it. `-M`: a row moved unchanged
    keeps its time. A line of a commit that brought the whole file back after one deleted it (a stray commit and its
    restore) keeps its time from before the deletion."""
    got, sha, when, prev = [], "", 0, False
    for line in git(repo, "blame", "--line-porcelain", "-M", rev, "--", FILE).splitlines():
        if HEADER.match(line):
            sha, prev = line[:40], False
        elif line.startswith("author-time "):
            when = int(line.split()[1])
        elif line.startswith("previous "):
            prev = True
        elif line.startswith("\t"):
            got.append((when, line[1:], "" if prev else sha))  # no `previous`: the commit added the file whole
    before: dict[str, int] = {}
    for born in {s for _, _, s in got if s and depth}:
        gone = git(repo, "log", "-1", "--diff-filter=D", "--format=%H", born, "--", FILE).strip()
        before.update({text: w for w, text in blame(repo, gone + "^", depth - 1)} if gone else {})
    return [(min(w, before.get(text, w)) if s else w, text) for w, text, s in got]


def grooming(lines) -> list[tuple[int, list[str]]]:
    """(time, cells) of each `(time, line)` that is a table row whose Status starts `needs grooming`."""
    out = []
    for when, line in lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if ROW.match(line) and len(cells) > STATUS and cells[STATUS].lower().startswith("needs grooming"):
            out.append((when, cells))
    return out


def stale(repo: Path, now: float, days: float = DAYS) -> list[tuple[str, str, str]]:
    """(number, `YYYY-MM-DD` its line's last touch by `days` ago, title) of each row needing grooming now and then."""
    then = git(repo, "rev-list", "-1", "--first-parent", f"--before=@{int(now - days * 86400)}", "HEAD", "--",
               FILE).strip()
    if not then or not (repo / FILE).is_file():
        return []
    since = {cells[0]: when for when, cells in grooming(blame(repo, then))}
    rows = []
    for _, cells in grooming((0, line) for line in (repo / FILE).read_text(encoding="utf-8").splitlines()):
        if cells[0] in since:
            title = " ".join(cells[1].replace("`", "").split())
            rows.append((since[cells[0]], int(cells[0]), title if len(title) <= TITLE else title[:TITLE - 3] + "..."))
    return [(str(n), time.strftime("%Y-%m-%d", time.localtime(w)), t) for w, n, t in sorted(rows)]


def table(repo: Path) -> bool:
    """`FILE` has the table `STATUS` counts in: no table, no row is ever stale, so the command refuses."""
    f = repo / FILE
    return f.is_file() and any(line.startswith(HEAD) for line in f.read_text(encoding="utf-8").splitlines())


def watch(repo: Path, now: float) -> list[str]:
    """The watchdog's line while a row is stale; the count is in its key, so `coord-watch.py ack backlog-stale-<N>
    <until>` quiets these N and a new stale row brings it back."""
    n = len(stale(repo, now))
    return [f"WATCH[backlog-stale-{n}]: backlog-stale {n}: BACKLOG rows `needs grooming` now and {DAYS} days ago; "
            "`flow.py backlog-stale` lists them: the product lead's next pass grooms, merges or retires each"] if n else []


def main(argv: list[str], repo: Path | None = None, now: float | None = None) -> int:
    if argv[:1] == ["--days"] and len(argv) == 2 and argv[1].isdigit():
        days = int(argv[1])
    elif argv:
        print(USAGE, file=sys.stderr)
        return 2
    else:
        days = DAYS
    repo = repo or ROOT
    if not table(repo):
        print(f"backlog-stale: no `{HEAD}` table in {FILE}: set FILE and STATUS in tools/work/backlog_stale.py to "
              "this project's backlog, its Status cell's index", file=sys.stderr)
        return 2
    rows = stale(repo, now or time.time(), days)
    print(f"backlog-stale {len(rows)}: docs/BACKLOG.md rows `needs grooming` now and {days} days ago (date: the row's "
          "last edit by then): groom, merge or retire each, with why")
    for n, day, title in rows:
        print(f"  {n:>4}  {day}  {title}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
