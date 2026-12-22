"""One copy of the kit in a project, always made from a commit of the kit. The first deploy commits it on the project's
`main`; each later one is a batch, so the gate tries it and the tick merges it. What a cut-off run left, the next one
finishes: it looks at what is committed and at what lies on disk (`look.py`), never at what it did itself."""
import json
import os
import re
import shutil
import sys
from pathlib import Path

import common
from deploy import look
from deploy.look import KIT, MANIFEST, TEMP, ask, hashed, names

HARD = ("git-guard", "outside")  # no shell command is safe without them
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


def deploy(project, where=None, dry=False):
    where = str(Path(where).resolve()) if where and Path(where).is_dir() else where
    top = enter(project)
    if look.is_kit(top):
        common.refuse(f"{top} is the kit itself: it runs core/ as it stands, and a copy of itself would be a second kit",
                      "name another project", 2)
    kit, sha, version, files = look.source(where)
    manifest = {"version": version, "from": sha, "files": {path: hashed(text) for path, text in files.items()}}
    old, was, new, gone, late = _todo(top, kit, manifest, files)
    if new:
        _tools(top, files)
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
        if common.work().parent != top:  # the first worktree, whose branch may lack the line in `.gitignore`
            hide()
        _sweep(top)
        old, was, new, gone, late = _todo(top, kit, manifest, files)  # another run may have come first
        back = bool(gone)
        while gone:  # the agent files can be looked at only once the copy is whole
            common.git("-c", "core.autocrlf=false", "checkout", "HEAD", "--", *gone, cwd=top)
            print(f"kit: put back from HEAD: {names(gone)}", file=sys.stderr)
            old, was, new, gone, late = _todo(top, kit, manifest, files)
        if old and late:
            commit(top, late, f"Finish the kit {old['version']}: what a run that was cut off left.")
        batch = _batch(kit, manifest, old, files, was) if old and new else "" if old else _first(top, manifest, files)
    print(f"DEPLOYED {version} to {top}: {len(files)} files{batch}" if new or back or late else f"KIT {version} in sync")
    _rules_off(top)
    return 1 if look.unguarded() else 0


def enter(project):
    top = look.enter(project)
    if top != common.main_checkout():
        common.refuse(f"{top} is a lane", f"name {common.main_checkout()}", 2)
    return top


def _rules_off(top):
    """Nothing goes on by itself while the tick's rules are off, and they are after a first deploy."""
    if not (top / KIT / "tick/run.py").is_file():
        return
    said = look.inside(top, "from tick import run\nfor rule in run.names():\n    print(rule, run.mode(rule))", "kit tick")
    modes = dict(line.split() for line in said.splitlines())
    if off := [rule for rule, mode in modes.items() if mode != "live"]:
        print(f"TICK rules off: {', '.join(off)}. To turn them on, in {top}:")
        print("\n".join(f"  {look.CALL}{KIT}kit.py tick mode {rule} live" for rule in (["all"] if len(off) == len(modes) else off)))


# Before a byte is written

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
            common.refuse(f"changed by hand: {names(odd)}", "bring the change into the kit and take it back here with git; an "
                          "agent file after a change in .kit/: kit roles gen, and commit it; then run this again")
        late = look.unsaved(top, head, was) + look.extras(top, head)
    new = not old or old["files"] != manifest["files"]
    if new and not gone and (odd := _clash(top, kit, files, set(was), head)):
        common.refuse(f"not the kit's, and in its way: {names(odd)}", "move or rename them, then run this again")
    if not old:
        _open_ignore(top, head)
    if not old or gone or late:
        no_merge(top)
    return old, was, new, gone, late


def no_merge(top):
    if ask(top, "rev-parse", "-q", "--verify", "MERGE_HEAD") is not None:
        common.refuse(f"a merge is open in {top}", "finish it, then run this again")


def _open_ignore(top, head):
    if _unignored(top) and ask(top, "status", "--porcelain", "--", ".gitignore") and ".gitignore" not in look.extras(top, head):
        common.refuse("open edits in .gitignore, which needs a line of the kit", "commit them, then run this again")


def before_first(top, kit, files, going):
    """Refuses what a first deploy would, while the files `going` still stand there: `kit move` takes them out before it."""
    common.git("var", "GIT_COMMITTER_IDENT", cwd=top)
    head = {path: blob for path, blob in look.in_head(top).items() if path not in going}
    if odd := set(_clash(top, kit, files, set(), head)) - going:
        common.refuse(f"not the kit's, and in the way of the new one: {names(odd)}", "move or rename them, commit that, then run this again")
    _open_ignore(top, head)
    _tools(top, files)


def _tools(top, files):
    if tuple(map(int, re.findall(r"\d+", common.git("--version"))[:2])) < (2, 38):
        common.refuse(f"{common.git('--version')} cannot compose a merge", "install git 2.38 or newer (macOS: brew "
                      "install git)", 2)
    name = "python" if common.WIN else "python3"
    # The Windows store's stub is a `python` that only opens the store.
    done = shutil.which(name) and common.run([shutil.which(name), "-I", "-c", "import sys; print(sys.version_info >= (3, 10))"], 60)
    if not done or done.stdout.strip() != "True":
        common.refuse(f"`{name}` on the path is not Python 3.10 or newer (the store's stub?)", "install Python, put it "
                      "first on the path", 2)
    common.engine().check()
    guards = look.guards(files)
    if missing := set(HARD) - set(guards):
        common.refuse(f"the kit has no guard {', '.join(sorted(missing))}", "deploy a commit that has it")
    node = shutil.which("node") or common.refuse("no `node` to try the guards with", "install Node.js 20 or newer", 2)
    with look.trial(top, files) as tree:  # a guard looks for its project, and puts its hooks there
        look.agents(tree)
        common.write(tree / "package.json", {"type": "module"})  # an older Node guesses wrong without it
        done = common.run([node, "--input-type=module", "-e", LOAD, tree / KIT / "guard", *guards], 60, cwd=tree)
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
    """Lines `.gitignore` lacks: work files and Python's own would make `main` dirty, and a dirty `main` stops a merge."""
    return [line for line, probe in ((".work/", ".work/x"), ("__pycache__/", KIT + "__pycache__/x.pyc"))
            if ask(top, "check-ignore", "-q", probe) is None or (ask(top, "check-ignore", "-v", probe) or "").startswith(".work/")]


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


def commit(tree, paths, text):
    staged, head = ((ask(tree, *call, "-z") or "").split("\0") for call in (["ls-files"], ["ls-tree", "-r", "--name-only", "HEAD"]))
    there = [p for p in paths if (tree / p).exists() or p in staged]
    if there:  # without a path git would take everything
        common.git("add", "-f", "-A", "--", *there, cwd=tree)
    there = [p for p in paths if (tree / p).exists() or p in head]  # a run that was cut off has staged them
    if there and ask(tree, "diff", "--cached", "--quiet", "--", *there) is None:
        common.git("commit", "-q", "-m", text, "--", *there, cwd=tree)  # the paths keep what he has staged out of it


def _first(top, manifest, files):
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
    commit(top, [*paths, *look.extras(top, look.in_head(top))], f"Add the kit {manifest['version']} "
            f"({manifest['from'][:7]}).")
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
    call = [sys.executable, "-I", "-X", "utf8", common.main_checkout() / KIT / "kit.py"]
    if not record:
        common.write(folder / "brief.md", f"# Kit {version}\n\n`kit deploy` made this batch and wrote every file in it. If "
                     f"its gate is red, repair the cause in the kit or in the project's own files, never in `{KIT}`.\n")
        own = common.engine().OWN
        _say(call + ["start", name, "--title", f"Kit {version}", "--brief", folder / "brief.md", "--touch",
                     ",".join((KIT, own["guarded"][0], own["generated"][0])), "--no-spawn"])
    elif not record["tree"]:  # its start was cut off
        _say(call + ["start", name])
    record = common.read(folder / "batch.json")
    tree = Path(record["tree"])
    commit(tree, _put(tree, manifest, files, was), f"Take the kit to {version} ({sha[:7]}).")
    log = [ask(kit, "log", "--no-merges", "--format=- %h %s", "-n", "60", f"{a}..{b}", "--", "core") or ""
           for a, b in ((old["from"], sha), (sha, old["from"]))]
    common.write(folder / "report.md", "\n".join([
        f"# Kit {old['version']} to {version}", "", "## What changed", log[0] or "- nothing new",
        *(["", "Taken back:", log[1]] if log[1] else []), "", "## Try", "`kit status`", "", "## Removed tests", "none", ""]))
    _say(call + ["ready", name])
    return f", batch {name}"


def _say(call):
    done = common.run(call, 900)
    if done.returncode:
        common.refuse(f"kit {call[5]}: {(done.stderr or done.stdout).strip()}", "then run kit deploy again", done.returncode)
