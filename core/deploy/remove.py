"""`kit deploy <project> --remove`: takes out what the kit put into a project and into this computer for it, and nothing that
someone changed since. The last step of the way back, also when git has already taken the files out."""
import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

import common
from deploy import back as way
from deploy import deploy, look, once
from deploy.back import OLDER
from deploy.look import KIT, MANIFEST, ask, has, hashed, names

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
    from deploy import older as older_kit  # it reads this file first
    if older_kit.halted(top):
        call = f'{look.CALL}"{common.HERE / "kit.py"}" move "{top}"'
        common.refuse("a `kit move` was cut off while it took the older kit out", f"to go back: {call} --undo")
    stood, tag = older_kit.stands(top) and has(top, "HEAD", JOBS), _tag(top)
    typed, back = back, back or tag and START
    if back and not typed:
        same = common.git("rev-parse", f"{tag}^{{commit}}", cwd=top) == common.git("rev-parse", "HEAD", cwd=top) and has(top, "HEAD", OLDER)
        if same and (out := common.git("diff", "--name-only", "--diff-filter=D", "HEAD", "--", *older_kit.ZONES, *older_kit.RULES, *older_kit.DOCS, cwd=top)):
            common.refuse("a `kit move` was cut off while it took the older kit out",
                          f"bring back what it took out, in {top}: git restore -- {' '.join(out.splitlines())}, then this again, if you still want to go back")
    if lanes := _lanes():
        common.refuse(f"batches are open: {names(lanes)}", f'in {top}, for each: {look.CALL}"{common.HERE / "kit.py"}" drop <id> '
                      '--keep-branch "going back"')
    ours, theirs = (set(), set()) if look.is_kit(top) else _sort(top, look.in_head(top))
    if odd := deploy.in_the_way(top, {*ours, KIT + "x"}, {}):
        common.refuse(f"a link or a file in place of a folder: {names(odd)}", "look where it leads, and take it out by hand")
    if odd := theirs & look.marked(top):  # it stops every command once its guard is gone
        common.refuse(f"changed by hand: {names(odd)}", "take the change back with git or remove the file (a .tmp is what a cut off deploy left), then run this again")
    known, timer = _known(top), common.engine().timer_off(dry=True)
    here = ours or timer or _hooks(top, known, {}, True)[0]
    out = not here and not way.record().exists() and common.git("log", "-1", "--diff-filter=A", "--format=%h", "--", MANIFEST, cwd=top)
    if back and not typed:
        miss = _older_kit(top, START, "HEAD")
        if out and (miss or way.done(top, START)):
            back = None
        elif miss:
            _which_way(miss)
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
    miss = _older_kit(top, plan["tree"] if plan else "HEAD")
    if miss and not typed and (back or here):
        if not out:
            _which_way(miss)
        plan = back = None
    head = look.in_head(top)
    stopped = MANIFEST not in head and ".gitignore" in look.extras(top, head)
    older, fresh, was = _older(top, plan["tree"] if plan else "HEAD"), not common.work().exists(), (common.work() / "kit").is_dir()
    come = bool(plan) and (OLDER in plan["paths"] or way.record().exists())
    hooks, others = _hooks(top, known, older, True, come)
    paths = ours | set(plan["paths"] if plan else ())
    hidden = [path for path in common.git("ls-files", "-oi", "--exclude-standard", "-z", "--", KIT, cwd=top).split("\0")
              if path and "__pycache__" not in path.split("/") and not re.fullmatch(look.TEMP, Path(path).name)]
    tags, stay = way.index(top), plan["new"] if plan else ()
    if odd := [path for path in paths if path not in stay and tags.get(path, "H") in "Ss"]:  # git would stop in the middle
        common.refuse(f"git was told to leave these alone (skip-worktree), and the way back takes them out: {names(odd)}",
                      "for each: git update-index --no-skip-worktree -- <file>" + ", or for all: git sparse-checkout disable" * (len(odd) > 8)
                      + "; then run this again")
    _held(top, paths)
    if not dry:
        with common.lock("deploy"), common.lock("tick"):
            timer = common.engine().timer_off()  # first: nothing of the kit starts from here on
            if plan:
                way.apply(top, back, plan)
            rest = ours - set(stay)  # an older kit may have a file of the same name
            for path in sorted(rest, key=lambda path: (path.startswith(KIT), path == MANIFEST)):  # stubs before their guards
                common._again(lambda: (top / path).unlink(missing_ok=True), path)
            _tidy(top, paths)
            deploy.commit(top, rest, "Take the kit out.")
            if stopped and paths:  # a deploy that ended before its commit
                _as_in_head(top, ".gitignore")
            hooks, others = _hooks(top, known, older, come=come)  # last: a guard that was just loading may have put them back
        if fresh:  # nothing was here, so the locks go too
            shutil.rmtree(common.work() / "kit/locks", ignore_errors=True)
            _rmdirs(common.work() / "kit", common.work())
        elif paths or timer or hooks or was:
            deploy.hide()  # the lines in .gitignore may be gone
    if on := once.back(dry):  # last: what they run is there again
        print(f"{'WOULD SWITCH' if dry else 'switched'} on again: {', '.join(on)}")
    did = [*([f"{len(paths)} files"] if paths else []), *(["the timer"] if timer else []), *hooks]
    print(f"{'WOULD REMOVE' if dry else 'REMOVED'} the kit from {top}: {', '.join(did)}" if did else f"no kit in {top}")
    if plan and plan["paths"] and plan["undone"]:
        print(f"back to {back}, undone with it: {'; '.join(plan['undone'][:8])}" + f" and {len(plan['undone']) - 8} more" * (len(plan["undone"]) > 8))
    if miss and (typed or out) and typed != "HEAD":
        why, had, many, _ = miss
        print(f"the older kit is not back: {why}" + (f"; if you took it out on purpose before the change, all is done; if not, this brings it back, its git hooks too, and undoes {many} beside the kit:\n"
              f'{look.CALL}"{common.HERE / "kit.py"}" deploy "{top}" --remove --back {had}' if had else ""))
    if ours and not typed and not tag:
        print(f"no tag {START}: what was committed before the first deploy stays in")
    if note := _hooks_out(top, plan["tree"] if plan else "HEAD", older, hooks):
        print(note)
    if come and JOBS in plan["new"] and older_kit.RECORD in plan["new"]:
        print(f'the older kit\'s timers do not come back by themselves; this sets them again: {look.CALL}"{top / JOBS}" sync --apply')
    elif stood and not did:
        print(f'the older kit is in; should its timers be missing, this sets them: {look.CALL}"{top / JOBS}" sync --apply')
    _left(top, plan["kept"] if plan else theirs, hidden, others, did and not fresh)
    if not dry:
        way.record().unlink(missing_ok=True)  # last: a run that is cut off before this still has all that to say
        _rmdirs(*[common.work() / "kit", common.work()] * fresh)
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
    lock, shares = (Path(common.git("rev-parse", "--path-format=absolute", *call, cwd=top)) for call in (["--git-path", "index.lock"], ["--git-common-dir"]))
    for _ in range(15):  # an editor asks git for a moment, again and again
        if not lock.exists():
            break
        time.sleep(0.2)
    else:
        way_past = (f'in {top}, {look.CALL}"{common.HERE / "kit.py"}" drop --lock {Path(os.path.relpath(lock, shares)).as_posix()}, and the same line again every 5 minutes until it removes the lock: it goes at the third look, 10 minutes after the first'
                    if (top / KIT / "kit.py").is_file() else f'delete "{lock.as_posix()}", if nothing has changed it in that time')
        common.refuse(f"another git command is at work in {top}, or one was cut off", "wait until it ends. If that lasts over 10 minutes, first ask "
                      "whether a commit message is open there, also in a container: without its lock that commit lands with an old index. "
                      f"If none is: {way_past}; then run this again")
    deploy.no_merge(top)
    ask_git = {"REVERT_HEAD": "revert", "CHERRY_PICK_HEAD": "cherry-pick", "sequencer": "revert", "rebase-apply": "am", "rebase-merge": "rebase"}
    for name, verb in ask_git.items():
        if Path(common.git("rev-parse", "--path-format=absolute", "--git-path", name, cwd=top)).exists():
            abort = f"$env:VIBECODE_MAIN=1; git {verb} --abort; $env:VIBECODE_MAIN=$null" if common.WIN else f"VIBECODE_MAIN=1 git {verb} --abort"
            common.refuse(f"a git {verb} is half done in {top}", f"go on: git {verb} --continue, or drop it: {abort}; then run this again")


def _held(top, paths):
    """Windows lets nobody remove a file that another program holds open: git would leave it there and go on, or stop half way."""
    end = time.monotonic() + 2  # a scan of a virus guard is over by then
    while common.WIN:
        held = []
        for path in paths:
            with contextlib.suppress(FileNotFoundError):
                try:
                    os.rename(top / path, top / path)  # asks for the same right, and changes nothing
                except PermissionError:
                    held.append(path)
        if not held:
            return
        if time.monotonic() > end:
            common.refuse(f"held open by another program: {names(held)}", "close the program that has it open (an editor, a viewer, a script "
                          "that runs), then run this again")
        paths = held
        time.sleep(0.1)


def _tag(top):
    """What the tag of the start names, or None. git ends with 0 either way: a killed one is a refusal, not a "no tag"."""
    return common.git("for-each-ref", "--format=%(objectname)", f"refs/tags/{START}", cwd=top) or None


def _as_in_head(top, path):
    if has(top, "HEAD", path):
        common.git("restore", "--source=HEAD", "--staged", "--worktree", "--", path, cwd=top)
    else:
        common.git("rm", "-q", "--cached", "--ignore-unmatch", "--", path, cwd=top)
        (top / path).unlink()


def _older_kit(top, *trees):
    """None: it is in one of these, or there was none. Else (why not, the last commit that had it, how many commits a way back
    to that undoes, its subject). No such commit where it went after the first deploy: this kit is in it."""
    if any(has(top, tree, OLDER) for tree in trees):
        return
    gone = common.git("log", "-1", "-s", "--first-parent", "--diff-merges=first-parent", "--diff-filter=D", "--format=%h", "--", OLDER, cwd=top)
    if not gone:
        return
    tag, had, name, many = _tag(top) and common.git("log", "-1", "--format=%h (%s)", f"refs/tags/{START}", cwd=top), None, "", ""
    if not has(top, f"{gone}^", MANIFEST):
        had, name = common.git("log", "-1", "--format=%h%x09%s", f"{gone}^", cwd=top).split("\t", 1)
        first = way.first_deploy(top, had, "HEAD")
        n = common.git("rev-list", "--count", f"{had}..{first}^" if first else f"{had}..HEAD", cwd=top)
        many = f"{n} commit{'s' * (n != '1')}"
    why = (f"no tag {START} says where to go back to" if not tag else f"{gone} took it out, after the tag {START}"
           if has(top, f"refs/tags/{START}", OLDER) else f"the tag {START} stands on {tag}, where it was gone already")
    return why, had, many, name


def _which_way(miss):
    """Refused: `REMOVED` would sound as if all were as before."""
    (why, had, many, name), tagged = miss, not miss[0].startswith("no tag")
    # The tag may be right all the same: that kit may have gone long before the change, or by a later commit.
    ways = [f"--back {START}, if you set the tag before the change"] * tagged
    if had:
        ways += [f"--back {had}, the last commit that had it ({name}): that undoes {many} beside the kit"
                 + ", and is right if the change began there" * (not tagged)]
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
    if done and done.returncode:  # as if no hook were the kit's: it would stay behind without a word
        common.refuse(f"node ended with {done.returncode}: {done.stderr.strip()[-300:]}", "run this again; if it stays so, repair node first")
    return json.loads(done.stdout) if done else []


def _known(top):
    """{name: its texts}: the git hooks as any version of the kit wrote them that was ever committed here, or that runs now."""
    out, sources = {}, [at.read_bytes().decode("utf-8") for at in (top / HOOK, common.HERE / "guard/main_hook.mjs") if at.is_file()]
    for sha in common.git("log", "-n", "30", "--diff-filter=AM", "--format=%H", "HEAD", "--", HOOK, cwd=top).split():
        sources += [common.git("show", f"{sha}:{HOOK}", cwd=top) + "\n"]
    for texts in _texts(*dict.fromkeys(sources)):
        for name, text in texts.items():
            out.setdefault(name, set()).add(text)
    return out


def _older(top, tree):
    """{name: text} of the git hooks of the older kit, if the project has it again."""
    return next(iter(_texts(common.git("show", f"{tree}:{OLDER}", cwd=top))), {}) if has(top, tree, OLDER) else {}


def _hooks(top, known, older, dry=False, come=False):
    """(what is done, what is not the kit's). Only a hook whose text the kit wrote is taken out, and the one before it comes
    back in its place in one step: `main` is never without the hook it had. Lines added below the kit's are kept beside.
    `come`: the older kit comes back with this run, and its hooks with it, also when this kit's are out already."""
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
            before = _new(at, older[at.name])
        if before.exists():
            common._again(lambda: os.replace(before, at), at)
        else:
            common._again(at.unlink, at)
    come = older if come and not out and common_dir in folder.parents else {}
    for name, text in sorted(come.items()):
        at, his = folder / name, folder / (name + CHAIN)
        now = at.read_bytes() if at.exists() else None
        if now == text.encode("utf-8") or now is not None and his.exists() and his.read_bytes() != now:  # no room for his own
            continue
        out.append(f"the older kit's git hook {name} is back")
        if not dry:
            folder.mkdir(exist_ok=True)
            if now is not None:  # it calls his own itself
                shutil.copy2(at, his)
            common._again(lambda: os.replace(_new(at, text), at), at)
    for name in sorted({*known} - {*come}) if common_dir in folder.parents else []:
        at = folder / name
        if not at.exists() and (before := at.with_name(name + CHAIN)).exists():  # an older removal was cut off here
            out.append(f"the git hook {name} from before the kit, which was switched off, is back")
            if not dry:
                common._again(lambda: os.replace(before, at), at)
    return out, others


def _hooks_out(top, tree, older, did):
    """What to say when the older kit is in the project at the end and a git hook of it is not."""
    if not has(top, tree, OLDER):
        return None
    if not shutil.which("node"):
        return "the older kit's git hooks were not looked at: no node on the path"
    folder, said = Path(common.git("rev-parse", "--path-format=absolute", "--git-path", "hooks", cwd=top)), " ".join(did) + " "
    out = [name for name, text in sorted(older.items()) if f"git hook {name} " not in said
           and not ((at := folder / name).is_file() and at.read_bytes().startswith(text.encode("utf-8")))]
    return f"not back: the older kit's git hook {', '.join(out)}; node {OLDER} install shows why" if out else None


def _new(at, text):
    new = at.with_name(at.name + ".kit-new")
    new.write_bytes(text.encode("utf-8"))
    new.chmod(0o755)
    return new


def _free(at):
    """A name beside it that git does not run, and that holds nothing else."""
    names_ = (at.with_name(f"{at.name}.kit-removed{f'-{n}' if n > 1 else ''}") for n in range(1, 1000))
    return next(name for name in names_ if not os.path.lexists(name) or name.is_file() and name.read_bytes() == at.read_bytes())
