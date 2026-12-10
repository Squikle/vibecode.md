"""`coord-watch.py`'s tree lines:
- `WATCH[main-dirty]`: the tree on branch `main` has a change, no merge runs in it (`MERGE_HEAD`), and its newest change
  is SETTLE_MIN old (`integrate.py` edits docs between its commits). A lane that writes by a relative path lands its
  change in the main tree, where it sits unseen. `.playwright-mcp/` is the browser tool's own.
- `WATCH[pins-stale-<N>]`: `news_pins.watch`.
No `WATCH[shared-node-modules]` (the source project's count of one shared `web/node_modules`): a lane here links the
folders `lane.py --link` names, none fixed, so there is no one folder to count.
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import importlib.util
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETTLE_MIN = 10
IGNORED = (".playwright-mcp/",)
GIT_S = 30           # the watchdog runs it: a hung git never holds its beat
SHOWN = 3            # changed paths named in the line


def git(repo: Path, *args: str) -> str:
    """Its stdout; "" when git fails or hangs."""
    try:
        out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=GIT_S)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout if out.returncode == 0 else ""


def main_tree(repo: Path) -> Path | None:
    """The worktree on branch `main` (`git worktree list`): a linked one, or the repository itself."""
    tree = None
    for line in git(repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            tree = Path(line[len("worktree "):])
        elif line == "branch refs/heads/main" and tree:
            return tree
    return None


def changed(tree: Path) -> list[str]:
    """Its changed and untracked paths (`status -z`: a rename's second entry is its old name)."""
    out, parts = [], git(tree, "status", "--porcelain", "-z", "--untracked-files=all").split("\0")
    while parts:
        entry = parts.pop(0)
        if len(entry) < 4:
            continue
        if entry[0] in "RC" and parts:
            parts.pop(0)
        if not entry[3:].startswith(IGNORED):
            out.append(entry[3:])
    return out


def mtime(path: Path) -> float:
    """Deleted, or gone since `status`: as old as it gets."""
    try:
        return path.stat().st_mtime
    except OSError:
        return 0


def dirty(work: Path, now: float) -> list[str]:
    """Judged only when `work`'s folder is a checkout's top itself: git walks up from any other folder (a test's temp
    `.work` inside a dirty checkout; a bare `.git` folder)."""
    top = git(work.parent, "rev-parse", "--show-toplevel").strip()
    tree = main_tree(work.parent) if top and Path(top).resolve() == work.parent.resolve() else None
    paths = changed(tree) if tree else []
    if not paths:
        return []
    merge = git(tree, "rev-parse", "--git-path", "MERGE_HEAD").strip()
    if merge and (tree / merge).exists():
        return []
    newest = max(mtime(tree / p) for p in paths)
    if now - newest < SETTLE_MIN * 60:
        return []
    more = f" and {len(paths) - SHOWN} more" if len(paths) > SHOWN else ""
    return [f"WATCH[main-dirty]: {tree} has {len(paths)} change(s) no merge is making "
            f"({', '.join(paths[:SHOWN])}{more}): "
            f"`git -C {tree} status`; a lane's relative-path write moves to its branch, then main is restored"]


def watch(work: Path, now: float) -> list[str]:
    spec = importlib.util.spec_from_file_location("news_pins", HERE / "news_pins.py")
    pins = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pins)
    return dirty(work, now) + pins.watch(work, now)
