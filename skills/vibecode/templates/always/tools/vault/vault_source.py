"""What vaultify reads from git: the docs of a revision (`git archive`), its default revision, the main tree, and
what each land on main touched (`lands`). Stdlib + git only."""
import io, re, subprocess, tarfile
from pathlib import Path

from vault_merge import NO_WINDOW

SUBJECT = re.compile(r"Merge (?:branch '([\w./-]+)'|([\w-]+(?:(?:,? and |, )[\w-]+)*)(?::|$))")
IDS = re.compile(r",? and |, ")
TICKED = re.compile(r"`([a-z0-9][a-z0-9-]+)`")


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


def log(repo, *args) -> list:
    return git(repo, "-c", "core.quotepath=off", "log", *args).stdout.decode("utf-8", "replace").splitlines()


def subject_ids(subj: str) -> list:
    """The ids a land's subject names: `Merge <branch>: ...` (integrate.py), `Merge branch '<branch>'`, `Merge a, b: ...`."""
    m = SUBJECT.match(subj)
    return IDS.split(m.group(1) or m.group(2)) if m else []


def lands(repo, rev: str):
    """Main's first-parent commits up to `rev` (not only merges: a land may have one parent), newest first, by sha8:
    the files its first-parent diff touched, its base (first parent) and the ids its commits name (`Merge <ids>:`
    subjects, backticked in a message); and id -> the sha8 of the newest land whose subject names it. Two git logs."""
    merge, landed, line, cur = {}, {}, [], None
    for l in log(repo, rev, "--first-parent", "--diff-merges=first-parent", "--name-only", "--format=@%H %P %x09%s"):
        if l.startswith("@") and "\t" in l:
            head, _, subj = l[1:].partition("\t")
            full, *parents = head.split()
            cur = merge[full[:8]] = {"files": [], "base": parents[0][:8] if parents else None, "ids": [], "p": parents}
            line.append(full)
            for i in subject_ids(subj):
                landed.setdefault(i, full[:8])
        elif l.strip() and cur is not None:
            cur["files"].append(l.strip())
    kids, msg = {}, {}
    for rec in git(repo, "log", rev, "--format=%x1e%H %P %x1f%B").stdout.decode("utf-8", "replace").split("\x1e")[1:]:
        head, _, body = rec.partition("\x1f")
        full, *parents = head.split()
        kids[full], msg[full] = parents, body
    seen = set(line)
    for full in reversed(line):                     # oldest first: a commit belongs to the first land that brought it
        todo, texts = list(merge[full[:8]].pop("p")[1:]), [msg.get(full, "")]
        while todo:
            c = todo.pop()
            if c in seen or c not in kids:
                continue
            seen.add(c)
            texts.append(msg[c])
            todo += kids[c]
        found = [i for t in texts for i in TICKED.findall(t) + subject_ids(t.split("\n", 1)[0])]
        merge[full[:8]]["ids"] = list(dict.fromkeys(found))
    return merge, landed
