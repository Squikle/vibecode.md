#!/usr/bin/env python3
"""The docs check before a docs commit on `main`: a commit in main's worktree that stages a `docs/` file or any `.md`
first runs `CHECKS`; a red refuses it with the check's last lines. Stdlib only.

python3 -I tools/work/precommit.py install [--python <exe>]   (once per clone; every worktree shares the hooks)
python3 -I tools/work/precommit.py remove | print

`install` writes `pre-commit` (POSIX sh, marked `docs-precommit`) into `git rev-parse --git-path hooks`: a hook not
ours is chained (`pre-commit.docs-chained`), run first, and its refusal stands; that slot taken, it refuses.
On every branch it then refuses a commit whose staged lines hold a conflict marker (`merge-marker-guard`: a failed
resolve script and the commit chained after it; one `git diff --cached --check`). Then it reads the branch from the
HEAD file with shell builtins: in any worktree but main's it starts no other process.
`--python` (default: this one) runs the checks. `git commit --no-verify` skips the hook; a tool's own
bookkeeping commit on main passes it, and `git merge` runs `pre-merge-commit`, not this hook.
`run` (what the hook calls): no staged docs file, exit 0; else each of `CHECKS` from the tree's top, exit 1 on the
first red. A run over `TIMEOUT_S`, or a check that is not in the tree, lets the commit through with one stderr line.
Set-up: `CHECKS` names this project's docs checks; `install` refuses while one is missing, with the fix.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import os
import subprocess
import time
from pathlib import Path

MARK = "docs-precommit"
NAME = "pre-commit"
CHAIN = ".docs-chained"
CHECKS = ("tools/work/check-docs.py",)  # each run as `<python> -I -X utf8 <tree>/<check>`, from the tree's top
TIMEOUT_S = 60      # past this the commit goes on, never hangs
TAIL = 25           # the check's last lines shown on a red

SH = """#!/bin/sh
# {mark}: the docs check before a docs commit on main (tools/work/precommit.py; `precommit.py remove` takes it out)
c="${{0%/*}}/{name}{chain}"
if [ -x "$c" ]; then "$c" "$@" || exit $?; fi
# merge-marker-guard: no staged conflict marker, on any branch
o="$(git diff --cached --check 2>/dev/null)"
case "$o" in *"leftover conflict marker"*)
  echo "merge-marker-guard: commit refused, conflict markers staged:" >&2
  printf '%s\\n' "$o" | while IFS= read -r l; do case "$l" in *"leftover conflict marker") echo "  $l" >&2 ;; esac; done
  exit 1 ;;
esac
d="${{GIT_DIR:-.git}}"
if [ -f "$d" ]; then read -r d < "$d"; d="${{d#gitdir: }}"; fi
h=
if [ -f "$d/HEAD" ]; then read -r h < "$d/HEAD"; fi
case "$h" in
  "ref: refs/heads/main") ;;
  ""|"ref: refs/heads/.invalid") [ "$(git symbolic-ref -q HEAD)" = refs/heads/main ] || exit 0 ;;   # unread, reftable
  *) exit 0 ;;
esac
t="$(git rev-parse --show-toplevel)/tools/work/precommit.py"
[ -f "$t" ] || exit 0
exec '{py}' -I "$t" run </dev/null
"""


def git(repo, *args) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", timeout=30)
    if r.returncode:
        raise SystemExit(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def hooks_of(repo) -> Path:
    """Git's hooks folder (core.hooksPath aside), shared by every worktree."""
    top = git(repo, "rev-parse", "--show-toplevel")
    return (Path(top) / git(top, "rev-parse", "--path-format=absolute", "--git-path", "hooks")).resolve()


def ours(p: Path) -> bool:
    return p.is_file() and MARK.encode() in p.read_bytes()[:400]


def plan(hooks: Path) -> tuple[str, str]:
    """(what is there, what install does): install, rewrite, chain, or refuse."""
    p, c = hooks / NAME, hooks / (NAME + CHAIN)
    if not p.exists():
        return "missing", "install"
    if ours(p):
        return ("ours, chained to " + c.name if c.exists() else "ours"), "rewrite"
    return ("not ours, and " + c.name + " is taken", "refuse") if c.exists() else ("not ours", "chain it to " + c.name)


def docs(names: list[str]) -> list[str]:
    """The staged paths the checks read: under `docs/`, or any `.md`."""
    return [n for n in names if n.startswith("docs/") or n.endswith(".md")]


def missing(top: Path) -> list[str]:
    return [c for c in CHECKS if not (top / c).is_file()]


def install(a) -> int:
    hooks, py = hooks_of(a.repo), Path(a.python)
    now, do = plan(hooks)
    print(f"hooks: {hooks}\npython: {py}\n{NAME}: {now}, would {do}")
    lost = missing(Path(git(a.repo, "rev-parse", "--show-toplevel")))
    if lost:
        print(f"refused: no {', '.join(lost)} in this tree: set CHECKS in tools/work/precommit.py to the docs checks "
              "this project has, then install again; nothing changed")
    if a.verb == "print" or lost:
        return 1 if lost else 0
    if do == "refuse" or "'" in str(py):
        print(f"refused: {now}, or a quote in {py}; nothing changed")
        return 1
    hooks.mkdir(parents=True, exist_ok=True)
    if do.startswith("chain"):
        os.replace(hooks / NAME, hooks / (NAME + CHAIN))  # a rename keeps its mode and bytes
    (hooks / NAME).write_bytes(SH.format(mark=MARK, name=NAME, chain=CHAIN, py=py.as_posix()).encode("utf-8"))
    (hooks / NAME).chmod(0o755)
    print(f"installed: {NAME}")
    return 0


def remove(a) -> int:
    hooks = hooks_of(a.repo)
    p, c = hooks / NAME, hooks / (NAME + CHAIN)
    if not ours(p):
        print("not installed: nothing changed")
        return 0
    p.unlink()
    if c.exists():
        os.replace(c, p)
    print(f"removed: {NAME}")
    return 0


def run(a) -> int:
    """In git's hook, on main: the checks when a docs file is staged. Git's own `GIT_INDEX_FILE` reads what is staged;
    the checks get no `GIT_*`. They read the files on disk, so an unstaged edit counts too."""
    top = Path(git(a.repo, "rev-parse", "--show-toplevel"))
    names = subprocess.run(["git", "-C", str(top), "diff", "--cached", "--name-only", "-z"], capture_output=True,
                           text=True, encoding="utf-8", timeout=30).stdout.split("\0")
    if not docs(names):
        return 0
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(PYTHONDONTWRITEBYTECODE="1")
    t = time.monotonic()
    for check in missing(top):
        print(f"docs check: no {check}, not judged: set CHECKS in tools/work/precommit.py", file=sys.stderr)
    for check in (c for c in CHECKS if (top / c).is_file()):
        try:
            done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(top / check)], cwd=top, env=env,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=max(1, TIMEOUT_S - (time.monotonic() - t)))
        except subprocess.TimeoutExpired:
            print(f"docs check: over {TIMEOUT_S} s at {check}, not judged; the commit goes on", file=sys.stderr)
            return 0
        if done.returncode:
            lines = (done.stdout + done.stderr).strip().splitlines()
            print("\n".join([*lines[-TAIL:], f"docs check: {check} red in {time.monotonic() - t:.0f} s, commit refused "
                             f"({', '.join(docs(names)[:3])}). Fix it; a red that is not yours: "
                             "git commit --no-verify"]),
                  file=sys.stderr)
            return 1
    print(f"docs check: green in {time.monotonic() - t:.0f} s", file=sys.stderr)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The docs check before a docs commit on main "
                                             "(install, remove, print, run).")
    sub = ap.add_subparsers(dest="verb", required=True)
    for verb in ("install", "remove", "print", "run"):
        p = sub.add_parser(verb)
        p.add_argument("--repo", default=".", help="a path in the repository (default: here)")
        if verb in ("install", "print"):
            p.add_argument("--python", default=sys.executable, help="the python the hook runs (default: this one)")
    a = ap.parse_args(argv)
    return {"install": install, "print": install, "remove": remove, "run": run}[a.verb](a)


if __name__ == "__main__":
    sys.exit(main())
