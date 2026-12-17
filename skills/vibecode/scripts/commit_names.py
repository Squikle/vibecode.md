#!/usr/bin/env python3
"""The kit's name scan on each commit message at commit time: a branch's subjects that named the source project
passed its build and its review, and the scan refused them only at the merge (`tests/test_unpushed_messages.py`, in
the suites), after a conflict merge; a reword then cost one more session. Stdlib only.

python3 -I skills/vibecode/scripts/commit_names.py install [--python <exe>]   (once per clone: worktrees share hooks)
python3 -I skills/vibecode/scripts/commit_names.py remove
python3 -I skills/vibecode/scripts/commit_names.py check <message file>        (what the hook runs)

`install` writes `commit-msg` (POSIX sh, marked `kit-commit-names`) into `git rev-parse --git-path hooks`; a
`commit-msg` not ours: refused, nothing changed. The hook runs the `commit_names.py` of the tree being committed (a
tree without one: the commit goes on), so each branch is checked by its own words. `git commit` and `git merge` both
run it; `--no-verify` skips it, and the suites' scan still reads every message not pushed yet.
`check`: the message's lines, a `--verbose` diff left out, against `hits` of
`tests/test_no_source_names.py`, its words and exceptions (and the clone's private words); a hit is exit 1 with
each line named, else exit 0. `--python` (default: this one) runs the check; gone, every commit is refused with the
fix (`--no-verify` skips it)."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = "kit-commit-names"
NAME = "commit-msg"
SCISSORS = "# ------------------------ >8 ------------------------"   # `git commit --verbose`: the diff below it
SAY = 'say "the source project", "the owner" or "the second machine"'

SH = """#!/bin/sh
# {mark}: the kit's name scan on this commit's message (skills/vibecode/scripts/commit_names.py; its `remove` takes it out)
t="$(git rev-parse --show-toplevel)/skills/vibecode/scripts/commit_names.py"
[ -f "$t" ] || exit 0
[ -x '{py}' ] || {{ echo '{mark}: no python at {py}: commit refused; install again (--python <exe>) or remove it' >&2; exit 1; }}
exec '{py}' -I -X utf8 "$t" check "$1" </dev/null
"""


def git(repo, *args) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", timeout=30)
    if r.returncode:
        raise SystemExit(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def hooks_of(repo) -> Path:
    """Git's hooks folder (`core.hooksPath` honoured), shared by every worktree of the clone."""
    top = git(repo, "rev-parse", "--show-toplevel")
    return (Path(top) / git(top, "rev-parse", "--path-format=absolute", "--git-path", "hooks")).resolve()


def ours(p: Path) -> bool:
    return p.is_file() and MARK.encode() in p.read_bytes()[:400]


def body(message: str) -> str:
    """The lines before a `--verbose` diff, `#` lines too: `-m` and `-F` keep them (cleanup `whitespace`)."""
    return message.split(SCISSORS, 1)[0]


def found(message: str) -> list[str]:
    """Each line of `message` the kit's scan finds, as `line <n>: <text>` (line 1 is the subject)."""
    sys.path.insert(0, str(HERE / "tests"))
    from test_no_source_names import hits   # the scan's own words: one list, never a copy
    return [f"line {h.split(':', 2)[1]}: {h.split(':', 2)[2].strip()}" for h in hits("", body(message))]


def check(a) -> int:
    try:
        text = Path(a.file).read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        print(f"{MARK}: the message file is unreadable ({type(e).__name__}): commit refused", file=sys.stderr)
        return 1
    bad = found(text)
    for line in bad:
        print(f"{MARK}: the message names the source project, the owner or a machine: {line}", file=sys.stderr)
    if bad:
        print(f"{MARK}: commit refused; {SAY}, then commit again (the message is in {a.file})", file=sys.stderr)
    return 1 if bad else 0


def install(a) -> int:
    hooks, py = hooks_of(a.repo), Path(a.python)
    hook = hooks / NAME
    if hook.exists() and not ours(hook) or "'" in str(py):
        print(f"refused: {hook} is not ours, or a quote in {py}; nothing changed")
        return 1
    hooks.mkdir(parents=True, exist_ok=True)
    hook.write_bytes(SH.format(mark=MARK, py=py.as_posix()).encode("utf-8"))
    hook.chmod(0o755)
    print(f"installed: {hook} (python: {py})")
    return 0


def remove(a) -> int:
    hook = hooks_of(a.repo) / NAME
    if not ours(hook):
        print("not installed: nothing changed")
        return 0
    hook.unlink()
    print(f"removed: {hook}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="verb", required=True)
    for verb in ("install", "remove"):
        s = sub.add_parser(verb)
        s.add_argument("--repo", default=os.getcwd(), help="a folder in the clone (default: here)")
        if verb == "install":
            s.add_argument("--python", default=sys.executable, help="the python the hook runs (default: this one)")
    sub.add_parser("check").add_argument("file", help="the commit message file git passes the hook")
    a = p.parse_args(argv)
    return {"install": install, "remove": remove, "check": check}[a.verb](a)


if __name__ == "__main__":
    sys.exit(main())
