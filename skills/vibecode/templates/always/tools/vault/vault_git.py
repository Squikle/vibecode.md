"""The vault's own git repo: a safety net, never pushed anywhere. Each build commits what changed since the last one
first (`edits <time>`: your edits and the app's flushes, so nothing is lost), writes, then commits its own
(`build <rev>`). What Obsidian later writes over a build then shows as a change you can discard (the Obsidian Git
plugin's Source Control view, `git restore` elsewhere). Stdlib + git; never raises: an error is the answer.

Ignored (`.gitignore`, written once): `.vaultify/` (the build's own state), the per-device `.obsidian/workspace*.json`,
`.trash/`, `live/` (`Now.md`, rewritten by the coordinator's tools every few minutes). `core.autocrlf=false` in the repo's own
config: a discard puts back the exact bytes the build's digests know (CRLF would read as an edit of every note). The
`GIT_*` variables are dropped: in a git hook they point at the project's repo, and a commit would land there.
"""
import os, subprocess, time
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)     # a scheduled run opens no console window on Windows
WHO = ["-c", "user.name=vault build", "-c", "user.email=vault-build@localhost"]   # this repo's commits only
IGNORE = ".vaultify/\n.obsidian/workspace*.json\n.trash/\nlive/\n"
GIT = "git"
PARTIAL = Path(".vaultify") / "build-partial"       # ignored: a build is writing (begin .. done)


def env() -> dict:
    return {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}


def git(vault: Path, *args, timeout=60):     # the first snapshot of ~3,000 notes took 9.8 s on one machine: 6x
    vault = Path(vault)
    return subprocess.run([GIT, f"--git-dir={vault / '.git'}", f"--work-tree={vault}", *WHO, *args], cwd=str(vault),
                          env=env(), capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=NO_WINDOW)


def ensure(vault: Path) -> None:
    vault = Path(vault)
    if (vault / ".git").exists():
        return
    vault.mkdir(parents=True, exist_ok=True)
    for args in (("init", "-q"), ("config", "core.autocrlf", "false"), ("config", "core.quotepath", "false")):
        r = git(vault, *args)
        if r.returncode:
            raise RuntimeError(r.stderr.strip() or f"git {args[0]} failed")
    gi = vault / ".gitignore"
    if not gi.exists():
        gi.write_text(IGNORE, encoding="utf-8", newline="\n")
    git(vault, "add", ".gitignore")
    git(vault, "commit", "-q", "--no-verify", "-m", "vault repo (tools/vault/vault_git.py)")   # the first `edits` is yours


def snap(vault, message: str) -> str:
    """Commit everything that changed: the short sha, 'clean', or 'error: ...'."""
    try:
        ensure(vault)
        r = git(vault, "add", "-A")
        if r.returncode:
            return "error: " + (r.stderr.strip().splitlines() or ["git add"])[-1][:160]
        if not git(vault, "status", "--porcelain").stdout.strip():
            return "clean"
        r = git(vault, "commit", "-q", "--no-verify", "-m", message)
        if r.returncode:
            return "error: " + (r.stderr.strip().splitlines() or ["git commit"])[-1][:160]
        return git(vault, "rev-parse", "--short", "HEAD").stdout.strip()
    except (OSError, subprocess.SubprocessError, RuntimeError) as e:
        return f"error: {type(e).__name__}: {str(e)[:160]}"


def edits(vault) -> str:
    """`edits <time>`; `build-partial <time>` when the last build died before its own commit (`begin` without `done`):
    its half-written files are in this one, with any edits since."""
    kind = "build-partial " if (Path(vault) / PARTIAL).exists() else "edits "
    return snap(vault, kind + time.strftime("%Y-%m-%d %H:%M"))


def begin(vault) -> None:
    """A build starts writing (after its `edits`)."""
    p = Path(vault) / PARTIAL
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(time.strftime("%Y-%m-%d %H:%M") + "\n", encoding="utf-8")


def done(vault, message: str) -> str:
    """The build's own commit; the marker goes once it landed (a failed commit leaves its files for `build-partial`)."""
    got = snap(vault, message)
    if not got.startswith("error"):
        (Path(vault) / PARTIAL).unlink(missing_ok=True)
    return got
