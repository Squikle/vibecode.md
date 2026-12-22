"""`kit deploy <project> --remove`: takes out what the kit put into a project and into this computer for it, and nothing that
someone changed since. The last step of the way back, also when git has already taken the files out."""
import contextlib
import json
import os
import shutil
from pathlib import Path

import common
from deploy import deploy, look
from deploy.look import KIT, MANIFEST, ask, hashed, names

EMPTY = (".kit/kit.json", ".kit/ci.json")  # a first deploy writes `{}`: anything else is the project's own setting
HOOK = "tools/kit/guard/main_hook.mjs"  # each hook of the kit names it; an older kit's names another file
CHAIN = ".main-chained"  # where that file keeps a hook that was there before
TEXTS = "const { TEXT } = await import(process.argv[1]); console.log(JSON.stringify(Object.values(TEXT)))"


def remove(project, dry=False):
    top = deploy.enter(project)
    if lanes := _lanes():
        common.refuse(f"batches are open: {names(lanes)}", f'in {top}, for each: {look.CALL}"{common.HERE / "kit.py"}" drop <id> '
                      '--keep-branch "going back"')
    ours, theirs = (set(), set()) if look.is_kit(top) else _sort(top, look.in_head(top))
    if odd := deploy.in_the_way(top, {*ours, KIT + "x"}, {}):
        common.refuse(f"a link or a file in place of a folder: {names(odd)}", "look where it leads, and take it out by hand")
    if odd := theirs & look.marked(top):  # it stops every command once its guard is gone
        common.refuse(f"changed by hand: {names(odd)}", "take the change back with git or remove the file, then run this again")
    if ours:
        deploy.no_merge(top)
    known, fresh = _hook_texts(top), not common.work().exists()
    if dry:
        timer, hooks = common.engine().timer_off(dry=True), _hooks(top, known, dry)
    else:
        with common.lock("deploy"), common.lock("tick"):
            timer = common.engine().timer_off()  # first: nothing of the kit starts from here on
            for path in sorted(ours, key=lambda path: (path.startswith(KIT), path == MANIFEST)):  # stubs before their guards
                (top / path).unlink(missing_ok=True)
            _tidy(top, ours)
            deploy.commit(top, ours, "Take the kit out.")
            hooks = _hooks(top, known)  # last: a guard that was just loading may have put them back
        if fresh:  # nothing was here, so the locks go too
            shutil.rmtree(common.work() / "kit/locks", ignore_errors=True)
            _rmdirs(common.work() / "kit", common.work())
    did = [*([f"{len(ours)} files"] if ours else []), *(["the timer"] if timer else []), *hooks]
    print(f"{'WOULD REMOVE' if dry else 'REMOVED'} the kit from {top}: {', '.join(did)}" if did else f"no kit in {top}")
    if theirs:
        print(f"left, not as the kit wrote it: {names(theirs)}")
    if did and not fresh:
        print("left: .work/, the records and reports of the batches, and the lines in .gitignore that hide it")
    return 0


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
    for path in {*want, MANIFEST, *look.listed(top, KIT), *marked, *EMPTY}:
        at = top / path
        if not os.path.lexists(at):
            if path in head and (path not in EMPTY or ask(top, "show", f"HEAD:{path}") == "{}") and (man or path.startswith(KIT)):  # a run was cut off before its commit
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


def _hook_texts(top):
    """The hooks as the kit writes them: the copy's own version and the one that runs here."""
    out, node = [], shutil.which("node")
    for at in {top / HOOK, common.HERE / "guard/main_hook.mjs"}:
        if node and at.is_file():
            done = common.run([node, "--input-type=module", "-e", TEXTS, at.as_uri()], 60)
            out += json.loads(done.stdout) if not done.returncode else []
    return out


def _hooks(top, known, dry=False):
    """Takes the kit's git hooks out and puts back those that were there before. One that is not as the kit wrote it is
    kept beside, under a name git does not run."""
    folder, out = Path(common.git("rev-parse", "--path-format=absolute", "--git-path", "hooks", cwd=top)), []
    for at in sorted(folder.glob("*")) if folder.is_dir() else []:
        if at.suffix or not at.is_file() or HOOK.encode() not in (data := at.read_bytes()):
            continue
        same = data.decode("utf-8", "replace") in known
        out.append(f"the git hook {at.name}" + ("" if same else f" (kept as {at.name}.kit-removed)"))
        if dry:
            continue
        at.unlink() if same else at.replace(at.with_name(at.name + ".kit-removed"))
        if (before := at.with_name(at.name + CHAIN)).exists():
            before.replace(at)
    return out