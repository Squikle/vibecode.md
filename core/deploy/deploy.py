"""One copy of the kit in a project, always made from a commit of the kit. It lies with all else of ours in the hidden folder
`.vibecode`, a repository of its own that the project's git does not see. The first deploy commits it on `main` there; each later
one is a batch, so the gate tries it and the tick merges it. What a cut-off run left, the next one
finishes: it looks at what is committed and at what lies on disk (`look.py`), never at what it did itself."""
import contextlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import common
from deploy import look
from deploy.look import KIT, MANIFEST, TEMP, ask, hashed, names

HOOKS = ("pre-commit", "commit-msg")  # of git: these can refuse a commit, and `--no-verify` goes by them
HARD = ("git-guard", "outside", "key-wall")  # no shell command is safe without them
LOAD = """import { pathToFileURL } from "node:url"
const say = console.log
console.log = console.error
// In place of what the coding tool hands a guard: it has every name, and each can be called, awaited and read through.
const get = (_, key) => (key === "then" ? undefined : key === Symbol.toPrimitive ? () => "" : any)
const any = new Proxy(function () {}, { get, apply: () => any })
for (const name of process.argv.slice(2)) try {
  const guard = (await import(pathToFileURL(`${process.argv[1]}/${name}.js`))).default
  if (guard?.id !== name || typeof guard.setup !== "function") throw new Error("it exports no guard of that name")
  await guard.setup(any)
  say(`tried ${name}`)
} catch (e) { say(`guard ${name}: ${e?.message ?? e}`) }
process.exit()"""


def deploy(project, where=None, dry=False, past=(), words=None):
    """`past`: the git hooks that the owner lets the kit's own commit by. `words`: theirs, for a kit that is not known to be ours."""
    where = str(Path(where).resolve()) if where and Path(where).is_dir() else where
    top = enter(project)
    if look.is_kit(top):
        where = look.released(top, where)
    ours = look.own_kit(where)  # before git looks into that folder
    if not ours:
        _asked(where, words)
    kit, sha, version, files = look.source(where)
    if ours and where and not ask(kit, "for-each-ref", "--count=1", "--contains", sha, "--format=%(refname)", "refs/heads", "refs/remotes", "refs/tags"):
        _asked(where, words)
    with contextlib.ExitStack() as after:
        return _deploy(_ours(top, dry, after), kit, sha, version, files, dry, past, where)


def _asked(where, words):
    """A copy of the kit runs at once, its guards already in a dry run. From a folder that is not our kit's clone, or from a commit that no
    branch or tag there holds, it may be a stranger's: that is the owner's to say."""
    from roles import owner
    print(f"OWNER deploy --from {where}{owner._whole(owner._said(words) if words else owner._typed())}", flush=True)


def _deploy(top, kit, sha, version, files, dry, past, where):
    manifest = {"version": version, "from": sha, "files": {path: hashed(text) for path, text in files.items()}}
    old, was, new, gone, late = _todo(top, kit, manifest, files)
    if new:
        if old:
            _after(kit, old, sha, version, where)
        tools_there(top, files)
        if old and ask(top, "diff", "--quiet", "HEAD", "--", ".kit/kit.json") is None:
            common.refuse(".kit/kit.json has changes that nobody committed, and the kit's lane would not have them", "ask the owner whether to keep that change. Yes: they commit it. No: the coordinator there runs kit settings back, which keeps a copy; if the kit there has no such command, the owner puts the file back. Then run this again")
        models_there(files, common.settings())
        if old and KIT + "branch/cli.py" not in was:
            common.refuse(f"the kit {old['version']} there has no `kit start`, which a later deploy needs",
                          f"kit deploy {top} --remove, then kit deploy {top}")
    if new or gone or late:
        common.git("var", "GIT_COMMITTER_IDENT", cwd=top)  # refused with git's own words: it can commit nothing here
    if dry:
        if gone:
            print(f"would put back from HEAD, and look at the rest only then: {names(gone)}")
        print(f"WOULD DEPLOY {version} to {top}: {len(files)} files" if new or gone or late else f"KIT {version} in sync")
        return 0
    with common.lock("deploy"):
        common.write(common.work() / "kit/source.json", {"path": str(kit)})
        _sweep(top)
        old, was, new, gone, late = _todo(top, kit, manifest, files)  # another run may have come first
        back = bool(gone)
        while gone:  # the agent files can be looked at only once the copy is whole
            common.git("-c", "core.autocrlf=false", "checkout", "HEAD", "--", *gone, cwd=top)
            print(f"kit: put back from HEAD: {names(gone)}", file=sys.stderr)
            old, was, new, gone, late = _todo(top, kit, manifest, files)
        if old and late:
            commit(top, late, f"Finish the kit {old['version']}: what a run that was cut off left.", past)
        batch = _batch(kit, manifest, old, files, was) if old and new else "" if old else _first(top, manifest, files, past)
    print(f"DEPLOYED {version} to {top}: {len(files)} files{batch}" if new or back or late else f"KIT {version} in sync")
    _rules_off(top)
    if new:
        _left_out(top)
        if "branch/backup.py" in files and KIT + "branch/backup.py" not in was:  # the first kit here that copies them, a new one or an update
            print(f"NEW, tell the owner: their plans, lessons and records are copied every 30 minutes to {common.notes()}, on this computer alone. If they want no copy: kit owner set backup no --words \"<their words>\"")
        if not old:
            _earlier(top)
    return 1 if look.unguarded() else 0


def enter(project):
    top = look.enter(project)
    if top != common.main_checkout():
        common.refuse(f"{top} is a lane", f"name {common.main_checkout()}", 2)
    return top


def _ours(top, dry, after):
    """The hidden folder, made when it is not there yet; for a dry run one in a scratch folder, for its checks."""
    if dry and not look.hidden(top):
        box = Path(after.enter_context(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))).resolve() / top.name
        after.callback(os.chdir, top)
        common.FOR = top
        after.callback(setattr, common, "FOR", None)
        common.git("init", "-q", "-b", "main", box, cwd=top)
        return _made(box, top)
    if not dry:
        _passed_over(top)
    at = look.hidden(top)
    return at if at and look.born(at) else _made(top, top)


def _passed_over(top):
    """First: no `git add` of his ever takes the folder. A line in `.gitignore` that shows it again wins over ours."""
    look.hidden(top)  # refuses
    (top / common.HIDDEN).mkdir(exist_ok=True)  # git says it only of a folder that is there; an empty one is nothing to it
    over, line = (lambda: ask(top, "check-ignore", "-q", common.HIDDEN) is not None), f"/{common.HIDDEN}/"
    if over():
        return
    path = Path(common.git("rev-parse", "--path-format=absolute", "--git-path", "info/exclude", cwd=top))
    path.parent.mkdir(exist_ok=True)
    with open(path, "ab+") as file:  # his bytes stay as they are
        file.seek(0)
        old = file.read()
        if line.encode() not in old.splitlines():
            file.write(b"\n" * bool(old and not old.endswith(b"\n")) + f"{line}\n".encode())
    if not over():
        with contextlib.suppress(OSError):  # it is not empty: an earlier run made it
            (top / common.HIDDEN).rmdir()
        common.refuse(f"a line of this project's .gitignore shows {common.HIDDEN} to git again, so the next `git add` would take the kit's folder",
                      f"write {line} as the last line of .gitignore, commit that, then run this again")


def _settled(new, project):
    """The git settings of a hidden folder. Its commits carry the name and address that those of the project carry."""
    common.git("config", "core.autocrlf", "false", cwd=new)
    for key in "user.name", "user.email":
        if (said := ask(project, "config", key)) and said != ask(new, "config", key):
            common.git("config", key, said, cwd=new)


TAKES = r"^(commit\.gpgsign|gpg\..+|user\.signingkey|core\.hookspath)$"  # what decides whether git takes a commit


def commits_there(top, files, text):
    """Refuses where the owner's git would not take the first commit of the kit, though it goes into a repository of its own: no name or mail,
    a signature that fails, a hook for every repository. Made in a scratch one, with all the kit in it, as such a hook may read it."""
    with look.trial(top, files) as tree:
        _settled(tree, top)
        # theirs may hold for this folder only (`includeIf`), where the scratch one does not lie; what the project alone has stays out
        for row in filter(None, (ask(top, "config", "--global", "--includes", "-z", "--get-regexp", TAKES) or "").split("\0")):
            key, given, said = row.partition("\n")  # a key that stands alone means yes
            common.git("config", key, said if given else "true", cwd=tree)
        try:
            commit(tree, [KIT], text)
        except common.Refused as e:
            common.refuse(f"git takes no commit of the new kit here: {e.why}", "the owner mends what it names. If it names nothing: a hook that their git runs in every repository refuses it, see `git config core.hooksPath`")


def _made(at, project):
    """A new hidden folder in `at`."""
    new = at / common.HIDDEN
    new.mkdir(exist_ok=True)
    empty = not any(new.iterdir())
    common.git("init", "-q", "-b", "main", cwd=new)
    if empty and at == project:  # no dry run, and nothing in it that may have come with the project
        look.mine(new, True)
    _settled(new, project)
    if common.WIN:
        common.run(["attrib", "+h", str(new)], 60)
    return look.hidden(at)


def _rules_off(top):
    """Nothing goes on by itself while the tick's rules are off, and they are after a first deploy."""
    if not (top / KIT / "tick/run.py").is_file():
        return
    said = look.inside(top, "from tick import run\nfor rule in run.names():\n    print(rule, run.mode(rule))", "kit tick")
    modes = dict(line.split() for line in said.splitlines())
    if off := [rule for rule, mode in modes.items() if mode != "live"]:
        print(f"TICK rules off: {', '.join(off)}. To turn them on, in {top}:")
        print("\n".join(f"  {look.CALL}{KIT}kit.py tick mode {rule} live" for rule in (["all"] if len(off) == len(modes) else off)))


def _earlier(top):
    """The notes of a hidden folder that was lost, when the copy in the owner's home has them."""
    if (top / KIT / "branch/backup.py").is_file():
        print(look.inside(top, "from branch import backup\nbackup.begin()", "kit backup"), end="")


def left_out():
    """What of the owner's own coding tool does not reach the chats of the kit, each kind with all its names: they choose from them."""
    return [f"{kind}: {', '.join(sorted(all_))}" for kind, all_ in common.engine().left_out().items()]


def _left_out(top):
    """Said when a kit comes in, else they would look for the fault elsewhere. Before a move the look says it (`move._show`)."""
    if some := left_out():
        print("YOUR OWN SETUP stays out of this project's chats, so that they work the same on every machine; nothing of yours was changed or moved: "
              + "; ".join(some))
        print(f'  To let one in, name it in {top / ".kit/kit.json"}, "let_in": ["<name>"]; then kit roles gen, and restart the coding tool')


# Before a byte is written

def _after(kit, old, sha, version, where):
    """An older kit never comes in over a newer one by itself: only when its commit is named."""
    if (not where or Path(where).is_dir()) and ask(kit, "merge-base", "--is-ancestor", old["from"], sha) is None:
        common.refuse(f"the kit {version} ({sha[:7]}) does not come after the one there, {old['version']} ({old['from'][:7]})",
                      f"bring {kit} up to date, then run this again; to put just this one in: --from {sha[:7]}")


def _todo(top, kit, manifest, files):
    """(the manifest in `HEAD`, the paths of its copy, is the new one another, what is gone from the disk, what is not
    committed), or a refusal."""
    head, old, was, gone, late = look.in_head(top), look.committed(top), [], [], []
    if old:
        odd, was = look.compare(top, old)
        if (now := look.on_disk(top)) and now != old:
            odd.append(MANIFEST)
        odd = {path for path in odd if not (path.startswith(KIT) and re.fullmatch(TEMP, Path(path).name))}
        gone = sorted(path for path in odd if path in head and not os.path.lexists(top / path))
        if odd := odd - set(gone):
            common.refuse(f"changed by hand: {names(odd)}", "ask the owner what of it they want to keep: that goes into the kit; then they ask in their own `build` chat: git stash push -- <file>, which keeps the change in the stash, or git revert <commit> if it is committed; an "
                          "agent file after a change in .kit/, or of your own settings of the coding tool: kit roles gen, then run this again: it commits it")
        late = look.unsaved(top, head, was) + look.extras(top, head)
    new = not old or old["files"] != manifest["files"]
    if new and not gone and (odd := _clash(top, kit, files, set(was), head)):
        common.refuse(f"not the kit's, and in its way: {names(odd)}", "ask the owner before you move or rename them, then run this again")
    if not old:
        _open_ignore(top, head)
    if not old or gone or late:
        no_merge(top)
    return old, was, new, gone, late


def no_merge(top):
    if Path(common.git("rev-parse", "--path-format=absolute", "--git-path", "MERGE_HEAD", cwd=top)).exists():
        common.refuse(f"a merge is open in {top}", "whoever began it finishes it, else the owner; then run this again")


def _open_ignore(top, head):
    if _unignored(top) and ask(top, "status", "--porcelain", "--", ".gitignore") and ".gitignore" not in look.extras(top, head):
        common.refuse("open edits in .gitignore, which needs a line of the kit", "ask whoever made them to commit them, then run this again")


def models_there(files, settings, then="Then run this again: a first deploy commits that file"):
    """Refuses a project with a role whose model the coding tool here does not have: it would come in and send nothing.
    `settings`: its `.kit/kit.json`, or what `kit move` is about to write there. `then`: after another one is named."""
    if "roles/models.json" not in files:
        return
    from roles import roles as table
    rows, known = (json.loads(files[f"roles/{part}.json"])[part] for part in ("roles", "models"))
    for kits, own in (rows, settings.get("roles")), (known, settings.get("models")):
        kits.update({name: {**kits.get(name, {}), **one} for name, one in (own or {}).items()})
    bad, _ = table.faults({name: row for name, row in rows.items() if row.get("model") in known}, known)  # `kit roles gen` says `_`
    if bad := [(why, fix) for why, fix, fails in bad if fails]:
        common.refuse("; ".join(why for why, _ in bad), "sign in to its provider in OpenCode, or name another "
                      + "; ".join(dict.fromkeys(fix for _, fix in bad)) + f". {then}")


def tools_there(top, files):
    """Refuses a computer on which the kit would not run, and a kit whose guards do not load."""
    if tuple(map(int, re.findall(r"\d+", common.git("--version"))[:2])) < (2, 38):
        common.refuse(f"{common.git('--version')} cannot compose a merge", "ask the owner before you install git 2.38 or newer (macOS: brew "
                      "install git)", 2)
    name = "python" if common.WIN else "python3"
    # The Windows store's stub is a `python` that only opens the store.
    done = shutil.which(name) and common.run([shutil.which(name), "-I", "-c", "import sys; print(sys.version_info >= (3, 10))"], 60)
    if not done or done.stdout.strip() != "True":
        common.refuse(f"`{name}` on the path is not Python 3.10 or newer (the store's stub?)", "ask the owner to install Python and to put it first on the path", 2)
    common.engine().check()
    load(top, files)


def load(top, files):
    """Refuses a kit with a guard that does not load, or without one that no shell command is safe without."""
    guards = look.guards(files)
    if missing := set(HARD) - set(guards):
        common.refuse(f"the kit has no guard {', '.join(sorted(missing))}", "deploy a commit that has it")
    node = shutil.which("node") or common.refuse("no `node` to try the guards with", "ask the owner before you install Node.js 20 or newer", 2)
    with look.trial(top, files) as tree:  # a guard looks for its project, and puts its hooks there
        look.agents(tree)
        common.write(tree / "package.json", {"type": "module"})  # an older Node guesses wrong without it
        # without the owner's git settings: a guard sees to the hooks where `core.hooksPath` says, and a try or a dry run changes nothing of theirs
        alone = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        done = common.run([node, "--input-type=module", "-e", LOAD, tree / KIT / "guard", *guards], 60, cwd=tree, env=alone)
    said = done.stdout.splitlines()
    if odd := [line for line in said if not line.startswith("tried ")] or done.returncode and [done.stderr or "no answer"] or [
            f"guard {name}: it ends the whole program" for name in guards if f"tried {name}" not in said][:1]:
        common.refuse(f"a guard does not load: {' '.join(odd)}", "repair it in the kit")


def _clash(top, kit, files, was, head):
    """What the copy would overwrite and the kit did not write. `was`: the paths of the copy before it."""
    agents = common.engine().OWN["generated"][0]
    copy = {KIT + path: text for path, text in files.items()}
    want = {*copy, MANIFEST, *look.stubs(files, "")}
    if odd := in_the_way(top, {*want, agents + "x", ".kit/x"}, head):
        return odd
    if not was:  # else the comparison with the old copy found them
        want |= look.listed(top, KIT)
    out = [path for path in want - was if not look.fine(top, path, kit, copy.get(path), head.get(path))]
    out += common.engine().foreign_agents(_roles(files))
    return out + [path for path in head if path.startswith(agents) and path not in was  # deleted, and still committed
                  and Path(path).stem in _roles(files) and not os.path.lexists(top / path)]


def in_the_way(top, paths, head):
    """Folders the copy needs that are a file, or a link: that would lead out of the project."""
    folders = {folder.as_posix() for path in paths for folder in Path(path).parents} - {"."}
    return [folder for folder in folders if folder in head or os.path.lexists(top / folder)
            and (not (top / folder).is_dir() or (top / folder).resolve() != top / folder)]


def _roles(files):
    return {**json.loads(files["roles/roles.json"])["roles"], **(common.settings()["roles"] or {})}


def _unignored(top):
    """Lines `.gitignore` lacks: work files and Python's own would make `main` dirty, and a dirty `main` stops a merge; the owner's
    profile is private. Only the project's own files count: what this computer alone hides, another clone would commit."""
    def hidden(probe):
        said = ask(top, "-c", "core.quotepath=off", "check-ignore", "--no-index", "-v", probe) or ""  # `--no-index`: also when git holds it already
        where = said.split(":", 1)[0]
        return where == ".gitignore" or where.endswith("/.gitignore") and not where.startswith((".work/", "/", "~"))
    return [line for line, probe in look.IGNORED if not hidden(probe)]


def held(top):
    """Files that git holds although a line of the kit hides them: it goes on holding them, so somebody has to know."""
    some = [line.replace("*.pyc", ":(glob)**/*.pyc").rstrip("/") for line, _ in look.IGNORED[:5]]
    return sorted(filter(None, common.git("ls-files", "-z", "--", *some, cwd=top).split("\0")))


# Writing

def _put(tree, manifest, files, was):
    """Writes the copy into `tree` and removes what is left of the one before it, `was`: the paths to commit."""
    out = [MANIFEST]
    for path, text in files.items():
        common.write(tree / KIT / path, text)
        out.append(KIT + path)
    common.write(tree / MANIFEST, manifest)
    for path, text in look.stubs(files, files["deploy/stub.js"]).items():  # last: a running OpenCode loads one at once
        common.write(tree / path, text)
        out.append(path)
    # It also takes away the file of a role that is gone. One that is gone already comes back first: what a killed run took is
    # taken again, and what someone else deleted is known by it.
    folder = common.engine().OWN["generated"][0]
    lost = [path for path in look.in_head(tree) if path.startswith(folder) and not os.path.lexists(tree / path)]
    if lost:
        common.git("--literal-pathspecs", "-c", "core.autocrlf=false", "restore", "--source=HEAD", "--worktree", "--", *lost, cwd=tree)
    there = [path for path in look.listed(tree, folder) if os.path.lexists(tree / path)]
    # A kit that comes back may be too old to know the agent files of a newer one for the kit's: those of the copy before it make way first.
    edited = common.git("diff", "--name-only", "-z", "HEAD", "--", folder, cwd=tree).split("\0") if there and look.born(tree) else []
    for path in set(there) & set(was) - set(edited):
        (tree / path).unlink()
    # The tree's own copy writes the agent files: in a lane `kit` would hand over to main's older one.
    look.inside(tree, "sys.exit(kit.main(['roles', 'gen']))", "kit roles gen")
    out += look.agents(tree)
    out += [path for path in there if not os.path.lexists(tree / path)]
    for path in set(lost) - set(out):  # his deletion: it stays, and out of the commit
        (tree / path).unlink()
    for path in set(was) - set(out):
        (tree / path).unlink(missing_ok=True)
    _sweep(tree, {Path(path).name for path in {*out, *was}} | {"kit.json", "ci.json"})
    return [*out, *(set(was) - set(out))]


def hide():
    """`.work/` hides itself where no `.gitignore` does it. `_unignored` does not count this: another clone needs the line."""
    work = common.work()
    if not (work / ".gitignore").exists() and ask(work.parent, "check-ignore", "-q", ".work/x") is None:
        common.write(work / ".gitignore", "*\n")


def _sweep(tree, theirs=()):
    """Half-written files of a run that was killed: any in the kit's folder, elsewhere those of the names in `theirs`."""
    own = common.engine().OWN
    for folder in (KIT, own["guarded"][0], own["generated"][0], ".kit/"):
        for at in (tree / folder).rglob(".*.tmp"):
            if (m := re.fullmatch(TEMP, at.name)) and (folder == KIT or m[1] in theirs):
                at.unlink(missing_ok=True)


def commit(tree, paths, text, past=()):
    staged, head = (common.git(*call, "-z", cwd=tree).split("\0") for call in (["ls-files"], ["ls-tree", "-r", "--name-only", "HEAD"] if look.born(tree) else ["ls-files"]))
    there = [p for p in paths if (tree / p).exists() or p in staged]
    if there:  # without a path git would take everything
        common.git("add", "-f", "-A", "--", *there, cwd=tree)
    there = [p for p in paths if (tree / p).exists() or p in head]  # a run that was cut off has staged them
    if there and ask(tree, "diff", "--cached", "--quiet", "--", *there) is None:
        common.git("commit", "-q", *["--no-verify"] * bool(past), "-m", text, "--", *there, cwd=tree, permit=True)  # the paths keep what he has staged out of it


def title(version, sha):
    return f"Add the kit {version} ({sha[:7]})."


def _lay(top, manifest, files):
    """All that the first commit of the kit holds, on the disk: its paths."""
    paths = _put(top, manifest, files, look.listed(top, KIT) | look.marked(top))  # `_clash` found them to be the kit's
    for path in (".kit/kit.json", ".kit/ci.json"):
        if not (top / path).exists():
            common.write(top / path, {})
    if lines := _unignored(top):
        path = top / ".gitignore"
        old = path.read_bytes() if path.is_file() else b""
        end = b"\r\n" if b"\r\n" in old else b"\n"
        with open(path, "ab") as file:  # his bytes stay as they are, whatever their encoding
            file.write((end if old and not old.endswith(b"\n") else b"") + b"".join(line.encode() + end for line in lines))
    for path, text in look.ALONG.items():
        if not (top / path).exists():
            common.write(top / path, text)
    # his own `.kit/kit.json` too: a refusal may have told him to name a model there, and a lane has only what is committed
    return [*paths, ".kit/kit.json", *look.extras(top, look.in_head(top))]


def _first(top, manifest, files, past=()):
    commit(top, _lay(top, manifest, files), title(manifest["version"], manifest["from"]), past)
    if some := held(top):
        print(f"kit: git still holds {names(some)}, which .gitignore hides. If the owner wants that out of git (the file itself stays), they ask for it in their own `build` chat: git rm --cached -- <file>", file=sys.stderr)
    try:
        look.inside(top, "try:\n    common.engine().timer()\nexcept common.Refused as e:\n    sys.exit(e.why)",
                    "the 5-minute timer")
    except common.Refused as e:  # the copy stands; `kit start` makes the timer too
        print(f"kit: {e.why}; the timer is made at the first kit start", file=sys.stderr)
    return ""


def _over(record, manifest):
    """Is this batch done? Its lane is gone, or it still stands and `main` has its copy."""
    tree = Path(record["tree"])
    return not tree.is_dir() or (look.committed(tree) or {}).get("files") == manifest["files"] and ask(
        tree, "merge-base", "--is-ancestor", "HEAD", "refs/heads/main") is not None


def _batch(kit, manifest, old, files, was):
    version, sha = manifest["version"], manifest["from"]
    name, n = f"kit-{version}-{sha[:7]}", 1
    while (record := common.read(common.work() / name / "batch.json")) and record["tree"] and _over(record, manifest):
        n += 1  # that one is over: this version comes back
        name = f"kit-{version}-{sha[:7]}-{n}"
    folder = common.work() / name
    call = [sys.executable, "-I", "-X", "utf8", common.home() / KIT / "kit.py"]
    if not record:
        common.write(folder / "brief.md", f"# Kit {version}\n\n`kit deploy` made this batch and wrote every file in it. If "
                     f"its gate is red, repair the cause in the kit or in the project's own files, never in `{KIT}`.\n\nFrom: `kit deploy`\n")
        own = common.engine().OWN
        _say(call + ["own", name, "--title", f"Kit {version}", "--brief", folder / "brief.md", "--touch",
                     ",".join((KIT, own["guarded"][0], *own["generated"])), "--no-spawn"])
    elif not record["tree"]:  # its start was cut off
        _say(call + ["own", name])
    record = common.read(folder / "batch.json")
    tree = Path(record["tree"])
    commit(tree, _put(tree, manifest, files, was), f"Take the kit to {version} ({sha[:7]}).")
    log = [ask(kit, "log", "--no-merges", "--format=- %h %s", "-n", "60", f"{a}..{b}", "--", "core") or ""
           for a, b in ((old["from"], sha), (sha, old["from"]))]
    common.write(folder / "report.md", "\n".join([
        f"# Kit {old['version']} to {version}", "", "## What changed", log[0] or "- nothing new",
        *(["", "Taken back:", log[1]] if log[1] else []), "", "## Try",
        f'`cd "{common.home().as_posix()}"; {look.CALL}{KIT}kit.py status`', "", "## Removed tests", *(_gone(tree, version, record.get("of")) or ["none"]), "", "## Left out", "nothing", ""]))
    _say(call + ["ready", name])
    return f", batch {name}"


def _gone(tree, version, of):
    """A line for each test that this version took out or runs no more, as `kit ready` wants them. The copy that will judge the job is asked.
    `of`: whose job it is, as its record says, for its commits lie in that repository alone."""
    top = common.home()
    if not (top / KIT / "guard/level.py").is_file():
        return []
    base, head = common.git("merge-base", "refs/heads/main", "HEAD", cwd=tree), common.git("rev-parse", "HEAD", cwd=tree)
    got = json.loads(look.inside(top, f"import json\nfrom guard import level\ncommon.OF = {of!r}\ngot = level.of({str(tree)!r}, {base!r}, {head!r})\ntry:\n    from branch.ready import less\n"
                                 f"except ImportError:\n    less = lambda *_: {{}}\nprint(json.dumps({{**got, 'less': [*less({base!r}, {head!r})]}}))", "kit level").splitlines()[-1])
    return [*(f"- {x} -> none: vibecode {version} has it no more" for x in got["tests_gone"]), *(f"- {x} -> skipped: vibecode {version} runs it no more" for x in got["tests_skipped"]),
            *(f"- {x} -> less: vibecode {version} checks less there" for x in got["less"])]


def _say(call):
    done = common.run(call, 900)
    if done.returncode:
        common.refuse(f"kit {call[5]}: {(done.stderr or done.stdout).strip()}", "then run kit deploy again", done.returncode)
