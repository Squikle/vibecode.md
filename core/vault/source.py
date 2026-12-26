"""What the notes are made of: the docs of a commit, and from git's history when each came, what each merge touched."""
import io
import os
import re
import subprocess
import tarfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import common
from vault.text import history_key

SUBJECT = re.compile(r"Merge (?:branch '([\w./-]+)'|([\w-]+(?:(?:,? and |, )[\w-]+)*)(?::|$))")
IDS = re.compile(r",? and |, ")
TICKED = re.compile(r"`([a-z0-9][a-z0-9-]+)`")


def git(repo, *args, limit=120):
    """Bytes, so a doc arrives as it is. Without the `GIT_*` of a caller inside a git hook: they name another place.
    A path of any language comes as it is, not in quotes and codes."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    return subprocess.run(["git", "-C", str(repo), "-c", "core.quotepath=off", *args], capture_output=True, stdin=subprocess.DEVNULL, env=env,
                          creationflags=common.FLAGS if common.WIN else 0, timeout=limit)


def tree(repo, rev, folder="docs/") -> dict:
    """{path: text} of the docs at `rev` (a commit or a tree), and `AGENTS.md`. The docs' folder reads as `docs/`."""
    top = folder.strip("/")
    have = [p for p in (top, "AGENTS.md") if git(repo, "cat-file", "-e", f"{rev}:{p}").returncode == 0]
    if not have:
        return {}
    done = git(repo, "archive", "--format=tar", rev, *have)
    if done.returncode:
        common.refuse(f"git archive {rev}: {done.stderr.decode('utf-8', 'replace').strip()}", "see git's message")
    out = {}
    with tarfile.open(fileobj=io.BytesIO(done.stdout)) as tar:
        for m in tar:
            if m.isfile() and m.name.endswith(".md"):
                name = "docs/" + m.name[len(top) + 1:] if m.name.startswith(top + "/") else m.name
                out[name] = tar.extractfile(m).read().decode("utf-8", "replace")
    return out


def on_disk(folder) -> dict:
    """The same for docs that git never sees, `.work/docs/`."""
    folder = Path(folder)
    return {"docs/" + p.relative_to(folder).as_posix(): p.read_bytes().decode("utf-8", "replace") for p in sorted(folder.rglob("*.md"))}


def log(repo, *args) -> list:
    return git(repo, "log", *args).stdout.decode("utf-8", "replace").splitlines()


def subject_ids(subj: str) -> list:
    """The ids a land's subject names: `Merge <branch>: ...` (integrate.py), `Merge branch '<branch>'`, `Merge a, b: ...`."""
    m = SUBJECT.match(subj)
    return IDS.split(m.group(1) or m.group(2)) if m else []


def local(ct) -> str:
    """A commit's unix time as local `YYYY-MM-DDTHH:MM`: a datetime property in Obsidian."""
    return time.strftime("%Y-%m-%dT%H:%M", time.localtime(int(ct)))


def lands(repo, rev: str, subject=None):
    """Main's first-parent commits up to `rev` (not only merges: a land may have one parent), newest first, by sha8:
    the files its first-parent diff touched, its base (first parent) and the ids its commits name (`Merge <ids>:`
    subjects, backticked in a message); and id -> the sha8 of the newest land whose subject names it. Two git logs.
    `subject` (a dict) gets id -> the local time of that newest land."""
    merge, landed, line, cur, named, subject = {}, {}, [], None, {}, {} if subject is None else subject
    for l in log(repo, rev, "--first-parent", "--diff-merges=first-parent", "--name-only", "--format=@%H %ct %P %x09%s"):
        if l.startswith("@") and "\t" in l:
            head, _, subj = l[1:].partition("\t")
            full, ct, *parents = head.split()
            cur = merge[full[:8]] = {"files": [], "base": parents[0][:8] if parents else None, "ids": [], "p": parents}
            line.append(full)
            named[full[:8]] = set(subject_ids(subj))
            for i in subject_ids(subj):
                landed.setdefault(i, full[:8])
                subject.setdefault(i, local(ct))
        elif l.strip() and cur is not None:
            cur["files"].append(l.strip())
    kids, msg = {}, {}
    for rec in git(repo, "log", rev, "--format=%x1e%H %P %x1f%B").stdout.decode("utf-8", "replace").split("\x1e")[1:]:
        head, _, body = rec.partition("\x1f")
        full, *parents = head.split()
        kids[full], msg[full] = parents, body
    seen, whole = set(line), {k for k, v in merge.items() if len(v["p"]) > 1}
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
    for full in reversed(line):                     # `Merge branch 'x'`, then a commit `Merge x: its rows`: one merge
        sha, now = full[:8], merge[full[:8]]
        old = merge.get(now["base"])
        if old and sha not in whole and now["base"] in whole and named[sha] & named[now["base"]]:
            merge[sha] = {"files": list(dict.fromkeys(old["files"] + now["files"])), "base": old["base"],
                          "ids": list(dict.fromkeys(now["ids"] + old["ids"]))}
            whole.add(sha)                          # a second such commit goes the same way
    return merge, landed


def history(repo, rev: str, folder="docs/") -> dict:
    """From git, in local time: when each spec reached `docs/specs/done` on main's first-parent line (`done`), when a
    land whose subject names an id landed (`subject`), `lands` (`merge`, `landed`), each doc's first add and last change
    outside merges (`file`, by `history_key`, followed across renames) and each line of QUESTIONS (`line`, `blamed`)."""
    top, subject = folder.strip("/"), {}
    with ThreadPoolExecutor() as pool:                         # each waits for git: four at once take as long as one
        done, landed, file, line = (pool.submit(*job) for job in (
            (done_at, repo, rev, top), (lands, repo, rev, subject), (file_times, repo, rev, top),
            (blamed, repo, rev, f"{top}/QUESTIONS.md")))
    merge, landed = landed.result()
    return {"done": done.result(), "subject": subject, "merge": merge, "landed": landed, "file": file.result(), "line": line.result()}


def done_at(repo, rev, top) -> dict:
    out, t = {}, None
    for l in log(repo, rev, "--first-parent", "--diff-merges=first-parent", "--format=@%ct", "--diff-filter=A",
                 "--no-renames", "--name-only", "--", f"{top}/specs/done"):
        if l.startswith("@"):
            t = local(l[1:])
        elif l.endswith(".md"):
            out.setdefault(Path(l).stem, t)                    # newest first: the last time it moved there
    return out


def file_times(repo, rev: str, top="docs") -> dict:
    """`history_key` -> (first add, last change) of each doc, renames followed; a merge's diff carries no times."""
    alias, gone, created, updated, t, merge = {}, set(), {}, {}, None, False   # alias: a path then -> its path at rev
    for l in log(repo, rev, "--topo-order", "--diff-merges=first-parent", "--format=@%ct %p", "--name-status", "-M",
                 "--", top, "AGENTS.md"):
        if l.startswith("@"):
            ct, *parents = l[1:].split()
            t, merge = local(ct), len(parents) > 1
            continue
        f = ["docs" + x[len(top):] if x.startswith(top + "/") else x for x in l.split("\t")]
        if len(f) < 2 or f[0][:1] not in "AMRC":
            continue                                           # a delete
        p, kind = history_key(f[-1]), f[0][0]
        if p.startswith("spec:"):
            if not merge:
                updated.setdefault(p, t)
                created[p] = t if kind in "AC" else created.get(p)   # newest first: the oldest add stays
            continue
        if p in gone and p not in alias:
            continue                                           # a path that was another file further back
        cur = alias.get(p, p)
        if merge:
            if kind == "R":
                alias[f[1]] = cur
            continue
        updated.setdefault(cur, t)
        if kind in "ACR":                                      # newest first: below this commit the path is not this file
            alias.pop(p, None)
            gone.add(p)
            if kind == "R":
                alias[f[1]] = cur
            else:
                created[cur] = t
    return {p: (created.get(p), u) for p, u in updated.items()}


def blamed(repo, rev: str, path: str) -> dict:
    """Each line of `path` at `rev` -> when it was last committed (local time); {} when git has no such file."""
    r = git(repo, "blame", "--line-porcelain", rev, "--", path)
    out, t = {}, None
    for l in r.stdout.decode("utf-8", "replace").splitlines() if not r.returncode else ():
        if l.startswith("committer-time "):
            t = local(l.split()[1])
        elif l.startswith("\t"):
            out.setdefault(l[1:], t)
    return out
