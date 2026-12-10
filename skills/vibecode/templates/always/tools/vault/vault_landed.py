"""What Now (`vault_now.py`) knows of a batch beyond its note: whether main holds its branch, and its spec or report when
it has no note. Stdlib + git; never raises: no repo or a failed git is "none"."""
import re, subprocess
from pathlib import Path

from vault_git import NO_WINDOW, env

GIT_TIMEOUT_S = 20
ID = re.compile(r"^[a-z0-9][a-z0-9.-]*$")


def merged(repo):
    """The branches main holds: one a merge commit on main's first-parent line names (`Merge branch 'x'`: a deleted
    branch too), or one whose tip main holds off that line (`for-each-ref --merged`: `git merge-base --is-ancestor` for
    every branch at once). A branch cut from main with nothing on it yet sits on that line: not merged; nor is a name
    reused after its merge with work main lacks (`--no-merged`)."""
    if repo is None or not (Path(repo) / ".git").exists():
        return set()
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], env=env(), capture_output=True, encoding="utf-8",
                                    errors="replace", timeout=GIT_TIMEOUT_S, creationflags=NO_WINDOW, check=True).stdout
    try:
        log = run("log", "--first-parent", "--format=%H %s", "-n", "5000", "main")
        refs = run("for-each-ref", "--merged", "main", "--format=%(objectname) %(refname:short)", "refs/heads")
        ahead = run("for-each-ref", "--no-merged", "main", "--format=%(refname:short)", "refs/heads").split()
    except (OSError, subprocess.SubprocessError):
        return set()
    line = {l[:40] for l in log.splitlines()}
    out = set(re.findall(r"^[0-9a-f]{40} Merge branch '([^']+)'", log, re.M)) - set(ahead)
    return out | {n for s, _, n in (r.partition(" ") for r in refs.splitlines()) if s not in line and n != "main"}


def outside(bid, repo, work):
    """A batch with no note: (its file's uri, "spec" or "report"): `docs/specs/**/<id>.md`, else `.work/<id>/report.md`."""
    if not bid or not ID.match(bid):
        return None
    specs = sorted((Path(repo) / "docs" / "specs").rglob(f"{bid}.md")) if repo is not None else []
    for p, what in ((specs[0] if specs else None, "spec"), (Path(work) / bid / "report.md", "report")):
        if p is not None and p.is_file():
            return p.absolute().as_uri(), what
    return None
