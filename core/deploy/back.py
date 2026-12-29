"""`kit deploy <project> --remove`, where a start is marked: the commits between it and the first deploy are undone together with
the kit, as one merge. git works it out before a byte is written: it fits as a whole, or nothing changes."""
import os
import tempfile
from pathlib import Path

import common
from deploy import deploy, look
from deploy.look import MANIFEST, ask, has, names

OLDER = "tools/work/main_hook.mjs"  # the kit before this one had it: it wrote the git hooks on `main`
OUT = "Take the kit out, back to "
MOVED = "Take the older kit out, and carry over what this project made of it."  # the commit of `kit move` before its deploy


def plan(top, back, ours, theirs):
    """What to do: {"head", "start", "tree", "paths", "new": the files of `tree`, "undone", "kept"}. None: there is
    nothing to undo beside the kit."""
    head = common.git("rev-parse", "HEAD", cwd=top)
    start = ask(top, "rev-parse", "-q", "--verify", f"{back}^{{commit}}")
    if not start or ask(top, "merge-base", "--is-ancestor", start, head) is None:
        common.refuse(f"{back} is no commit behind main", "--back <the last commit before the change to the kit>; --back HEAD "
                      "takes out the kit alone", 2)
    if start == head:
        return None
    now, then = _files(top, head), _files(top, start)
    deployed = first_deploy(top, start, head)
    first = deployed or moved(top, start)
    if not first:
        return _never_deployed(top, back, start, head, now, then)
    was = _files(top, first)
    said = common.read(record())
    if said and (said["head"], said["start"]) == (head, start) and ask(top, "cat-file", "-e", said["tree"]) is not None:
        tree, kept = said["tree"], said["kept"]  # a run was cut off before its commit: the same again
    else:
        tree, kept = _merge(top, back, first, start, head, (was, now, then), ours)
    new = _files(top, tree)
    paths = [path for path in {*now, *new} if now.get(path) != new.get(path)]
    _no_open_edits(top, paths, now, new, tree)
    undone = common.git("log", "--reverse", "--format=%h %s", f"{start}..{first}{'^' if deployed else ''}", cwd=top).splitlines()
    return {"head": head, "start": start, "tree": tree, "paths": paths, "new": new, "undone": undone,
            "kept": {*kept, *(path for path in theirs if path not in now or path in new and new[path] != then.get(path))}}


def apply(top, back, plan):
    """The files, then the commit: a run that is cut off between finds its plan again."""
    common.write(record(), {key: sorted(plan[key]) if key == "kept" else plan[key] for key in ("head", "start", "tree", "kept")})
    undone = "\n".join(["", "Undone with it:", *plan["undone"]]) if plan["undone"] else ""
    lay(top, plan, f"{OUT}{back}.\n{undone}", "kit deploy --remove --back")


def lay(top, plan, text, why):
    """The files of `plan["tree"]`, then the commit, if it has a `text`."""
    there = index(top)
    for path in plan["paths"]:
        if path not in there and path not in plan["new"]:  # git restore would not know it
            (top / path).unlink(missing_ok=True)
    if some := [path for path in plan["paths"] if path in there or path in plan["new"]]:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "paths").write_bytes("\0".join(some).encode())
            common.git("--literal-pathspecs", "restore", f"--source={plan['tree']}", "--staged", "--worktree",
                       f"--pathspec-from-file={Path(folder) / 'paths'}", "--pathspec-file-nul", cwd=top)
    if plan["paths"] and text:
        commit = common.git("commit-tree", plan["tree"], "-p", plan["head"], "-m", text, cwd=top)
        common.git("update-ref", "-m", why, "HEAD", commit, plan["head"], cwd=top)


def done(top, start):
    """This kit is out. Is there nothing to go back to, as it was in at the start, or has a way back brought the project here,
    with the older kit still where that left it? Its commit says so."""
    if has(top, start, MANIFEST):
        return True
    sha, _, subject = common.git("log", "-1", f"--grep=^{OUT}", "--format=%H %s", f"{start}..HEAD", cwd=top).partition(" ")
    was, now = (sha and has(top, tree, OLDER) for tree in (sha, "HEAD"))
    return subject.startswith(OUT) and (now or not was)


def first_deploy(top, start, head):
    """The oldest commit between the two that put the kit in, or None."""
    return next(iter(common.git("log", "--topo-order", "--reverse", "--diff-filter=A", "--format=%H", f"{start}..{head}", "--", MANIFEST,
                                cwd=top).split()), None)


def index(top):
    """{path: its tag} of the files git follows. A small letter: assume-unchanged. S: skip-worktree."""
    return {row[2:]: row[0] for row in common.git("ls-files", "-v", "-z", cwd=top).split("\0") if row}


def _never_deployed(top, back, start, head, now, then):
    """The change before the kit is in, and the kit is not: no commit of a deploy says where that change ends. So git's own
    command, for him to give, once nothing is in its way: it would stop half way."""
    if MANIFEST in then:
        common.refuse(f"no commit after {back} put the kit in, it was there before", "--back <an earlier commit>; --back HEAD takes out "
                      "the kit alone")
    if now == then or OLDER in then and OLDER in now:
        return  # it is undone already
    _no_open_edits(top, [path for path in {*now, *then} if now.get(path) != then.get(path)], now, then, start)
    if held := common.git("diff", "--cached", "--no-renames", "--name-only", "-z", "HEAD", cwd=top).strip("\0"):
        common.refuse(f"staged, and git revert does not start then: {names(held.split(chr(0)))}", "the owner asks for it in their own `build` chat: git restore --staged -- <file> (it keeps the text); then run this again")
    said, own, merged = [], False, False
    for row in common.git("log", "--first-parent", "--reverse", "--format=%h%x09%p%x09%at %ct%x09%s", f"{start}..{head}", cwd=top).splitlines():
        sha, parents, times, subject = row.split("\t", 3)
        files = common.git("diff", "--no-renames", "--name-only", f"{sha}^", sha, cwd=top).splitlines()
        # `git am` keeps the time of the patch, `git commit` gives one time to both.
        his = len(set(times.split())) == 1 and not any(path.startswith((".kit/", OLDER)) for path in files)
        said.append(f"{sha} {subject}" + " (the owner's own, by its files and its time)" * his)
        own, merged = own or his, merged or " " in parents
    common.refuse(f"no commit after {back} put the kit in; there is only the change before it: {'; '.join(said)}",
                  f"the owner asks for it in their own `build` chat: git revert --no-edit {'-m 1 --first-parent ' * merged}{back}..HEAD undoes all of these"
                  + f", and git cherry-pick {'-m 1 ' * merged}<commit> brings one of the owner's own back" * own
                  + "; then, and also when that is done already, the same command with --back HEAD: it takes out what a deploy left")


def record():
    """It stands there from the first file to the last hook: a run that finds it finishes that one."""
    return common.work() / "kit/back.json"


def _files(top, tree):
    """{path: (mode, blob)} of a commit or a tree."""
    rows = common.git("ls-tree", "-r", "-z", tree, cwd=top).split("\0")
    return {row.split("\t", 1)[1]: (row.split()[0], row.split()[2]) for row in rows if row}


def moved(top, start):
    """The commit of `kit move` right after `start`, when no kit came in after it: that run was cut off, or its deploy refused."""
    if has(top, "HEAD", MANIFEST):
        return None
    rows = common.git("log", "--format=%H %P%x09%s", f"{start}..HEAD", cwd=top).splitlines()
    at = common.git("rev-parse", f"{start}^{{commit}}", cwd=top)
    return next((row.split()[0] for row in rows if row.partition(" ")[2] == f"{at}\t{MOVED}"), None)


def between(top, start):
    """Did `kit move` take the older kit out, and its deploy is still to come? What went with that commit is gone. After a way back, or
    a revert, it is there again: then a move starts anew."""
    first = moved(top, start)
    gone = common.git("diff", "--no-renames", "--diff-filter=D", "--name-only", "-z", f"{first}^", first, cwd=top) if first else ""
    return bool({*gone.split("\0")} - {"", *_files(top, "HEAD")})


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
    # A file that is moved is followed. A folder is not: git would take tools/kit/guard/ for the renamed tools/work/.
    follow = ["-c", "merge.renames=true", "-c", "merge.directoryRenames=false"]
    done = common.run(["git", *follow, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", *sides],
                      120, cwd=top)
    tree, *odd = done.stdout.strip("\0\n").split("\0")
    if done.returncode == 1:
        new = {path for path in odd if path not in then}
        fix = [f"for each: git checkout {back} -- <file>, and commit it; the later text stays in git: git show {head[:7]}:<file>"] if set(odd) - new else []
        if new:  # git checkout would not know them
            said = common.git("diff", "-M", "--diff-filter=R", "--name-status", "-z", first, head, cwd=top).strip("\0").split("\0")
            pairs = [(at, to) for at, to in zip(said[1::3], said[2::3]) if to in new]
            folders = dict.fromkeys(x.as_posix() for at, _ in pairs for x in reversed(Path(at).parents) if not (top / x).exists())
            # One by one: `mkdir` of sh makes no parents, and that of PowerShell knows no `-p` for sure.
            moves = [f'mkdir "{folder}"' for folder in folders] + [f'git mv "{to}" "{at}"' for at, to in pairs]
            fix += [f"{'but ' * bool(fix)}{names(new)}, which {back} has not: move it back or remove it, and commit that"
                    + f": {'; '.join(moves)}" * bool(moves)]
        common.refuse(f"changed since the kit came in, on lines that the way back changes too: {names(set(odd))}",
                      "; ".join(["the owner does this in a terminal, for what was changed in these files later goes out of them", *fix, "then run this again"]))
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


def _no_open_edits(top, paths, now, new, tree, what="the way back"):
    """Refuses when one of these files is neither as in `HEAD` nor as it will be, on disk or staged: it would be lost."""
    def differs(*call):
        # `common.git` refuses when git fails: a killed one must not read as "no edits"
        return set(common.git("diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", *call, cwd=top).split("\0"))
    his = differs("HEAD") & differs(tree) | differs("--cached", "HEAD") & differs("--cached", tree)
    tags = index(top)
    marked = {path for path, tag in tags.items() if tag.islower() or tag == "S"}
    for path in paths:
        if (path not in tags or path in marked) and os.path.lexists(at := top / path):  # git compares only what it follows
            known = {files[path][1] for files in (now, new) if path in files}
            if at.is_symlink() or not at.is_file() or not known & {*look.blobs(at.read_bytes()), ask(top, "hash-object", "--", path)}:
                his.add(path)
    his = his & set(paths) | set(deploy.in_the_way(top, [path for path in paths if path in new and path not in now], now))
    if his:
        calls = [f"git update-index {flag} -- <file>" for flag, on in (
            ("--no-skip-worktree", any(tags[path] in "Ss" for path in his & marked)),
            ("--no-assume-unchanged", any(tags[path].islower() for path in his & marked))) if on]
        common.refuse(f"open edits in files that {what} changes: {names(his)}", (
            f"git was told not to show {names(his & marked)}: ask the owner first, then {'; '.join(calls)}; then " if calls else "") + "whoever made them commits them, or the owner asks in their own `build` chat to put them aside with git stash push -- <file> and, once this has gone through, to bring them back with git stash pop (does it say CONFLICT, the edit stays in the stash until it "
            "fits); then run this again")
