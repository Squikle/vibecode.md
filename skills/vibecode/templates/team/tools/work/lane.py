#!/usr/bin/env python3
"""A builder lane's worktree, with the shared dependency folders linked (never copied, never installed into).

    python3 -I tools/work/lane.py new <lane> <branch> [--from main] [--link web/node_modules --link api/.venv]
    python3 -I tools/work/lane.py remove <lane> [--link web/node_modules --link api/.venv]

`new`: a worktree at `<repo>-wt/<lane>` beside the main tree, on a new branch from `--from`; each `--link` folder of
the main tree linked into it (a junction on Windows, a symlink elsewhere); one line names the lane. A `--link` that is
no folder of the main tree: exit 2 and nothing made (a lane tree without its dependency folder ran no test, unseen).
`remove`: unlinks each `--link` first, then `git worktree remove` (no `--force`: git refuses rather than delete through
a link or lose a change). A real folder where a link should be: exit 1, nothing removed."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import os
import stat
import subprocess
from pathlib import Path

WINDOWS = os.name == "nt"


def main_tree() -> Path:
    out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True,
                         text=True)
    if out.returncode:
        raise SystemExit(f"lane.py: not in a git checkout ({out.stderr.strip()})")
    return Path(out.stdout.strip()).parent


def is_junction(path: Path) -> bool:
    """A Windows junction (`Path.is_junction` is 3.12's)."""
    try:
        return getattr(os.lstat(path), "st_reparse_tag", 0) == stat.IO_REPARSE_TAG_MOUNT_POINT
    except (OSError, AttributeError):
        return False


def link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if WINDOWS:  # a junction needs no admin right and no developer mode, a symlink does
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(dst), str(src)], capture_output=True, text=True)
        if done.returncode:
            raise SystemExit(f"lane.py: no junction {dst}: {(done.stdout + done.stderr).strip()}")
    else:
        os.symlink(src, dst, target_is_directory=True)


def new(root: Path, wt: Path, a: argparse.Namespace) -> int:
    missing = [str(root / rel) for rel in a.link if not (root / rel).is_dir()]
    if missing:  # checked before the tree: a lane that lacks one runs no test and nobody sees it
        print(f"lane.py: no {', '.join(missing)} to link, so no lane made: install it in the main tree, or pass a"
              " dependency folder that exists there", file=sys.stderr)
        return 2
    if subprocess.run(["git", "-C", str(root), "worktree", "add", str(wt), "-b", a.branch, a.base]).returncode:
        return 1
    for rel in a.link:
        link(root / rel, wt / rel)
    print(f"lane {a.name} at {wt} on {a.branch} (from {a.base})")
    return 0


def remove(root: Path, wt: Path, a: argparse.Namespace) -> int:
    links = [wt / rel for rel in a.link if os.path.lexists(wt / rel)]
    real = [p for p in links if not (p.is_symlink() or is_junction(p))]
    if real:
        print(f"lane.py: not a link, so nothing removed: {', '.join(map(str, real))}", file=sys.stderr)
        return 1
    for p in links:
        if is_junction(p):
            os.rmdir(p)  # the junction alone, never the folder it points at
        else:
            os.unlink(p)
    return 1 if subprocess.run(["git", "-C", str(root), "worktree", "remove", str(wt)]).returncode else 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="lane.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new")
    n.add_argument("name")
    n.add_argument("branch")
    n.add_argument("--from", dest="base", default="main")
    r = sub.add_parser("remove")
    r.add_argument("name")
    for p in (n, r):
        p.add_argument("--link", action="append", default=[], help="a dependency folder of the main tree")
    a = ap.parse_args(argv)
    root = main_tree()
    wt = root.parent / f"{root.name}-wt" / a.name
    return new(root, wt, a) if a.cmd == "new" else remove(root, wt, a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
