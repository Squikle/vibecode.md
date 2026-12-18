"""Can a role's agent start in this tree? `roles.py may` asks before every spawn (Hermes Agent's
`skipped_nonspawnable`: never a fallback agent).

A spawn takes `.opencode/agents/<agent>.md` from the tree its parent session runs in; a missing one falls back to the
built-in `general` with "Unknown agent" (seen 2026-12-01: a coordinator in a worktree thousands of commits behind
`main`). So the check fails, with no fallback, when (a) that file is missing here, (b) this tree's coordinator kit
(`KIT`) is not `main`'s, or (c) git cannot tell.
"""
import subprocess

from lk import MAIN

KIT = (".opencode/agents", "tools/work", "docs/workflow/coordinator.md")


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", timeout=30)


def problems(root, agent):
    """Why `agent` cannot start in `root`, one line each; empty when it can. `agent` None: the built-in `general`."""
    out = []
    if agent and not (root / ".opencode" / "agents" / f"{agent}.md").is_file():
        out.append(f'no .opencode/agents/{agent}.md in {root}: a spawn here runs as general ("Unknown agent: {agent}")')
    try:
        diff = git(root, "diff", "--name-only", "-z", "HEAD", MAIN, "--", *KIT)
    except (OSError, subprocess.TimeoutExpired) as e:
        return out + [f"cannot compare {root} with {MAIN} (lk.MAIN): {e}"]
    names = [n for n in diff.stdout.split("\0") if n]  # one path per NUL: a space is no cut
    if diff.returncode:
        out.append(f"cannot compare {root} with {MAIN} (lk.MAIN): {diff.stderr.strip() or 'git failed'}")
    elif names:
        out.append(f"{root}'s coordinator kit differs from {MAIN} in {len(names)} files (first: {names[0]})")
    return out


def fix(root):
    """Where a session that may spawn belongs: the worktree with `main` checked out."""
    try:
        lines = git(root, "worktree", "list", "--porcelain").stdout.splitlines()
    except (OSError, subprocess.TimeoutExpired):
        lines = []
    path = None
    for line in lines:
        if line.startswith("worktree "):
            path = line[len("worktree "):]
        elif line == f"branch refs/heads/{MAIN}" and path:
            return f"move the session to {path}, then spawn again"
    return f"start the session in the worktree that has {MAIN} checked out, then spawn again"
