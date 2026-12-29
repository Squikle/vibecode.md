"""What stands in a project: the kit's files on disk and in `HEAD`, against the kit's own commits. `kit status`."""
import contextlib
import functools
import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path

import common

KIT, CORE = "tools/kit/", "core/"  # the copy in a project, and where it comes from
MANIFEST = KIT + "manifest.json"
CLOCK_S = 15 * 60  # as `OLD` in `guard/alarm.js`
TEMP = r"\.(.+)\.[0-9a-f]{8}\.tmp"  # what `common.write` leaves when it is killed
CALL = f"{'python' if common.WIN else 'python3'} -I -X utf8 "
MARK = b"// Written by `kit deploy`"  # how each stub begins
SIGN = MARK.decode() + """: loads the sign of `view/mark/`. It is an extra, so without it nothing is said.
let sign = { id: "vibecode.mark", setup() {} }
try {
  sign = (await import("../../../tools/kit/view/mark/sign.tsx")).default
} catch {}
export default sign
"""


def status(project=None):
    top = enter(project or common.project())
    own = next(releases(top), None) if is_kit(top) else None
    top = hidden(top) or top
    head = in_head(top)
    if man := on_disk(top) or committed(top):
        odd, paths = compare(top, man)
        line = _against(_kit(), man, own)
    elif is_kit(top):  # it runs `core/` as it stands
        odd, paths = [line[3:] for line in common.git("status", "--porcelain", "--", CORE, cwd=top).splitlines()], []
        line = f"KIT {common.read(top / CORE / 'VERSION').strip()} in sync"
    elif odd := (listed(top, KIT) | marked(top)) - set(head):  # a first deploy was cut off before its manifest
        print(f"KIT not committed: {names(odd)}")
        return 1
    else:
        common.refuse(f"no kit in {top}", f"kit deploy {top}")
    late = [] if odd else unsaved(top, head, paths) + (extras(top, head) if man else [])
    print(f"KIT edited: {names(odd)}" if odd else f"KIT not committed: {names(late)}" if late else line)
    for name, his in common.machines().items() if top == common.home() else ():
        print(f"KIT the coordinator may set up {name}, by the owner's words of {his['at'][:10]}: \"{' '.join(his['words'].split())[:160]}\" (back: the coordinator runs kit owner yes live.{name} --drop)", flush=True)
    if man and top == common.home() and top.name == common.HIDDEN:
        from deploy import changed
        changed.show(top, odd)
    dead = top == common.home() and _running()
    return 1 if odd or late or dead else 0


def _running():
    """What the open coding tool lacks, and since when the clock in it stands still. A look starts nothing, so a closed one is only named."""
    try:
        up = common.engine().runs()
    except common.Refused as e:
        print(f"kit: the guards were not looked at: {e}", file=sys.stderr)
        return []
    if not up:
        print("KIT the coding tool is closed: its guards were not looked at, and the clock stands still until it is open again", flush=True)
        return []
    kit = common.work() / "kit"
    with contextlib.suppress(OSError, ValueError, TypeError):
        last = (common.read(kit / "state.json") or {}).get("last_ok")
        since = datetime.fromisoformat(last).timestamp() if last else (kit / "source.json").stat().st_mtime  # that file: the last deploy here
        if time.time() - since > CLOCK_S:
            print(f"KIT clock {'stands still' if last else 'never ran'} since {datetime.fromtimestamp(since):%Y-%m-%d %H:%M}: kit tick once says what is wrong", flush=True)
    return unguarded()


def unguarded():
    """The guards the running coding tool does not have, said aloud. The trial before a deploy cannot see them all: a
    guard may call what this version of the tool does not know."""
    try:
        gone = common.engine().guards(["home-out"])
    except common.Refused as e:
        print(f"kit: the guards were not looked at: {e}", file=sys.stderr)
        return []
    if "home-out" in gone:  # no guard: the chats go on without it
        gone.remove("home-out")
        print("KIT home-out not loaded: the owner's own rule files and skills reach this project's chats; tell the owner: a restart of the coding tool loads it, and cuts every agent; then kit status", flush=True)
    if gone:
        print(f"KIT guard not loaded: {', '.join(gone)}", flush=True)
        print("kit: tell the owner: a restart of the coding tool loads them, and cuts every agent; then kit status. Named again: the guard does not fit this version of the tool; repair "
              "it in the kit, then the coordinator runs kit deploy <the project's folder>. While git-guard or outside is named, shell and edits are refused", file=sys.stderr)
    return gone


def _against(kit, man, newest=None):
    """How a copy that equals its manifest stands to the kit, or to its release `newest`. Only `in sync` and `behind` prove it to be a
    commit of the kit's branch: whoever edits a file can write a manifest that fits."""
    version = man["version"]
    if why := _doubt(kit, man):
        return f"KIT {version} not proven: {why}"
    tip = texts(kit, last := _last(kit, newest or _branch(kit)))
    if {path: hashed(text) for path, text in tip.items()} == man["files"]:
        return f"KIT {version} in sync"
    newest = tip["VERSION"].strip()
    return f"KIT {version} behind {newest}{f'-{last[:7]}' if newest == version else ''}"


def _doubt(kit, man):
    """Why this manifest is not proven to be the list of a commit on the kit's branch; "" when it is."""
    if not kit:
        return "the kit's folder is not known here, `kit deploy` notes it"
    branch, sha = _branch(kit), man["from"]
    if ask(kit, "merge-base", "--is-ancestor", sha, branch) is None:
        return f"{sha[:7]} is not on the kit's {branch}"
    if {path: hashed(text) for path, text in texts(kit, sha).items()} != man["files"]:
        return f"its files are not those of {sha[:7]}"
    return ""


def foreign(top, commit, paths):
    """Those of `paths` that are, at `commit`, not as a commit on the kit's branch has them. An update brings none."""
    kit, man = _kit(), _manifest(ask(top, "show", f"{commit}:{MANIFEST}") or "")
    if not man or _doubt(kit, man):
        return paths
    files, there = texts(kit, man["from"]), in_head(top, commit)
    want = {**{KIT + path: text for path, text in files.items()}, **(loads := stubs(files, files.get("deploy/stub.js")))}
    paths = [*paths, *(path for path in loads if MANIFEST in paths and path not in paths)]  # of a guard that is new, nothing stood there before
    return [path for path in paths if path != MANIFEST and (
        there.get(path) not in blobs(want[path].encode("utf-8")) if path in want else ask(top, "cat-file", "-e", f"{commit}:{path}") is not None)]


def enter(project):
    """The top of the project, and the current folder from here on: `common` and the engine look at that one."""
    at = Path(project).resolve()
    at = at.parent if at.name == common.HIDDEN else at
    if not at.is_dir():
        common.refuse(f"no folder {at}", "name the project's folder", 2)
    top = common.root(at)
    if top != at:
        common.refuse(f"{at} is not the top of its repository", f"name {top}", 2)
    os.chdir(top)
    return top


def hidden(top):
    """The folder of ours in this project, and from here on the current one, for `common` too. None: there is none yet."""
    at = top / common.HIDDEN
    if os.path.lexists(at) and (at.is_symlink() or not at.is_dir() or at.resolve() != at or any(at.iterdir()) and not (at / ".git").is_dir()):
        common.refuse(f"{at} is there and is not the kit's", "ask the owner before you move or rename it, then run this again")
    if held := ask(top, "ls-files", "--", f":(icase){common.HIDDEN}"):
        common.refuse(f"git holds {names(held.splitlines())} of this project, where the kit's own folder belongs", "the owner asks in their own `build` chat to take that out of the project's git, then run this again")
    if not common.has_git(at):
        return None
    common.HOME = at
    os.chdir(at)
    return at


def mine(at, now=False):
    """Was the hidden folder `at` made on this computer? A word in its git folder says so, which one that came with a project cannot know."""
    here = at / ".git" / "vibecode-mine"
    if now:
        common.write(here, word := secrets.token_hex(32))
        common.yes("made", word, now)
    return here.is_file() and here.resolve() == here and common.yes("made", common.read(here))  # no link to another one's


def is_kit(top):
    return (top / CORE / "deploy/stub.js").is_file()


def releases(kit):
    """The tags of its versions that hold `core/`, the newest first. A beta is none: those before 3.0.0 know no hidden folder. Nor is
    a tag beside the kit's branch: nobody has merged that commit."""
    for tag in common.git("tag", "--list", "v[0-9]*", "--merged", _branch(kit), "--sort=-v:refname", cwd=kit).split():
        if re.fullmatch(r"v\d+(\.\d+)*", tag) and has(kit, f"refs/tags/{tag}", CORE + "kit.py"):
            yield f"refs/tags/{tag}"


def released(top, where):
    """What `--from` may name for the kit's own repository: it works with a released copy, for its `core/` is what is being changed there."""
    tags = list(releases(_kit() or top))
    if (tag := f"refs/tags/{where}") in tags:
        return tag
    common.refuse(f"{top} is the kit itself: it takes a released copy only, not the core/ that is worked on there",
                  f"--from {tags[0].rsplit('/', 1)[1]}" if tags else "name another project", 2)


def ask(cwd, *args):
    """What git prints, or None when it says no."""
    done = common.run(["git", *args], 60, cwd=cwd)
    return None if done.returncode else done.stdout.strip()


def born(top):
    """Is there a commit at all?"""
    return ask(top, "rev-list", "-n", "1", "--all") != ""


def has(top, tree, path):
    """Is this file in that commit? Asked before something is written or removed: a killed git may end with 1, as a "no" of
    `cat-file -e` does, and here it is a refusal."""
    return bool(common.git("ls-tree", "--name-only", tree, "--", path, cwd=top))


def hashed(text):
    data = text.encode("utf-8") if isinstance(text, str) else text
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def names(paths):
    paths = sorted(paths)
    return ", ".join(paths[:8]) + (f" and {len(paths) - 8} more" if len(paths) > 8 else "")


# What stands there

def _written():
    """Where the kit writes."""
    own = common.engine().OWN
    return "tools", own["guarded"][0], *own["generated"], ".gitignore", ".kit", *ALONG


def in_head(top, commit="HEAD"):
    """{path: blob} of what is committed where the kit writes."""
    rows = ask(top, "ls-tree", "-r", "-z", commit, "--", *_written())
    return {row.split("\t", 1)[1]: row.split()[2] for row in (rows or "").split("\0") if row}


def staged(top):
    """The same of the index: what his next commit would hold."""
    rows = ask(top, "ls-files", "-s", "-z", "--", *_written())
    return {row.split("\t", 1)[1]: row.split()[1] for row in (rows or "").split("\0") if row}


def _manifest(text):
    with contextlib.suppress(ValueError):
        man = json.loads(text)
        return man if isinstance(man, dict) and {"version", "from", "files"} <= set(man) else None


def committed(top):
    """The manifest in `HEAD`; None: there is none, or it is no manifest of the kit."""
    return _manifest(ask(top, "show", f"HEAD:{MANIFEST}") or "")


def on_disk(top):
    path = top / MANIFEST
    return _manifest(path.read_bytes().decode("utf-8", "replace")) if path.is_file() else None


def blobs(data):
    """The names git may have for this content: a checkout may turn LF into CRLF."""
    data = data.replace(b"\r\n", b"\n")
    return [kind(b"blob %d\0" % len(x) + x).hexdigest() for x in (data, data.replace(b"\n", b"\r\n"))
            for kind in (hashlib.sha1, hashlib.sha256)]


def stub_path(name):
    return f"{common.engine().OWN['guarded'][0]}{name}.js"


def guards(paths):
    return sorted(m[1] for path in paths if (m := re.fullmatch(r"guard/([^/]+)\.js", path)))


def stubs(paths, text):
    """{path: text} of the stub of each guard in `paths`, and of the sign."""
    sign = {common.engine().OWN["guarded"][0] + "vibecode-mark/tui.tsx": SIGN} if "view/mark/sign.tsx" in paths else {}
    return {**{stub_path(name): (text or "").replace("GUARD", name) for name in guards(paths)}, **sign}


def marked(top):
    """The stubs in this checkout, whichever version wrote them."""
    folder = top / common.engine().OWN["guarded"][0]
    return {at.relative_to(top).as_posix() for at in (*folder.glob("*.js"), *folder.glob("vibecode-mark/*"))
            if at.is_file() and at.read_bytes().startswith(MARK)}


def listed(top, folder):
    """What lies in a folder of this checkout, less what git ignores and Python's own."""
    rows = common.git("ls-files", "-co", "--exclude-standard", "-z", "--", folder, cwd=top).split("\0")  # no answer is not "nothing"
    return {path for path in rows if path and "__pycache__" not in path.split("/")}


def inside(tree, code, what):
    """What a piece of Python prints that runs on the copy in `tree`."""
    code = f"import sys\nsys.path.insert(0, {str(tree / KIT)!r})\nimport common, kit\nkit.main_copy = lambda: None\n{code}"
    done = common.run([sys.executable, "-I", "-X", "utf8", "-c", code], 300, cwd=tree, env={**os.environ, "KIT_TICK": "1"})
    if done.returncode:
        common.refuse(f"{what}: {(done.stderr or done.stdout).strip()[-600:]}", "repair it, then run this again")
    sys.stderr.write(done.stderr)
    return done.stdout


def agents(tree):
    """{path: text} of the agent files that `kit roles gen` of the copy in `tree` would write now. Nothing is written."""
    said = inside(tree, "import json\nout = {}\ncommon.write = lambda path, what: out.update({str(path): what})\n"
                  "common.engine().foreign_agents = lambda names: []\ncode = kit.main(['roles', 'gen'])\n"
                  "print(json.dumps(out))\nsys.exit(code)", "kit roles gen")
    made = tuple(common.engine().OWN["generated"])
    return {name: text for path, text in json.loads(said.splitlines()[-1]).items()
            if (name := Path(path).resolve().relative_to(tree.resolve()).as_posix()).startswith(made)}


def hooks(top):
    """The files of the git hooks that work in this project, also where git was told of another folder."""
    folder = Path(common.git("rev-parse", "--path-format=absolute", "--git-path", "hooks", cwd=top))
    return [at for at in sorted(folder.glob("*")) if at.is_file() and at.suffix != ".sample"] if folder.is_dir() else []


@contextlib.contextmanager
def trial(top, files):
    """A scratch repository with this copy and the settings of `top`: what runs there is what would run in `top`."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        tree = Path(folder).resolve() / (Path(top.parent.name) / top.name if top.name == common.HIDDEN else top.name)  # a brief may name the project
        for path, text in files.items():
            if "tests" not in path.split("/"):
                common.write(tree / KIT / path, text)
        if (top / ".kit").is_dir():
            shutil.copytree(top / ".kit", tree / ".kit")
        if (said := common.read(common.work() / "kit/owner.json")) and not common.planted():
            common.write(tree / ".work/kit/owner.json", said)
        for at in {tree, tree.parent} if top.name == common.HIDDEN else {tree}:
            common.git("init", "-q", "-b", "main", at, cwd=tree)
        yield tree


def fine(top, path, kit, text, blob):
    """May the kit write or remove this file? It is not there, or the kit wrote it: now, or a run that was cut off.
    `blob`: what is committed there."""
    at = top / path
    if not os.path.lexists(at):  # deleted, and maybe still committed
        return not blob or (ask(kit, "cat-file", "-e", blob) is not None if path.startswith(KIT) else
                            (ask(top, "cat-file", "blob", blob) or "").encode().startswith(MARK))
    if at.is_symlink() or not at.is_file():
        return False
    if path == MANIFEST:
        return on_disk(top) is not None
    data = at.read_bytes()
    if not path.startswith(KIT):
        return data.startswith(MARK)
    return hashed(data) == hashed(text or "\0") or bool(re.fullmatch(TEMP, at.name)) or any(
        ask(kit, "cat-file", "-e", blob) is not None for blob in blobs(data))


def _differ(top, want):
    return [path for path, hash_ in want.items() if not (top / path).is_file() or hashed((top / path).read_bytes()) != hash_]


def _moved(text, was, now):
    """A text that names the folder `was`, for `now`: as a brief writes it, and as JSON does, with two `\\` for each on Windows."""
    for form in Path.as_posix, lambda path: json.dumps(str(path), ensure_ascii=False)[1:-1]:
        text = text.replace(form(was), form(now))
    return text


def compare(top, man):
    """(what is not as the manifest says: changed, gone or added; every path of the kit) in this checkout."""
    copy = {KIT + path: hash_ for path, hash_ in man["files"].items()}
    plugins = stubs(man["files"], common.read(top / KIT / "deploy/stub.js"))
    want = {**copy, **{path: hashed(text) for path, text in plugins.items()}}
    odd = [*_differ(top, want), *listed(top, KIT) - {*copy, MANIFEST}, *marked(top) - set(plugins)]
    if not on_disk(top):
        odd.append(MANIFEST)
    made = {}
    if not odd:
        made = agents(top)
    elif committed(top) == man:  # this copy may not even run: the committed one says what the agent files are
        with contextlib.suppress(common.Refused), trial(top, texts(top, common.git("rev-parse", "HEAD", cwd=top), KIT)) as tree:
            made = {path: _moved(text, tree.parent, top.parent) for path, text in agents(tree).items()}
    paths = [MANIFEST, *want, *made]
    odd += _differ(top, {path: hashed(text) for path, text in made.items()})
    head, index = in_head(top), staged(top)  # an edit that is staged only goes into his next commit
    odd += [path for path in paths if path not in odd and index.get(path, head.get(path)) != head.get(path)
            and index[path] not in blobs((top / path).read_bytes())]
    return odd, paths


def unsaved(top, head, paths):
    """What the kit wrote and nobody committed: a deploy was cut off."""
    index = staged(top)  # taken out of it, his next commit would delete the file
    return [path for path in paths if (top / path).is_file() and (
        path not in index or head.get(path) not in blobs((top / path).read_bytes()))]


IGNORED = ((".work/", ".work/x"), ("__pycache__/", KIT + "__pycache__/x.pyc"), ("*.pyc", "x.pyc"),  # (a line, a file that it hides)
           (".opencode/owner-profile.md", ".opencode/owner-profile.md"), (".pi/APPEND_SYSTEM.md", ".pi/APPEND_SYSTEM.md"),  # private: the older kit's
           (".serena/", ".serena/x"), (".bt/", ".bt/x"), (".playwright-mcp/", ".playwright-mcp/x"), ("node_modules/", "node_modules/x"),
           ("test-results/", "test-results/x"), ("/jobs/", "jobs/x"))
ALONG = {  # what else a first deploy writes; an update leaves it as it is
    ".gitattributes": "* text=auto eol=lf\n*.cmd text eol=crlf\n*.bat text eol=crlf\n",  # else one line changed by an editor with CRLF is the whole file
    "eslint.config.mjs": 'export default [{ ignores: ["**"] }]\n',  # the project's own `eslint .` and `npm pack` pass over the folder
    ".npmignore": "*\n",
}


def extras(top, head):
    """The same for what only a first deploy writes, beside the copy."""
    return [path for path in (".kit/kit.json", ".kit/ci.json") if path not in head and common.read(top / path) == {}] + [
        path for path, text in ALONG.items() if path not in head and common.read(top / path) == text] + (
        [".gitignore"] if _our_lines(top, head.get(".gitignore")) else [])


def _our_lines(top, blob):
    """Do the lines of a deploy stand in `.gitignore`, uncommitted, and is nothing else new in it?"""
    path = top / ".gitignore"
    data = path.read_bytes().replace(b"\r\n", b"\n") if path.is_file() else b""
    while (last := data[data[:-1].rfind(b"\n") + 1:]) in {line.encode() + b"\n" for line, _ in IGNORED}:
        data = data[:-len(last)]
        if blob in (blobs(data) + blobs(data[:-1]) if blob else [None] if not data else []):
            return True
    return False


# The kit's side

def _kit():
    """The kit's repository on this machine. None: this copy came by `git pull`, and nobody deployed from here."""
    top = common.main_tree(common.HERE)
    if not (common.HERE / "manifest.json").is_file():
        return top
    path = Path((common.read(top / ".work/kit/source.json") or {}).get("path") or "/nowhere")
    return path if (path / ".git").exists() else None


def own_kit(where):
    """Is it the kit's clone of this machine, or a worktree of it? No folder named: a commit of that clone."""
    return not where or not Path(where).is_dir() or bool(kit := _kit()) and common.main_tree(common.root(where)) == kit.resolve()


def _branch(kit):
    for ref in ("heads/main", "heads/core", "remotes/origin/main"):  # a clone that stands on a tag has an old `main`
        if ask(kit, "cat-file", "-e", f"refs/{ref}:core/kit.py") is not None:
            return ref.split("/", 1)[1]
    common.refuse(f"no branch main or core with core/kit.py in {kit}", "--from <sha>")


def _last(kit, ref):
    """The commit that changed the kit last, seen from `ref`: the same copy always names the same one."""
    return ask(kit, "log", "-1", "--format=%H", f"{ref}^{{commit}}", "--", "core") or common.refuse(
        f"no commit {ref} with core/ in {kit}", "--from a commit of the kit, or a folder of it", 2)


@functools.lru_cache(maxsize=None)
def texts(kit, sha, base=CORE):
    """{path: text} of the kit's folder at that commit, its tests too: the gate of a job on vibecode runs them."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "core.tar"
        common.git("-c", "core.autocrlf=false", "-c", "core.eol=lf", "archive", "-o", path, sha, base, cwd=kit)
        with tarfile.open(path) as tar:
            return {m.name[len(base):]: tar.extractfile(m).read().decode("utf-8") for m in tar
                    if m.isfile()}


def source(where):
    """(the kit's repository, commit, version, files) to deploy."""
    if where and Path(where).is_dir():
        at = common.root(where)
        kit, ref = common.main_tree(at), common.git("rev-parse", "HEAD", cwd=at)
        if dirty := ask(at, "status", "--porcelain", "--", "core"):
            common.refuse(f"not committed in {at}: {names(line[2:].strip() for line in dirty.splitlines())}",
                          "whoever wrote it commits it: a copy always names its commit")
    else:
        kit = _kit() or common.refuse("the kit's folder is not known here", "--from <the kit's folder>", 2)
        ref = where or _branch(kit)
    sha = _last(kit, ref)
    files = texts(kit, sha)
    return kit, sha, files["VERSION"].strip(), files
