"""One copy of the kit in a project, always made from a commit of the kit. The first deploy commits it on the project's
`main`; each later one is a batch, so the gate tries it and the tick merges it."""
import functools
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

import common

KIT = "tools/kit/"
MANIFEST = KIT + "manifest.json"
STUB = KIT + "deploy/stub.js"
HARD = ("git-guard", "outside")  # no shell command is safe without them
LOAD = """import { pathToFileURL } from "node:url"
for (const name of process.argv.slice(2)) try {
  const guard = (await import(pathToFileURL(`${process.argv[1]}/${name}.js`))).default
  if (guard?.id !== name || typeof guard.setup !== "function") throw new Error("it exports no guard of that name")
} catch (e) { console.log(`guard ${name}: ${e?.message ?? e}`) }
process.exit()"""


def deploy(project, where=None, dry=False):
    kit, sha, version, files = _source(where)
    top = _enter(project)
    if common.main_tree(top) == kit:
        common.refuse(f"{top} is the kit itself", "name a project; the kit runs core/ directly", 2)
    if top != common.main_checkout():
        common.refuse(f"{top} is a lane", f"kit deploy {common.main_checkout()}", 2)
    hashes = {path: _hash(text) for path, text in files.items()}
    _tools(files)
    old = json.loads(_ask(top, "show", f"HEAD:{MANIFEST}") or "null")
    if old and (odd := _edited(top, old)):
        common.refuse(f"changed by hand: {_names(odd)}", "bring the change into the kit, take it back here with git, then "
                      "run this again")
    new = old is None or old["files"] != hashes
    if new and (odd := _clash(top, files, old)):
        common.refuse(f"not the kit's, and in its way: {_names(odd)}", "commit or remove them, then run this again")
    if dry:
        print(f"WOULD DEPLOY {version} to {top}: {len(files)} files" if new else f"KIT {version} in sync")
        return 0
    common.write(common.work() / "kit/source.json", {"path": str(kit)})
    if not new:
        print(f"KIT {version} in sync")
        return 0
    manifest = {"version": version, "from": sha, "files": hashes}
    batch = _batch(kit, manifest, old, files) if old else _first(top, manifest, files)
    print(f"DEPLOYED {version} to {top}: {len(files)} files{batch}")
    return 0


def status(project=None):
    top = _enter(project or common.main_checkout())
    if (man := common.read(top / MANIFEST)) is None:
        if top not in common.HERE.parents or common.HERE != top / "core":
            common.refuse(f"no kit in {top}", f"kit deploy {top}")
        version = common.read(top / "core/VERSION").strip()  # the kit's own repository: its code runs as it stands
        odd = [line[3:] for line in common.git("status", "--porcelain", "--", "core", cwd=top).splitlines()]
        line = f"KIT {version} in sync"
    else:
        odd, line = _edited(top, man), _against(_kit(), man)
    if odd:
        line = f"KIT edited: {_names(odd)}"
    print(line)
    gone = []
    if top == common.main_checkout():  # a lane's sessions are guarded by main's copy
        try:
            gone = common.engine().guards()
        except common.Refused as e:
            print(f"kit: the guards were not looked at: {e}", file=sys.stderr)
    if gone:
        print(f"KIT guard not loaded: {', '.join(gone)}")
    return 1 if odd or gone else 0


def _against(kit, man):
    """How a copy that equals its manifest stands to the kit. Only `in sync` and `behind` prove it to be a commit of the
    kit's branch: whoever edits a file can write a manifest that fits."""
    version = man["version"]
    if not kit:
        return f"KIT {version} not proven: the kit's folder is not known here, `kit deploy` notes it"
    branch, sha = _branch(kit), man["from"]
    if _ask(kit, "merge-base", "--is-ancestor", sha, branch) is None:
        return f"KIT {version} not proven: {sha[:7]} is not on the kit's {branch}"
    if {path: _hash(text) for path, text in _files(kit, sha).items()} != man["files"]:
        return f"KIT {version} not proven: its files are not those of {sha[:7]}"
    tip = _files(kit, last := _last(kit, branch))
    if {path: _hash(text) for path, text in tip.items()} == man["files"]:
        return f"KIT {version} in sync"
    newest = tip["VERSION"].strip()
    return f"KIT {version} behind {newest}{f'-{last[:7]}' if newest == version else ''}"


def _enter(project):
    """The top of the project, and the current folder from here on: `common` and the engine look at that one."""
    at = Path(project).resolve()
    if not at.is_dir():
        common.refuse(f"no folder {at}", "name the project's folder", 2)
    top = common.root(at)
    if top != at:
        common.refuse(f"{at} is not the top of its repository", f"name {top}", 2)
    os.chdir(top)
    return top


def _ask(cwd, *args):
    """What git prints, or None when it says no."""
    done = common.run(["git", *args], 60, cwd=cwd)
    return None if done.returncode else done.stdout.strip()


def _hash(text):
    data = text.encode("utf-8") if isinstance(text, str) else text
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _names(paths):
    paths = sorted(paths)
    return ", ".join(paths[:8]) + (f" and {len(paths) - 8} more" if len(paths) > 8 else "")


# The kit's side

def _kit():
    """The kit's repository on this machine. None: this copy came by `git pull`, and nobody deployed from here."""
    top = common.main_tree(common.HERE)
    if not (common.HERE / "manifest.json").is_file():
        return top
    path = Path((common.read(top / ".work/kit/source.json") or {}).get("path") or "/nowhere")
    return path if (path / ".git").exists() else None


def _branch(kit):
    for name in ("main", "core"):
        if _ask(kit, "cat-file", "-e", f"refs/heads/{name}:core/kit.py") is not None:
            return name
    common.refuse(f"no branch main or core with core/kit.py in {kit}", "--from <sha>")


def _last(kit, ref):
    """The commit that changed the kit last, seen from `ref`: the same copy always names the same one."""
    return _ask(kit, "log", "-1", "--format=%H", f"{ref}^{{commit}}", "--", "core") or common.refuse(
        f"no commit {ref} with core/ in {kit}", "--from a commit of the kit, or a folder of it", 2)


@functools.lru_cache(maxsize=None)
def _files(kit, sha):
    """{path: text} of `core/` at that commit, without its tests."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "core.tar"
        common.git("-c", "core.autocrlf=false", "-c", "core.eol=lf", "archive", "-o", path, sha, "core", cwd=kit)
        with tarfile.open(path) as tar:
            return {m.name[len("core/"):]: tar.extractfile(m).read().decode("utf-8") for m in tar
                    if m.isfile() and "tests" not in m.name.split("/")}


def _source(where):
    """(the kit's repository, commit, version, files) to deploy."""
    if where and Path(where).is_dir():
        at = common.root(where)
        kit, ref = common.main_tree(at), common.git("rev-parse", "HEAD", cwd=at)
        if dirty := _ask(at, "status", "--porcelain", "--", "core"):
            common.refuse(f"not committed in {at}: {_names(line[2:].strip() for line in dirty.splitlines())}",
                          "commit it: a copy always names its commit")
    else:
        kit = _kit() or common.refuse("the kit's folder is not known here", "--from <the kit's folder>", 2)
        ref = where or _branch(kit)
    sha = _last(kit, ref)
    files = _files(kit, sha)
    return kit, sha, files["VERSION"].strip(), files


# Before a byte is written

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
    guards = _guards(files)
    if missing := set(HARD) - set(guards):
        common.refuse(f"the kit has no guard {', '.join(sorted(missing))}", "deploy a commit that has it")
    node = shutil.which("node") or common.refuse("no `node` to try the guards with", "install Node.js 20 or newer", 2)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for path, text in files.items():
            common.write(Path(folder, KIT, path), text)
        Path(folder, ".git").mkdir()  # a guard looks for the top of its project
        common.write(Path(folder, "package.json"), {"type": "module"})  # an older Node guesses wrong without it
        done = common.run([node, "--input-type=module", "-e", LOAD, Path(folder, KIT, "guard"), *guards], 60, cwd=folder)
    if done.returncode or done.stdout.strip():
        common.refuse(f"a guard does not load: {done.stdout or done.stderr}", "repair it in the kit")


def _guards(paths):
    return sorted(m[1] for path in paths if (m := re.fullmatch(r"guard/([^/]+)\.js", path)))


def _stub(name):
    return f"{common.engine().OWN['guarded'][0]}{name}.js"


def _stubs(paths, text):
    """{path: text} of the stub of each guard in `paths`."""
    return {_stub(guard): (text or "").replace("GUARD", guard) for guard in _guards(paths)}


def _clash(top, files, old):
    """What the copy would overwrite and the kit did not write: other content than the old copy's and the new one's."""
    have = (old or {"files": {}})["files"]
    out = [KIT + path for path, text in files.items() if not _fine(top / KIT / path, have.get(path), _hash(text))]
    was = _stubs(have, common.read(top / STUB)) if old else {}
    out += [path for path, text in _stubs(files, files["deploy/stub.js"]).items()
            if not _fine(top / path, _hash(was.get(path, text)), _hash(text))]
    if not old:  # later on `kit roles` answers for its files
        out += common.engine().foreign_agents(_roles(files))
        if _unignored(top) and _ask(top, "status", "--porcelain", "--", ".gitignore"):
            out.append(".gitignore")
    return out


def _roles(files):
    return {**json.loads(files["roles/roles.json"])["roles"], **(common.settings()["roles"] or {})}


def _fine(path, *known):
    return not path.exists() or path.is_file() and _hash(path.read_bytes()) in known


def _unignored(top):
    """Lines `.gitignore` lacks: work files and Python's own would make `main` dirty, and a dirty `main` stops a merge."""
    return [line for line, probe in ((".work/", ".work/x"), ("__pycache__/", KIT + "__pycache__/x.pyc"))
            if _ask(top, "check-ignore", "-q", probe) is None]


def _edited(top, man):
    """The kit's files in this checkout that are not what the manifest says: changed, gone or added."""
    want = {KIT + path: hash_ for path, hash_ in man["files"].items()}
    have = (_ask(top, "ls-files", "-co", "--exclude-standard", "-z", "--", KIT) or "").split("\0")
    want.update({path: _hash(text) for path, text in _stubs(man["files"], common.read(top / STUB)).items()})
    return [path for path in {*want, *have} - {"", MANIFEST}
            if not (top / path).is_file() or _hash((top / path).read_bytes()) != want.get(path)]


# Writing

def _put(tree, manifest, files, old):
    """Writes the copy into `tree`: the paths to commit. Killed at any point, a second run finds its own files."""
    was = (old or {"files": {}})["files"]
    out = [MANIFEST]
    for path, text in files.items():
        common.write(tree / KIT / path, text)
        out.append(KIT + path)
    common.write(tree / MANIFEST, manifest)
    for path, text in _stubs(files, files["deploy/stub.js"]).items():  # last: a running OpenCode loads one at once
        common.write(tree / path, text)
        out.append(path)
    for path in [_stub(g) for g in set(_guards(was)) - set(_guards(files))] + [KIT + p for p in set(was) - set(files)]:
        (tree / path).unlink(missing_ok=True)
        out.append(path)
    # The tree's own copy writes the agent files: in a lane `kit` would hand over to main's older one.
    _inside(tree, "kit.main_copy = lambda: None\nsys.exit(kit.main(['roles', 'gen']))", "kit roles gen")
    agents = common.engine().OWN["generated"][0]
    return out + [f"{agents}{file.name}" for role in _roles(files) for file in (tree / agents).glob(f"{role}.*")]


def _inside(tree, code, what):
    """Runs a line of Python on the copy in `tree`."""
    code = f"import sys\nsys.path.insert(0, {str(tree / KIT)!r})\nimport common, kit\n{code}"
    done = common.run([sys.executable, "-I", "-X", "utf8", "-c", code], 300, cwd=tree)
    if done.returncode:
        common.refuse(f"{what}: {(done.stderr or done.stdout).strip()[-600:]}", "repair it, then run this again")


def _commit(tree, paths, text):
    there = [p for p in paths if (tree / p).exists() or _ask(tree, "ls-files", "--error-unmatch", "--", p) is not None]
    common.git("add", "-f", "-A", "--", *there, cwd=tree)
    if _ask(tree, "diff", "--cached", "--quiet", "--", *there) is None:
        common.git("commit", "-q", "-m", text, "--", *there, cwd=tree)  # the paths keep what he has staged out of it


def _first(top, manifest, files):
    if _ask(top, "rev-parse", "-q", "--verify", "MERGE_HEAD") is not None:
        common.refuse(f"a merge is open in {top}", "finish it, then run this again")
    paths = _put(top, manifest, files, None)
    for path in (".kit/kit.json", ".kit/ci.json"):
        if not (top / path).exists():
            common.write(top / path, {})
            paths.append(path)
    if lines := _unignored(top):
        old = common.read(top / ".gitignore") or ""
        common.write(top / ".gitignore", old + ("\n" if old and not old.endswith("\n") else "") + "\n".join(lines) + "\n")
        paths.append(".gitignore")
    _commit(top, paths, f"Add the kit {manifest['version']} ({manifest['from'][:7]}).")
    try:
        _inside(top, "try:\n    common.engine().timer()\nexcept common.Refused as e:\n    sys.exit(e.why)", "the 5-minute timer")
        if gone := common.engine().guards():
            print(f"KIT guard not loaded: {', '.join(gone)}; restart OpenCode, then kit status", file=sys.stderr)
    except common.Refused as e:  # the copy stands; `kit start` makes the timer too
        print(f"kit: {e.why}; it is made at the first kit start", file=sys.stderr)
    return ""


def _batch(kit, manifest, old, files):
    version, sha = manifest["version"], manifest["from"]
    name, n = f"kit-{version}-{sha[:7]}", 1
    while (record := common.read(common.work() / name / "batch.json")) and record["tree"] and not Path(record["tree"]).is_dir():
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
    _commit(tree, _put(tree, manifest, files, old), f"Take the kit to {version} ({sha[:7]}).")
    log = [_ask(kit, "log", "--no-merges", "--format=- %h %s", "-n", "60", f"{a}..{b}", "--", "core") or ""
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
