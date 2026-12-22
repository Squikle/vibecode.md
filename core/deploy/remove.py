"""`kit deploy <project> --remove`: takes out what the kit put into a project and into this computer for it, and nothing that
someone changed since. The last step of the way back, also when git has already taken the files out."""
import contextlib
import io
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

import common
from deploy import back as way
from deploy import deploy, look
from deploy.back import OLDER
from deploy.look import KIT, MANIFEST, ask, hashed, names

EMPTY = (".kit/kit.json", ".kit/ci.json")  # a first deploy writes `{}`: anything else is the project's own setting
HOOK = "tools/kit/guard/main_hook.mjs"  # it says how the kit's git hooks read, in `TEXT`
START = "before-core"  # the tag on the last commit before the change to this kit
JOBS = "tools/jobs/jobs.py"  # the older kit's command for its timers
CHAIN = ".main-chained"  # where both keep a hook that was there before
TEXTS = """const out = []
for (const file of process.argv.slice(1)) {
  try { out.push((await import(file)).TEXT ?? {}) } catch { out.push({}) }
}
console.log(JSON.stringify(out))"""


def remove(project, back=None, dry=False):
    top = deploy.enter(project)
    _idle(top)
    typed, back = back, back or ask(top, "rev-parse", "-q", "--verify", f"refs/tags/{START}") and START
    if back and not typed:
        _older_kit_is_back(top, START, "HEAD")
        same = ask(top, "rev-parse", f"{START}^{{commit}}") == ask(top, "rev-parse", "HEAD") and ask(top, "cat-file", "-e", f"HEAD:{OLDER}") is not None
        if same and ask(top, "diff", "--name-only", "--diff-filter=D", "HEAD", "--", "tools/work", "tools/ci"):
            common.refuse("a `kit move` was cut off while it took the older kit out",
                          f'let it end, {look.CALL}"{common.HERE / "kit.py"}" move "{top}"; then this again, if you still want to go back')
    if lanes := _lanes():
        common.refuse(f"batches are open: {names(lanes)}", f'in {top}, for each: {look.CALL}"{common.HERE / "kit.py"}" drop <id> '
                      '--keep-branch "going back"')
    ours, theirs = (set(), set()) if look.is_kit(top) else _sort(top, look.in_head(top))
    if odd := deploy.in_the_way(top, {*ours, KIT + "x"}, {}):
        common.refuse(f"a link or a file in place of a folder: {names(odd)}", "look where it leads, and take it out by hand")
    if odd := theirs & look.marked(top):  # it stops every command once its guard is gone
        common.refuse(f"changed by hand: {names(odd)}", "take the change back with git or remove the file, then run this again")
    if back and not typed and ours and way.moved(top, back):  # `kit move` stopped, or was cut off, while the kit came in
        if dry:
            print(f"WOULD REMOVE from {top} what an unfinished `kit move` left, then go back to {back}")
            return 0
        with contextlib.redirect_stdout(io.StringIO()):
            remove(top, "HEAD")
        ours, theirs = _sort(top, look.in_head(top))
    if ours or back:
        common.git("var", "GIT_COMMITTER_IDENT", cwd=top)  # refused with git's own words: it can commit nothing here
    plan = way.plan(top, back, ours, theirs) if back else None
    known, older, fresh = _known(top), _older(top, plan["tree"] if plan else "HEAD"), not common.work().exists()
    timer, (hooks, others) = common.engine().timer_off(dry=True), _hooks(top, known, older, True)
    if not typed and (back or ours or timer or hooks):
        _older_kit_is_back(top, plan["tree"] if plan else "HEAD")
    paths = ours | set(plan["paths"] if plan else ())
    hidden = [path for path in (ask(top, "ls-files", "-oi", "--exclude-standard", "-z", "--", KIT) or "").split("\0")
              if path and "__pycache__" not in path.split("/") and not re.fullmatch(look.TEMP, Path(path).name)]
    tags, stay = way.index(top), plan["new"] if plan else ()
    if odd := [path for path in paths if path not in stay and tags.get(path, "H") in "Ss"]:  # git would stop in the middle
        common.refuse(f"git was told to leave these alone (skip-worktree), and the way back takes them out: {names(odd)}",
                      "for each: git update-index --no-skip-worktree -- <file>; then run this again")
    if not dry:
        with common.lock("deploy"), common.lock("tick"):
            timer = common.engine().timer_off()  # first: nothing of the kit starts from here on
            if plan:
                way.apply(top, back, plan)
            rest = ours - set(stay)  # an older kit may have a file of the same name
            for path in sorted(rest, key=lambda path: (path.startswith(KIT), path == MANIFEST)):  # stubs before their guards
                (top / path).unlink(missing_ok=True)
            _tidy(top, paths)
            deploy.commit(top, rest, "Take the kit out.")
            hooks, others = _hooks(top, known, older)  # last: a guard that was just loading may have put them back
        if fresh:  # nothing was here, so the locks go too
            shutil.rmtree(common.work() / "kit/locks", ignore_errors=True)
            _rmdirs(common.work() / "kit", common.work())
        elif paths or timer or hooks:
            deploy.hide()  # the lines in .gitignore may be gone
    did = [*([f"{len(paths)} files"] if paths else []), *(["the timer"] if timer else []), *hooks]
    print(f"{'WOULD REMOVE' if dry else 'REMOVED'} the kit from {top}: {', '.join(did)}" if did else f"no kit in {top}")
    if plan and plan["paths"] and plan["undone"]:
        print(f"back to {back}, undone with it: {'; '.join(plan['undone'][:8])}" + f" and {len(plan['undone']) - 8} more" * (len(plan["undone"]) > 8))
    if plan and JOBS in plan["paths"] and JOBS in plan["new"]:
        print(f'the older kit\'s timers do not come back by themselves; this sets them again: {look.CALL}"{top / JOBS}" sync --apply')
    _left(top, plan["kept"] if plan else theirs, hidden, others, did and not fresh)
    return 0


def _left(top, theirs, hidden, others, work):
    """Only what does stand there."""
    if theirs:
        print(f"left, not as the kit wrote it: {names(theirs)}")
    if hidden:
        print(f"left, git ignores them: {names(hidden)}")
    if others:
        print(f"left, not the kit's text though the kit's file is named in it: {', '.join(others)}")
    if work:
        print("left: .work/, the records and reports of the batches; git does not show it")
        said = common.git("worktree", "list", "--porcelain", cwd=top)
        if trees := {str(Path(x).resolve()) for x in re.findall(r"^worktree (.+)$", said, re.M)} - {str(top), str(common.main_tree())}:
            print(f"left, other worktrees, not looked into: {names(trees)}")


def _idle(top):
    """A git command that stopped half way: what it still has to do would be lost, or come on top of this."""
    deploy.no_merge(top)
    ask_git = {"REVERT_HEAD": "revert", "CHERRY_PICK_HEAD": "cherry-pick", "sequencer": "revert", "rebase-apply": "am", "rebase-merge": "rebase"}
    for name, verb in ask_git.items():
        if Path(common.git("rev-parse", "--path-format=absolute", "--git-path", name, cwd=top)).exists():
            abort = f"$env:VIBECODE_MAIN=1; git {verb} --abort; $env:VIBECODE_MAIN=$null" if common.WIN else f"VIBECODE_MAIN=1 git {verb} --abort"
            common.refuse(f"a git {verb} is half done in {top}", f"go on: git {verb} --continue, or drop it: {abort}; then run this again")


def _older_kit_is_back(top, *trees):
    """Is it in one of these, or was there none? Else refused: `REMOVED` would sound as if all were as before."""
    if any(ask(top, "cat-file", "-e", f"{tree}:{OLDER}") is not None for tree in trees):
        return
    gone = ask(top, "log", "-1", "-s", "--first-parent", "--diff-merges=first-parent", "--diff-filter=D", "--format=%h", "--", OLDER)
    if not gone:
        return
    tag, ways = ask(top, "log", "-1", "--format=%h (%s)", f"refs/tags/{START}"), []
    if tag:  # it may be right all the same: that kit may have gone long before the change, or by a later commit
        ways += [f"--back {START}, if you set the tag before the change"]
    if ask(top, "cat-file", "-e", f"{gone}^:{MANIFEST}") is None:
        had, name = ask(top, "log", "-1", "--format=%h%x09%s", f"{gone}^").split("\t", 1)
        first = way.first_deploy(top, had, "HEAD")
        n = ask(top, "rev-list", "--count", f"{had}..{first}^" if first else f"{had}..HEAD")
        ways += [f"--back {had}, the last commit that had it ({name}): that undoes {n} commit{'s' * (n != '1')} beside the kit"
                 + ", and is right if the change began there" * (not tag)]
    why = (f"no tag {START} says where to go back to" if not tag else f"{gone} took it out, after the tag {START}"
           if ask(top, "cat-file", "-e", f"{START}:{OLDER}") is not None else f"the tag {START} stands on {tag}, where it was gone already")
    common.refuse(f"an older kit was here before, and {why}", f"the same command with {'; or '.join([*ways, '--back HEAD, to go on without any kit'])}")


def _lanes():
    out = []
    for path in common.work().glob("*/batch.json"):
        with contextlib.suppress(common.Refused):  # a damaged record names no lane
            tree = (common.read(path) or {}).get("tree")
            out += [path.parent.name] if tree and Path(tree).is_dir() else []
    return out


def _sort(top, head):
    """(the files the kit wrote, which stand there or are still committed; those that changed since)."""
    man, kit, agents = look.on_disk(top) or look.committed(top), look._kit(), common.engine().OWN["generated"][0]
    if kit and (not man or ask(kit, "cat-file", "-e", man["from"] + "^{commit}") is not None):
        files = look.texts(kit, man["from"]) if man else look.source(None)[3]
    else:  # the kit's folder is not known here: what is committed and fits the manifest speaks for itself
        there = look.texts(top, "HEAD", KIT) if look.committed(top) else {}
        files = {path: text for path, text in there.items() if man["files"].get(path) == hashed(text)}
    want = {**{KIT + path: text for path, text in files.items()}, **look.stubs(files, files.get("deploy/stub.js"))}
    marked = look.marked(top)
    if "roles/roles.json" in files:
        roles = deploy._roles(files)
        marked |= {at.relative_to(top).as_posix() for at in (top / agents).glob("*") if at.stem in roles} - set(
            common.engine().foreign_agents(roles))
        with contextlib.suppress(common.Refused), look.trial(top, files) as tree:  # else each agent file counts as changed
            want.update(look.agents(tree))
    ours, theirs = set(), set()
    for path in {*want, MANIFEST, *look.listed(top, KIT), *marked, *(EMPTY if man else ())}:
        at = top / path
        if not os.path.lexists(at):
            if path in head and (path not in EMPTY or ask(top, "show", f"HEAD:{path}") == "{}") and (
                    man or path.startswith(KIT)):  # a run was cut off before its commit
                ours.add(path)
        elif path in EMPTY:
            (ours if at.is_file() and common.read(at) == {} else theirs).add(path)
        elif at.is_file() and not at.is_symlink() and (
                hashed(at.read_bytes()) == hashed(want.get(path, "\0")) or path == MANIFEST and man
                or path.startswith(KIT) and kit and look.fine(top, path, kit, None, None)):
            ours.add(path)
        elif path in marked or path.startswith(KIT):  # else it is his own, or the older kit's, under the same name
            theirs.add(path)
    return ours, theirs


def _tidy(top, paths):
    """What Python left beside the copy, and the folders that are empty now."""
    for at in [*(top / KIT).rglob("__pycache__")]:
        if at.is_dir() and at.resolve() == at:
            shutil.rmtree(at, ignore_errors=True)
    inner = [at for at in (top / KIT).rglob("*") if at.is_dir()]
    folders = {*inner, top / KIT, *(folder for path in {*paths, KIT + "x"} for folder in (top / path).parents)}
    _rmdirs(*sorted((at for at in folders if top in at.parents), key=lambda at: -len(at.parts)))


def _rmdirs(*folders):
    for folder in folders:
        with contextlib.suppress(OSError):  # not empty, or gone
            folder.rmdir()


def _texts(*sources):
    """The `TEXT` of each version of the file that writes the git hooks."""
    node = shutil.which("node")
    with tempfile.TemporaryDirectory() as folder:
        files = [Path(folder) / f"{n}.mjs" for n in range(len(sources))]
        for file, text in zip(files, sources):
            file.write_bytes(text.encode("utf-8"))
        done = common.run([node, "--input-type=module", "-e", TEXTS, *(file.as_uri() for file in files)], 60) if node and files else None
    return json.loads(done.stdout) if done and not done.returncode else []


def _known(top):
    """{name: its texts}: the git hooks as any version of the kit wrote them that was ever committed here, or that runs now."""
    out, sources = {}, [at.read_bytes().decode("utf-8") for at in (top / HOOK, common.HERE / "guard/main_hook.mjs") if at.is_file()]
    for sha in (ask(top, "log", "-n", "30", "--diff-filter=AM", "--format=%H", "HEAD", "--", HOOK) or "").split():
        sources += [common.git("show", f"{sha}:{HOOK}", cwd=top) + "\n"]
    for texts in _texts(*dict.fromkeys(sources)):
        for name, text in texts.items():
            out.setdefault(name, set()).add(text)
    return out


def _older(top, tree):
    """{name: text} of the git hooks of the older kit, if the project has it again."""
    return next(iter(_texts(text)), {}) if (text := ask(top, "show", f"{tree}:{OLDER}")) else {}


def _hooks(top, known, older, dry=False):
    """(what is done, what is not the kit's). Only a hook whose text the kit wrote is taken out, and the one before it comes
    back in its place in one step: `main` is never without the hook it had. Lines added below the kit's are kept beside."""
    folder, common_dir = (Path(common.git("rev-parse", "--path-format=absolute", *call, cwd=top)).resolve() for call in (
        ["--git-path", "hooks"], ["--git-common-dir"]))
    out, others = [], []
    for at in sorted(folder.glob("*")) if folder.is_dir() else []:
        if at.suffix or not at.is_file():
            continue
        text = at.read_bytes().decode("utf-8", "replace")
        added = text not in known.get(at.name, ()) and text.startswith(tuple(known.get(at.name, ())))
        if common_dir not in folder.parents or not added and text not in known.get(at.name, ()):  # his own, or his folder
            others += [str(at.relative_to(top) if top in at.parents else at)] if HOOK in text else []
            continue
        aside = _free(at) if added else None
        out.append(f"the git hook {at.name}" + (f" (kept as {aside.name})" if added else ""))
        if dry:
            continue
        if added:
            shutil.copy2(at, aside)
        before = at.with_name(at.name + CHAIN)
        if at.name in older:  # it calls the chained one itself
            before = at.with_name(at.name + ".kit-new")
            before.write_bytes(older[at.name].encode("utf-8"))
            before.chmod(0o755)
        if before.exists():
            common._again(lambda: os.replace(before, at), at)
        else:
            common._again(at.unlink, at)
    for name in sorted(known) if common_dir in folder.parents else []:
        at = folder / name
        if not at.exists() and (before := at.with_name(name + CHAIN)).exists():  # an older removal was cut off here
            out.append(f"the git hook {name} from before the kit, which was switched off, is back")
            if not dry:
                common._again(lambda: os.replace(before, at), at)
    return out, others


def _free(at):
    """A name beside it that git does not run, and that holds nothing else."""
    names_ = (at.with_name(f"{at.name}.kit-removed{f'-{n}' if n > 1 else ''}") for n in range(1, 1000))
    return next(name for name in names_ if not os.path.lexists(name) or name.is_file() and name.read_bytes() == at.read_bytes())
