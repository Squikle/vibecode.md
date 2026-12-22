"""One copy of the kit in a project, always made from a commit of the kit. The first deploy commits it on the project's
`main`; each later one is a batch, so the gate tries it and the tick merges it. What a cut-off run left, the next one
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
from deploy.look import CORE, KIT, MANIFEST, ask, hashed, names

HARD = ("git-guard", "outside")  # no shell command is safe without them
TEMP = r"\.(.+)\.[0-9a-f]{8}\.tmp"  # what `common.write` leaves when it is killed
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
} catch (e) { say(`guard ${name}: ${e?.message ?? e}`) }
process.exit()"""


def deploy(project, where=None, dry=False):
    kit, sha, version, files = look.source(where)
    top = look.enter(project)
    if top != common.main_checkout():
        common.refuse(f"{top} is a lane", f"kit deploy {common.main_checkout()}", 2)
    if common.main_tree(top) == kit:
        if where:
            common.refuse(f"{top} is the kit itself, which runs core/ as it stands", "leave --from away", 2)
        return _own(top, *look.source(top)[2:], dry)
    manifest = {"version": version, "from": sha, "files": {path: hashed(text) for path, text in files.items()}}
    old, was, new, gone, late = _todo(top, kit, manifest, files)
    if new:
        _tools(files)
    if dry:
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
            _commit(top, late, f"Finish the kit {old['version']}: what a run that was cut off left.")
        batch = _batch(kit, manifest, old, files, was) if old and new else "" if old else _first(top, manifest, files)
    print(f"DEPLOYED {version} to {top}: {len(files)} files{batch}" if new or back or late else f"KIT {version} in sync")
    return 0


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
    if not old and _unignored(top) and ask(top, "status", "--porcelain", "--", ".gitignore") \
            and ".gitignore" not in look.extras(top, head):
        common.refuse("open edits in .gitignore, which needs a line of the kit", "commit them, then run this again")
    if not old or gone or late:
        _no_merge(top)
    return old, was, new, gone, late


def _no_merge(top):
    if ask(top, "rev-parse", "-q", "--verify", "MERGE_HEAD") is not None:
        common.refuse(f"a merge is open in {top}", "finish it, then run this again")


def _tools(files):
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
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for path, text in files.items():
            common.write(Path(folder, KIT, path), text)
        common.git("init", "-q", "-b", "main", cwd=folder)  # a guard looks for its project, and puts its hooks there
        common.write(Path(folder, "package.json"), {"type": "module"})  # an older Node guesses wrong without it
        done = common.run([node, "--input-type=module", "-e", LOAD, Path(folder, KIT, "guard"), *guards], 60, cwd=folder)
    if done.returncode or done.stdout.strip():
        common.refuse(f"a guard does not load: {done.stdout or done.stderr}", "repair it in the kit")


def _clash(top, kit, files, was, head):
    """What the copy would overwrite and the kit did not write. `was`: the paths of the copy before it."""
    agents = common.engine().OWN["generated"][0]
    copy = {KIT + path: text for path, text in files.items()}
    want = {*copy, MANIFEST, *look.stubs(files, "")}
    if odd := _in_the_way(top, {*want, agents + "x", ".kit/x"}, head):
        return odd
    if not was:  # else the comparison with the old copy found them
        want |= look.listed(top, KIT)
    out = [path for path in want - was if not _fine(top, path, kit, copy.get(path), head.get(path))]
    out += common.engine().foreign_agents(_roles(files))
    return out + [path for path in head if path.startswith(agents) and path not in was  # deleted, and still committed
                  and Path(path).stem in _roles(files) and not os.path.lexists(top / path)]


def _in_the_way(top, paths, head):
    """Folders the copy needs that are a file, or a link: that would lead out of the project."""
    folders = {folder.as_posix() for path in paths for folder in Path(path).parents} - {"."}
    return [folder for folder in folders if folder in head or os.path.lexists(top / folder)
            and (not (top / folder).is_dir() or (top / folder).resolve() != top / folder)]


def _fine(top, path, kit, text, blob):
    """May the kit write or remove this file? It is not there, or the kit wrote it: now, or a run that was cut off.
    `blob`: what is committed there."""
    at = top / path
    if not os.path.lexists(at):  # deleted, and maybe still committed
        return not blob or (ask(kit, "cat-file", "-e", blob) is not None if path.startswith(KIT) else
                            (ask(top, "cat-file", "blob", blob) or "").encode().startswith(look.MARK))
    if at.is_symlink() or not at.is_file():
        return False
    if path == MANIFEST:
        return look.on_disk(top) is not None
    data = at.read_bytes()
    if not path.startswith(KIT):
        return data.startswith(look.MARK)
    return hashed(data) == hashed(text or "\0") or bool(re.fullmatch(TEMP, at.name)) or any(
        ask(kit, "cat-file", "-e", blob) is not None for blob in look.blobs(data))


def _roles(files):
    return {**json.loads(files["roles/roles.json"])["roles"], **(common.settings()["roles"] or {})}


def _unignored(top):
    """Lines `.gitignore` lacks: work files and Python's own would make `main` dirty, and a dirty `main` stops a merge."""
    return [line for line, probe in ((".work/", ".work/x"), ("__pycache__/", KIT + "__pycache__/x.pyc"))
            if ask(top, "check-ignore", "-q", probe) is None]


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
    # The tree's own copy writes the agent files: in a lane `kit` would hand over to main's older one.
    look.inside(tree, "sys.exit(kit.main(['roles', 'gen']))", "kit roles gen")
    out += look.agents(tree)
    for path in set(was) - set(out):
        (tree / path).unlink(missing_ok=True)
    _sweep(tree, {Path(path).name for path in {*out, *was}} | {"kit.json", "ci.json"})
    return [*out, *(set(was) - set(out))]


def _sweep(tree, theirs=()):
    """Half-written files of a run that was killed: any in the kit's folder, elsewhere those of the names in `theirs`."""
    own = common.engine().OWN
    for folder in (KIT, own["guarded"][0], own["generated"][0], ".kit/"):
        for at in (tree / folder).rglob(".*.tmp"):
            if (m := re.fullmatch(TEMP, at.name)) and (folder == KIT or m[1] in theirs):
                at.unlink(missing_ok=True)


def _commit(tree, paths, text):
    there = [p for p in paths if (tree / p).exists() or ask(tree, "ls-files", "--error-unmatch", "--", p) is not None]
    common.git("add", "-f", "-A", "--", *there, cwd=tree)
    there = [p for p in there if (tree / p).exists() or ask(tree, "cat-file", "-e", f"HEAD:{p}") is not None]
    if ask(tree, "diff", "--cached", "--quiet", "--", *there) is None:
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
    _commit(top, [*paths, *look.extras(top, look.in_head(top))], f"Add the kit {manifest['version']} "
            f"({manifest['from'][:7]}).")
    try:
        look.inside(top, "try:\n    common.engine().timer()\nexcept common.Refused as e:\n    sys.exit(e.why)",
                    "the 5-minute timer")
        if gone := common.engine().guards():
            print(f"KIT guard not loaded: {', '.join(gone)}; restart OpenCode, then kit status", file=sys.stderr)
    except common.Refused as e:  # the copy stands; `kit start` makes the timer too
        print(f"kit: {e.why}; it is made at the first kit start", file=sys.stderr)
    return ""


def _own(top, version, files, dry):
    """The kit's own repository runs `core/` as it stands: only the stubs and the agent files are made, on its `main`."""
    _tools(files)
    with contextlib.nullcontext() if dry else common.lock("deploy"):
        head = look.in_head(top)
        want = look.stubs(files, files["deploy/stub.js"], CORE)
        folders = {*want, common.engine().OWN["generated"][0] + "x"}
        if odd := _in_the_way(top, folders, head) or [p for p in want if not _fine(top, p, None, None, head.get(p))] + \
                common.engine().foreign_agents(_roles(files)):
            common.refuse(f"not the kit's, and in its way: {names(odd)}", "move or rename them, then run this again")
        want.update(look.agents(top, CORE))
        spare = look.marked(top) - set(want)
        todo = [path for path, text in want.items() if not (top / path).is_file()
                or hashed((top / path).read_bytes()) != hashed(text)]
        if odd := [path for path in [*todo, *spare] if (top / path).is_file() and path in head
                   and head[path] not in look.blobs((top / path).read_bytes())]:
            common.refuse(f"open edits in {names(odd)}", "commit them or take them back with git, then run this again")
        todo = {*todo, *spare, *look.unsaved(top, head, want)}
        if todo:
            _no_merge(top)
        if todo and not dry:
            for path in todo - spare:
                common.write(top / path, want[path])
            for path in spare:
                (top / path).unlink()
            _commit(top, todo, f"Make the stubs and the agent files of the kit {version}.")
    print(f"{'WOULD DEPLOY' if dry else 'DEPLOYED'} {version} to {top}: {len(todo)} files" if todo else f"KIT {version} in sync")
    return 0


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
    _commit(tree, _put(tree, manifest, files, was), f"Take the kit to {version} ({sha[:7]}).")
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
