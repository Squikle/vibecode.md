#!/usr/bin/env python3
"""May a lane for <id> start? Answers before its worktree is made (`lane.py new`), so a lane never builds a row whose
grooming pass is still open.

    python3 -I -X utf8 tools/work/lane-start.py <id> [--plan <dir>]

The pass that groomed the row is the newest folder of the main tree's `.work/plan/` (by name, each run of digits as a
number: `-10` after `-9`) whose `pass.md` lists the id: the id in backticks (a row number: before its slug) on a line
that starts `**ROWS:**` or `**PLANNED:**`; prose and tables that name it do not count. Its `**PLANNED:**` line lists it:
`START`, exit 0. Its `**ROWS:**` line alone: `WAIT: pass <name> has no PLANNED`, exit 1. No pass lists it:
`START: no pass lists <id>`, exit 0 (a row groomed before the two lines, or built from the owner's direct word). The
product lead writes both lines (`docs/workflow/product.md`, steps 5 and 7). A `--plan` that is not a folder: exit 2
with the fix. On a START the tree comes from `lane.py new <lane> <id> --link <dependency folder>`, which makes nothing
when a `--link` is missing from the main tree (a tree without it runs no test, unseen).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
from lane import main_tree  # noqa: E402  (the parent of the shared git dir, as lane.py makes worktrees beside it)


def newest_first(names):
    """Folder names, newest first: compared piece by piece, each run of digits as a number (`-10` after `-9`)."""
    return sorted(names, key=lambda n: [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", n)], reverse=True)


def listed(text, rid):
    """(on a `**ROWS:**` line, on a `**PLANNED:**` line): where pass.md's text lists `rid`; an all-digit `rid` is the
    row number before its slug (``12 `login-page` ``), so a number typed for the slug does not fall through to START."""
    tick = re.compile(rf"(?<![\w`]){rid} `" if rid.isdigit() else re.escape(f"`{rid}`"))
    lines = [ln.strip() for ln in text.splitlines()]
    return (any(ln.startswith("**ROWS:**") and tick.search(ln) for ln in lines),
            any(ln.startswith("**PLANNED:**") and tick.search(ln) for ln in lines))


def answer(rid, plan: Path):
    """(exit code, line) for row id `rid` from the pass folders under `plan`."""
    names = [p.name for p in plan.iterdir() if (p / "pass.md").is_file()] if plan.is_dir() else []
    for name in newest_first(names):
        rows, planned = listed((plan / name / "pass.md").read_text(encoding="utf-8", errors="replace"), rid)
        if planned:
            return 0, f"START: {rid} is PLANNED in pass {name}"
        if rows:
            return 1, f"WAIT: pass {name} has no PLANNED"
    return 0, f"START: no pass lists {rid}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("id", help="the row's id, as the pass names it in backticks")
    ap.add_argument("--plan", help="the pass folders (default: the main tree's .work/plan)")
    a = ap.parse_args(argv)
    if a.plan and not Path(a.plan).is_dir():
        print(f"lane-start: no folder {a.plan}: pass the folder that holds the passes (the main tree's .work/plan), "
              "or leave --plan out", file=sys.stderr)
        return 2
    code, line = answer(a.id, Path(a.plan) if a.plan else main_tree() / ".work" / "plan")
    print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
