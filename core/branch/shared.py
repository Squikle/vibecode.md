"""What two or more commands of `branch/` need."""
import contextlib
import os
import re
import subprocess
import sys
import stat
import tempfile
import types
from datetime import datetime
from pathlib import Path

import common
from branch import records, state

GIT = (2, 38)  # the first with `merge-tree --write-tree`
GIT_S = 120  # seconds for one git command
SHOWN = 5  # names of files in one refusal
LONE = state.LONE
MARK = b"# kit: a link in its lanes; this line goes with the last one"
MAIN = "refs/heads/main"
OPEN = {"MERGE_HEAD": "merge", "CHERRY_PICK_HEAD": "cherry-pick", "REVERT_HEAD": "revert", "rebase-merge": "rebase",
        "rebase-apply": "rebase"}
ENDS = {"rebase-apply/applying": "am", **OPEN}  # git switches no branch while one of these is open
HOLDS = {"rebase-merge/head-name": MAIN, "rebase-apply/head-name": MAIN, "BISECT_START": "main"}  # `main`, for its end
LITTER = (".ds_store", "thumbs.db", "desktop.ini")  # the system writes them by itself


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def folder(batch: str) -> Path:
    return common.work() / batch


def whose(batch: str) -> None:
    """From here on this process works in the repository that the job is of: its record says which, and nothing else does."""
    common.OF = (records.whole(folder(batch) / "batch.json", "batch") or {}).get("of")


def need(batch: str, broken=False) -> dict:
    """The batch. One with a record that cannot be read is refused; `broken`: only when `batch.json` is that record."""
    whose(batch)
    found = state.of(batch)
    if not found or found["id"] != batch:  # Windows finds `a` for `A`
        common.refuse(f"no batch {batch}", "kit batch lists them")
    if found["below"] == "stopped" and not (broken and found["batch"]):
        gone = not (folder(batch) / "batch.json").exists()
        common.refuse(found["stop"]["why"], "put it back; if that cannot be, ask the owner: moving that folder away also takes the job and their wishes in it off the board" if gone else
                      "correct that file, then run this again")
    return found


def git(*args, cwd=None, env=None, wait=GIT_S):
    """git with its exit code left to the caller; from the main checkout unless `cwd` says where. With long paths: without
    them git on Windows does not list a file on a path of over 259 signs, and the kit would take it for not there. With what the
    first commit brought: a setting of the user's can leave that out of the log, and a key or a rule in it would not be seen."""
    return common.run(["git", "-c", "core.quotepath=off", "-c", "core.fsmonitor=false", "-c", "core.longpaths=true", "-c", "log.showRoot=true", *args], wait,
                      cwd=cwd or common.main_checkout(), env=env)


def told(*args, cwd=None, env=None) -> str:
    """What git prints. Its failure is a refusal: it must never read as "nothing there"."""
    done = git(*args, cwd=cwd, env=env)
    if done.returncode:
        common.refuse(f"git {args[0]} in {cwd or common.main_checkout()}: {said(done)}", "see git's message")
    return done.stdout


def blob_bytes(blob: str) -> bytes:
    """Byte for byte: `common.run` would give it other line ends."""
    done = subprocess.run(["git", "cat-file", "blob", blob], cwd=common.main_checkout(), stdin=subprocess.DEVNULL, capture_output=True,
                          timeout=GIT_S, creationflags=common.FLAGS if common.WIN else 0)
    if done.returncode:
        common.refuse(f"git cat-file blob {blob[:12]}: {done.stderr.decode('utf-8', 'replace').strip()}", "see git's message")
    return done.stdout


def sha(ref: str, cwd=None) -> str | None:
    done = git("rev-parse", "-q", "--verify", f"{ref}^{{commit}}", cwd=cwd)
    return done.stdout.strip() if done.returncode == 0 else None


def within(commit: str, ref: str) -> bool:
    """Does `ref` hold `commit`? A git that failed has not said no."""
    done = git("merge-base", "--is-ancestor", commit, ref)
    if done.returncode not in (0, 1):
        common.refuse(f"git merge-base {commit[:12]} {ref}: {said(done)}", "see git's message, then run this again")
    return done.returncode == 0


def in_main(commit: str) -> bool:
    return within(commit, "refs/heads/main")


def tip(b: dict) -> str | None:
    """The commit a job stands at: that of its folder. Without one: what `kit drop` kept, else what was ready last."""
    if b["batch"] and (head := state.head(b["batch"])):
        return head
    path = state.bundle(b["id"])
    rows = git("bundle", "list-heads", path).stdout.splitlines() if path.is_file() else []
    last = [x.split()[0] for x in rows if not x.endswith(LONE)][:1] or [(records.whole(folder(b["id"]) / "ready.json", "ready") or {}).get("head")]
    return sha(last[0]) if last[0] else None


def kit(*args, timeout: float = 300, cwd=None):
    """Another part's command, by the copy in `home()`. It starts no tick of its own: the caller ends with one."""
    return common.run([*common.kit_cmd(), *args], timeout, cwd=cwd or common.home(),
                      env={**os.environ, "KIT_TICK": "1"})


def of() -> list[str]:
    """What `kit gate` is told of a job on vibecode: a gate of its own."""
    return ["--of", common.OF] if common.OF else []


def part(name: str) -> bool:
    """That part of the kit stands in the copy that `kit` runs. One that does not is left out, and all goes on without it."""
    return (Path(common.kit_cmd()[-1]).parent / name / "cli.py").is_file()


def said(done) -> str:
    """The refusal or the last line of a command that failed."""
    lines = [x.strip() for x in (done.stderr + "\n" + done.stdout).splitlines() if x.strip()]
    return next((x for x in lines if x.startswith("gate:")), lines[-1] if lines else f"exit {done.returncode}")


def tick() -> None:
    """The last act of each command that wrote a record: what went on is noted, and the next step does not wait for the clock."""
    from branch import steps  # it needs this file
    for lost in steps.note():
        print(f"kit: {lost}", file=sys.stderr)
    if not os.environ.get("KIT_TICK"):
        common.detach([*common.kit_cmd(), "tick", "once"], cwd=common.home())


def names(files) -> str:
    files = list(files)
    more = f" and {len(files) - SHOWN} more" if len(files) > SHOWN else ""
    return ", ".join(files[:SHOWN]) + more


def modern_git() -> None:
    text = git("version", cwd=Path.cwd()).stdout
    found = re.search(r"(\d+)\.(\d+)(\.\d+)*", text)
    if not found or (int(found[1]), int(found[2])) < GIT:
        common.refuse(f"git {found[0] if found else text.strip()} cannot compose a merge",
                      "ask the owner before you install git 2.38 or newer (macOS: brew install git)")


def compose(ours: str, theirs: str) -> tuple[str, list[str]]:
    """(tree, files in conflict) of a merge that touches no checkout. git exits 1 for a conflict and for a commit it
    does not have: only the first names a tree. Rows that both added to one list are no conflict (`union.py`)."""
    done = git("-c", "merge.renormalize=true", "merge-tree", "--write-tree", "-z", ours, theirs)
    tree, *rest = done.stdout.split("\0")
    if done.returncode not in (0, 1) or not re.fullmatch(r"[0-9a-f]{40,64}", tree):
        common.refuse(f"git merge-tree {ours[:12]} {theirs[:12]}: {said(done)}", "see git's message")
    if not done.returncode:
        return tree, []
    clash = {}
    for row in rest[:rest.index("")]:
        (mode, blob, stage), name = row.split("\t", 1)[0].split(), row.split("\t", 1)[1]
        clash.setdefault(name, {})[int(stage)] = mode, blob
    from branch import union
    return union.settle(tree, clash)


def hook(name: str):
    """A function of `.kit/profile.py`, or None."""
    path = common.home() / ".kit" / "profile.py"
    if not path.is_file():
        return None
    module = types.ModuleType("kit_profile")
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), path, "exec"), module.__dict__)  # an import would write a cache beside it
    return getattr(module, name, None)


# --- the main checkout: is `main` checked out there, and what brings it back

def elsewhere() -> str:
    """What the main checkout stands at when he has switched it: git moves whatever is checked out there."""
    ref = git("symbolic-ref", "-q", "HEAD", cwd=_place()).stdout.strip()
    return "" if ref == MAIN else ref.removeprefix("refs/heads/") or "a detached HEAD"


def refuse_elsewhere() -> None:
    if where := elsewhere():
        common.refuse(f"{_place()} stands at {where}: {_way_back()}", "whoever switched it, or began what is open there, does that, else the owner; then run this again", 3)


def _place() -> Path:
    """The main checkout. While `main` is checked out nowhere: the worktree in the middle of a rebase or a bisect of it,
    as git gives it to no other one, else the main tree."""
    try:
        return common.main_checkout()
    except common.Refused:
        tree = common.main_tree()
        if not sha(MAIN, tree):  # there is no such branch: that refusal has a way out of its own
            raise
        own = tree / told("rev-parse", "--git-common-dir", cwd=tree).strip()
        for at in own.glob("worktrees/*"):
            if any((common.read(at / name) or "").strip() == held for name, held in HOLDS.items()):
                return (at / (at / "gitdir").read_text("utf-8").strip()).resolve().parent
        return tree


def _way_back() -> str:
    """To `main` in that place, by what git lets through there: lines to be pasted, in PowerShell as in sh."""
    place = _place()
    there = f'git -C "{place.as_posix()}"'
    is_open = (what for path, what in zip(inside(*ENDS, tree=place), ENDS.values()) if path.exists())
    if what := next(is_open, None):
        # not `--abort`: it drops what he has resolved
        return f"end the {what} ({there} {what} --continue, once it is resolved), then {leave(place)}"
    with contextlib.suppress(common.Refused):  # past the cache: that answer is from before he switched
        return f"main is checked out in {common._on_main.__wrapped__(common.main_tree())} now"
    if f"branch {MAIN}" in told("worktree", "list", "--porcelain", cwd=place).splitlines():  # its folder is gone
        return f"tell the owner: the folder that had `main` is gone. In a terminal they run {there} worktree prune, which drops the staged work of every worktree whose folder is away just now; then {leave(place)}"
    return leave(place)


def leave(place: Path) -> str:
    """`switch main`. From a detached HEAD a branch first: he may commit there also after he has read this. A rebase of a
    branch goes back to that one by itself."""
    there, named = f'git -C "{place.as_posix()}"', inside("rebase-merge/head-name", "rebase-apply/head-name", tree=place)
    new = None if any((common.read(x) or "").startswith("refs/heads/") for x in named) else common.unnamed(place)
    return f"{there} switch -c {new}, then " * bool(new) + f"{there} switch main"


def inside(*names: str, tree: Path | None = None) -> list[Path]:
    """Files of git's own for the main checkout, or for `tree`."""
    main = tree or common.main_checkout()
    asked = (x for name in names for x in ("--git-path", name))
    return [main / x for x in told("rev-parse", *asked, cwd=main).splitlines()]


# --- a lane's folder

def lane(batch: str) -> Path:
    return common.home() / "jobs" / batch


def stands(batch: str, tree: Path, commit: str | None = None) -> None:
    """A refusal when the lane is gone, or its folder has no `.git` of its own any more, as a drop leaves it that was stopped
    half way: git in it would speak for the project around it."""
    if not tree.is_dir():
        common.refuse(f"the lane {tree} is gone", f"git worktree add -f -f --detach {tree} {commit or '<its commit>'}")
    if not (tree / ".git").exists():
        common.refuse(f"{tree} is no lane any more, git's own file is not in it", f'the coordinator runs kit drop {batch} --keep-branch "<why>"')


def is_junction(path) -> bool:
    """A Windows junction (`Path.is_junction` is 3.12's)."""
    try:
        return getattr(os.lstat(path), "st_reparse_tag", 0) == stat.IO_REPARSE_TAG_MOUNT_POINT
    except (OSError, AttributeError):
        return False


def is_link(path) -> bool:
    return os.path.islink(path) or is_junction(path)


def link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":  # a junction needs no admin right and no developer mode, a symlink does
        import _winapi
        try:
            _winapi.CreateJunction(str(src), str(dst))  # by no shell: `cmd` reads the `&` in a path as its own
        except OSError as e:
            common.refuse(f"no junction {dst}: {e}", "see the system's message")
    else:
        os.symlink(src, dst, target_is_directory=True)


def _rules() -> Path:
    return Path(told("rev-parse", "--path-format=absolute", "--git-path", "info/exclude").strip())


def _kept_out(rows: list[bytes]) -> dict[int, str]:
    """{the row of its `MARK`: a link the kit named in git's list}"""
    return {n: rows[n + 1].strip().removeprefix(b"/").decode("utf-8", "surrogateescape")
            for n in range(len(rows) - 1) if rows[n].strip() == MARK}


def keep_out(tree: Path | None = None, links=()) -> None:
    """`git add -A` must not commit a link: one that no rule names gets a line in git's own list of this repository.
    With the last lane that has the link, the line goes: a real folder there would stay hidden. The other lines are his
    and stay byte for byte, in whatever encoding. Under `lock("start")`."""
    path = _rules()
    old = path.read_bytes() if path.is_file() else b""
    rows = old.splitlines(keepends=True)
    listed = told("worktree", "list", "--porcelain", "-z").split("\0")
    lanes = [Path(x[9:]) for x in listed if x.startswith("worktree ")]
    gone = {n for n, name in _kept_out(rows).items() if not any(is_link(x / name) for x in lanes)}
    text = b"".join(row for n, row in enumerate(rows) if not {n, n - 1} & gone)
    for name in links:
        if git("check-ignore", "-q", name, cwd=tree).returncode == 1:
            text += b"\n" * (not text.endswith(b"\n") and text != b"") + MARK + b"\n/" + name.encode("utf-8") + b"\n"
    if text != old:
        path.parent.mkdir(exist_ok=True)
        temp = path.with_name("exclude.kit")
        temp.write_bytes(text)
        common._again(lambda: os.replace(temp, path), path)


def dirty(tree: Path, *more) -> list[str]:
    """Changed, staged and untracked files, also those git was told to keep quiet about. A staged rename is its new
    name, and both names with `--no-renames`."""
    found = [name for _, name in status(tree, *more)]
    quiet = {x[2:] for x in told("ls-files", "-v", "-z", cwd=tree).split("\0") if x[:1] == "S" or x[:1].islower()}
    if quiet:  # marked `skip-worktree` or `assume-unchanged`: git does not look at them
        found += [x for x in unsaved(tree, sha("HEAD", tree)) if x in quiet and x not in found]
    return found


def hidden(tree: Path, commit: str) -> list[str]:
    """What `commit` lacks and no .gitignore names: only a personal list, `core.excludesFile` or `info/exclude`, keeps
    it out of `dirty` and `unsaved`."""
    with _beside(tree, commit) as env:
        rows = told("ls-files", "-z", "--others", "--exclude-per-directory=.gitignore", "--", ".",
                    *_no_links(tree), cwd=tree, env=env).split("\0")
    return [x for x in rows if x and x.rsplit("/", 1)[-1].casefold() not in LITTER]


def ignored(tree: Path, commit: str) -> tuple[list[str], list[str]]:
    """(each file in `tree` that a .gitignore names, the files of `commit`)"""
    with _beside(tree, commit) as env:
        rows = told("ls-files", "-z", "--others", "--ignored", "--exclude-per-directory=.gitignore", "--", ".",
                    *_no_links(tree), cwd=tree, env=env).split("\0")
        return [x for x in rows if x], told("ls-files", "-z", cwd=tree, env=env).split("\0")[:-1]


def refuse_open(tree: Path, files, why: str, fix: str, code=1) -> None:
    """Refuse for `files`, which are not committed. Nobody can commit one that differs in its line ends alone: git calls
    it changed and finds nothing in it. For such a one: the line that frees it. Never `git restore`, which would take a
    real edit that comes meanwhile."""
    ends = _line_ends(tree, files)
    rest, said = [x for x in files if x not in ends], ""
    if ends:
        said = (f"only line ends differ in {names(ends)}, so there is nothing to commit. To go on: "
                f'git -C "{tree.as_posix()}" add -- ' + " ".join(f'"{x}"' for x in ends[:SHOWN]))
    if not rest:
        common.refuse(said, "then run this again", code)
    common.refuse(f"{why}: {names(rest)}" + f". O{said[1:]}" * bool(ends), fix, code)


def _line_ends(tree: Path, files) -> list[str]:
    changed = {name for code, name in status(tree, "--no-renames") if code == " M"}
    if not changed.intersection(files):
        return []
    done = git("-c", "diff.autoRefreshIndex=true", "diff", "--name-only", "-z", "--no-renames", "--ignore-submodules=none", cwd=tree)
    real = changed if done.returncode else set(done.stdout.split("\0"))
    return [x for x in files if x in changed - real and not set(x) & set('"$`\\')]  # those would not outlive a shell


def unsaved(tree: Path, commit: str) -> list[str]:
    """The files in `tree` that `commit` does not hold just so. Not a missing one, nor an ignored one."""
    with _beside(tree, commit) as env:
        return [name for code, name in status(tree, "--no-renames", env=env) if code[1] not in " D"]


@contextlib.contextmanager
def _beside(tree: Path, commit: str):
    """The settings for a git that compares `tree` with `commit`, and asks neither the lane's index nor its `.git`: a
    killed git leaves half of them, or none."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as own:
        env = {**os.environ, "GIT_DIR": told("rev-parse", "--path-format=absolute", "--git-common-dir").strip(),
               "GIT_WORK_TREE": str(tree), "GIT_INDEX_FILE": str(Path(own) / "index")}
        told("read-tree", "--no-sparse-checkout", commit, cwd=tree, env=env)
        rules = told("ls-files", "-z", "--", ":(glob)**/.gitignore", cwd=tree, env=env).split("\0")
        if gone := [x for x in rules if x and (tree / x).parent.is_dir() and not (tree / x).exists()]:
            told("update-index", "--skip-worktree", "--", *gone, cwd=tree, env=env)  # read from the index then
        yield env


def _no_links(tree: Path) -> list[str]:
    """A link the kit made is no file of the lane: `folder/` in .gitignore misses a symlink. Also one that the project
    has taken out of its settings since."""
    path = _rules()
    kept = _kept_out(path.read_bytes().splitlines()).values() if path.is_file() else ()
    names = {*common.settings()["links"], *kept}
    return [f":(exclude){x}" for x in sorted(names) if is_link(tree / x)]


def status(tree: Path, *more, env=None) -> list[tuple[str, str]]:
    """(git's two letters, the name) of each file, whatever the user's settings hide."""
    out, rows = [], iter(told("status", "--porcelain", "-z", "--untracked-files=normal", "--ignore-submodules=none",
                              *more, "--", ".", *_no_links(tree), cwd=tree, env=env).split("\0"))
    for row in rows:
        if not row:
            continue
        if set(row[:2]) & set("RC"):
            next(rows, None)  # the old name
        out.append((row[:2], row[3:]))
    return out
