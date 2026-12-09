"""What vaultify reads from git: the docs of a revision (`git archive`), its default revision, the main tree. Stdlib
+ git only."""
import io, subprocess, tarfile
from pathlib import Path

from vault_merge import NO_WINDOW


def git(repo, *args) -> subprocess.CompletedProcess:
    """In the git hook: a hang may not hold the commit (each call is an archive, a log or one blame, under 1 s)."""
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, creationflags=NO_WINDOW, timeout=60)


def default_rev(repo) -> str:
    """The gate's base rule (`tools/ci/gate.py` `default_base`, kept apart: this folder also runs copied alone, as
    `integrate.py`'s vault check): local `main`, else `origin/main`."""
    return "main" if git(repo, "rev-parse", "--verify", "--quiet", "refs/heads/main").returncode == 0 else "origin/main"


def source_tree(repo, rev: str, tmp: str):
    top = set(git(repo, "ls-tree", "--name-only", rev).stdout.decode("utf-8", "replace").split("\n"))
    paths = [p for p in ("docs", "AGENTS.md") if p in top]
    if not paths:
        raise SystemExit(f"{rev} has no docs/ and no AGENTS.md")
    r = git(repo, "archive", "--format=tar", rev, *paths)
    if r.returncode:
        raise SystemExit("git archive failed: " + r.stderr.decode("utf-8", "replace").strip())
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tf:
        for m in tf:
            if m.isfile() and not m.name.startswith("/") and ".." not in Path(m.name).parts:
                dest = Path(tmp) / m.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(tf.extractfile(m).read())


def main_tree(repo) -> Path:
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.decode().strip()
    return Path(common).parent if common else Path(repo)
