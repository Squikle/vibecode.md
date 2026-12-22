"""`kit deploy <project> --remove`, where a start is marked: the commits between it and the first deploy are undone together with
the kit, as one merge. git works it out before a byte is written: it fits as a whole, or nothing changes."""
import os
import tempfile
from pathlib import Path

import common
from deploy import deploy, look
from deploy.look import MANIFEST, ask, names


def plan(top, back, ours, theirs):
    """What to do: {"head", "start", "tree", "paths", "new": the files of `tree`, "undone", "kept"}. None: `back` is `HEAD`."""
    head = common.git("rev-parse", "HEAD", cwd=top)
    start = ask(top, "rev-parse", "-q", "--verify", f"{back}^{{commit}}")
    if not start or ask(top, "merge-base", "--is-ancestor", start, head) is None:
        common.refuse(f"{back} is no commit behind main", "--back <the last commit before the change to the kit>; --back HEAD "
                      "takes out the kit alone", 2)
    if start == head:
        return None
    first = (ask(top, "log", "--topo-order", "--reverse", "--diff-filter=A", "--format=%H", f"{start}..{head}", "--", MANIFEST)
             or common.refuse(f"no commit after {back} put the kit in", "--back HEAD takes out the kit alone")).split()[0]
    was, now, then = (_files(top, commit) for commit in (first, head, start))
    said = common.read(_record())
    if said and (said["head"], said["start"]) == (head, start) and ask(top, "cat-file", "-e", said["tree"]) is not None:
        tree, kept = said["tree"], said["kept"]  # a run was cut off before its commit: the same again
    else:
        tree, kept = _merge(top, back, first, start, head, (was, now, then), ours)
    new = _files(top, tree)
    paths = [path for path in {*now, *new} if now.get(path) != new.get(path)]
    if odd := _his(top, paths, now, new, tree):
        common.refuse(f"open edits in files that the way back changes: {names(odd)}", "commit them, or put them aside with "
                      "git stash push -- <file>, and after this git stash pop; then run this again")
    undone = ask(top, "log", "--reverse", "--format=%h %s", f"{start}..{first}^").splitlines()
    return {"head": head, "start": start, "tree": tree, "paths": paths, "new": new, "undone": undone,
            "kept": {*kept, *(path for path in theirs if path not in now or path in new and new[path] != then.get(path))}}


def apply(top, back, plan):
    """The files, then the commit: a run that is cut off between finds its plan again."""
    common.write(_record(), {key: sorted(plan[key]) if key == "kept" else plan[key] for key in ("head", "start", "tree", "kept")})
    index = set((ask(top, "ls-files", "-z") or "").split("\0"))
    for path in plan["paths"]:
        if path not in index and path not in plan["new"]:  # git restore would not know it
            (top / path).unlink(missing_ok=True)
    if some := [path for path in plan["paths"] if path in index or path in plan["new"]]:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "paths").write_bytes("\0".join(some).encode())
            common.git("--literal-pathspecs", "restore", f"--source={plan['tree']}", "--staged", "--worktree",
                       f"--pathspec-from-file={Path(folder) / 'paths'}", "--pathspec-file-nul", cwd=top)
    if plan["paths"]:
        undone = "\n".join(["", "Undone with it:", *plan["undone"]]) if plan["undone"] else ""
        commit = common.git("commit-tree", plan["tree"], "-p", plan["head"], "-m", f"Take the kit out, back to {back}.\n{undone}", cwd=top)
        common.git("update-ref", "-m", "kit deploy --remove --back", "HEAD", commit, plan["head"], cwd=top)
    _record().unlink(missing_ok=True)


def _record():
    return common.work() / "kit/back.json"


def _files(top, tree):
    """{path: (mode, blob)} of a commit or a tree."""
    rows = common.git("ls-tree", "-r", "-z", tree, cwd=top).split("\0")
    return {row.split("\t", 1)[1]: (row.split()[0], row.split()[2]) for row in rows if row}


def _merge(top, back, first, start, head, files, ours):
    """(the tree, the files that came with the change and were changed since: they stay)."""
    was, now, then = files
    wrote = set(common.git("diff-tree", "-r", "--no-renames", "--name-only", "-z", f"{first}^", first, cwd=top).split("\0")) - {"", ".gitignore"}
    # Seen from the merge the kit is as on its first day, whatever was updated or is gone already: so taking it out is no conflict.
    put = {path: was[path] for path in was if path in ours or path in wrote and path not in now}
    kept = {path: now[path] for path in now if path in was and path not in then and path not in put and now[path] != was[path]}
    put |= {path: was[path] for path in kept}
    drop = [path for path in ours if path in now and path not in was]
    sides = [common.git("commit-tree", tree, "-p", first, "-m", "x", cwd=top)
             for tree in (_tree(top, head, put, drop), f"{start}^{{tree}}")]
    done = common.run(["git", "-c", "merge.renames=false", "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", *sides], 120, cwd=top)
    tree, *odd = done.stdout.strip("\0\n").split("\0")
    if done.returncode == 1:
        common.refuse(f"changed since the kit came in, on lines that the way back changes too: {names(set(odd))}", f"for each: git checkout "
                      f"{back} -- <file>, and commit it; the later text stays in git: git show {head[:7]}:<file>; then run this again")
    if done.returncode:
        common.refuse(f"git merge-tree: {done.stderr.strip()}", "see git's message")
    return _tree(top, tree, kept, []) if kept else tree, sorted(kept)


def _tree(top, base, put, drop):
    """`base` with these files in it and without those: written in an index of its own."""
    with tempfile.TemporaryDirectory() as folder:
        def call(*args):
            done = common.run(["git", *args], 120, cwd=top, env={**os.environ, "GIT_INDEX_FILE": str(Path(folder) / "index")})
            return done.stdout.strip() if not done.returncode else common.refuse(f"git {args[0]}: {done.stderr.strip()}", "see git's message")
        call("read-tree", base)
        for at in range(0, len(drop), 100):  # Windows ends a command line at 32,767 letters
            call("update-index", "--force-remove", "--", *drop[at:at + 100])
        rows = [f"{mode},{blob},{path}" for path, (mode, blob) in put.items()]
        for at in range(0, len(rows), 100):
            call("update-index", "--add", *(word for row in rows[at:at + 100] for word in ("--cacheinfo", row)))
        return call("write-tree")


def _his(top, paths, now, new, tree):
    """Which of these files are neither as in `HEAD` nor as they will be, on disk or staged? They would be lost."""
    def differs(*call):
        return set((ask(top, "diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", *call) or "").split("\0"))
    his = differs("HEAD") & differs(tree) | differs("--cached", "HEAD") & differs("--cached", tree)
    index = set((ask(top, "ls-files", "-z") or "").split("\0"))
    for path in paths:
        if path not in index and os.path.lexists(at := top / path):  # git compares only what it follows
            blobs = look.blobs(at.read_bytes()) if at.is_file() and not at.is_symlink() else []
            if not {files[path][1] for files in (now, new) if path in files} & set(blobs):
                his.add(path)
    return his & set(paths) | set(deploy.in_the_way(top, [path for path in paths if path in new and path not in now], now))
