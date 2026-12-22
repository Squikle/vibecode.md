"""What two or more commands of `branch/` need."""
import os
import re
import stat
import tempfile
import types
from datetime import datetime
from pathlib import Path

import common
from branch import state

GIT = (2, 38)  # the first with `merge-tree --write-tree`
GIT_S = 120  # seconds for one git command
SHOWN = 5  # names of files in one refusal
LITTER = (".ds_store", "thumbs.db", "desktop.ini")  # the system writes them by itself


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def folder(batch: str) -> Path:
    return common.work() / batch


def need(batch: str, broken=False) -> dict:
    """The batch. One with a record that cannot be read is refused; `broken`: only when `batch.json` is that record."""
    found = state.of(batch)
    if not found or found["id"] != batch:  # Windows finds `a` for `A`
        common.refuse(f"no batch {batch}", "kit batch lists them")
    if found["below"] == "stopped" and not (broken and found["batch"]):
        gone = not (folder(batch) / "batch.json").exists()
        common.refuse(found["stop"]["why"], "put it back, or move that folder away" if gone else
                      "correct that file, then run this again")
    return found


def git(*args, cwd=None, env=None, wait=GIT_S):
    """git with its exit code left to the caller; from the main checkout unless `cwd` says where."""
    return common.run(["git", "-c", "core.quotepath=off", "-c", "core.fsmonitor=false", *args], wait,
                      cwd=cwd or common.main_checkout(), env=env)


def told(*args, cwd=None, env=None) -> str:
    """What git prints. Its failure is a refusal: it must never read as "nothing there"."""
    done = git(*args, cwd=cwd, env=env)
    if done.returncode:
        common.refuse(f"git {args[0]} in {cwd or common.main_checkout()}: {said(done)}", "see git's message")
    return done.stdout


def sha(ref: str, cwd=None) -> str | None:
    done = git("rev-parse", "-q", "--verify", f"{ref}^{{commit}}", cwd=cwd)
    return done.stdout.strip() if done.returncode == 0 else None


def in_main(commit: str) -> bool:
    return git("merge-base", "--is-ancestor", commit, "refs/heads/main").returncode == 0


def kit(*args, timeout: float = 300, cwd=None):
    """Another part's command, by the main checkout's copy. It starts no tick of its own: the caller ends with one."""
    return common.run([*common.kit_cmd(), *args], timeout, cwd=cwd or common.main_checkout(),
                      env={**os.environ, "KIT_TICK": "1"})


def said(done) -> str:
    """The refusal or the last line of a command that failed."""
    lines = [x.strip() for x in (done.stderr + "\n" + done.stdout).splitlines() if x.strip()]
    return next((x for x in lines if x.startswith("gate:")), lines[-1] if lines else f"exit {done.returncode}")


def tick() -> None:
    """The last act of each command that wrote a record: the next step does not wait for the clock."""
    if not os.environ.get("KIT_TICK"):
        common.detach([*common.kit_cmd(), "tick", "once"], cwd=common.main_checkout())


def names(files) -> str:
    files = list(files)
    more = f" and {len(files) - SHOWN} more" if len(files) > SHOWN else ""
    return ", ".join(files[:SHOWN]) + more


def modern_git() -> None:
    text = git("version").stdout
    found = re.search(r"(\d+)\.(\d+)(\.\d+)*", text)
    if not found or (int(found[1]), int(found[2])) < GIT:
        common.refuse(f"git {found[0] if found else text.strip()} cannot compose a merge",
                      "install git 2.38 or newer (macOS: brew install git)")


def compose(ours: str, theirs: str) -> tuple[str, list[str]]:
    """(tree, files in conflict) of a merge that touches no checkout. git exits 1 for a conflict and for a commit it
    does not have: only the first names a tree."""
    done = git("-c", "merge.renormalize=true", "merge-tree", "--write-tree", "--name-only", "-z", ours, theirs)
    tree, *rest = done.stdout.split("\0")
    if done.returncode not in (0, 1) or not re.fullmatch(r"[0-9a-f]{40,64}", tree):
        common.refuse(f"git merge-tree {ours[:12]} {theirs[:12]}: {said(done)}", "see git's message")
    return tree, rest[:rest.index("")] if done.returncode else []


def hook(name: str):
    """A function of the project's `.kit/profile.py`, main's copy, or None."""
    path = common.main_checkout() / ".kit" / "profile.py"
    if not path.is_file():
        return None
    module = types.ModuleType("kit_profile")
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), path, "exec"), module.__dict__)  # an import would write a cache beside it
    return getattr(module, name, None)


# --- a lane's folder

def lane(batch: str) -> Path:
    tree = common.main_tree()
    return tree.parent / f"{tree.name}-wt" / batch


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
        done = common.run(["cmd", "/c", "mklink", "/J", dst, src], 60)
        if done.returncode:
            common.refuse(f"no junction {dst}: {said(done)}", "see the system's message")
    else:
        os.symlink(src, dst, target_is_directory=True)


def dirty(tree: Path, *more) -> list[str]:
    """Changed, staged and untracked files, also those git was told to keep quiet about. A staged rename is its new
    name, and both names with `--no-renames`."""
    found = [name for _, name in status(tree, *more)]
    quiet = {x[2:] for x in told("ls-files", "-v", "-z", cwd=tree).split("\0") if x[:1] == "S" or x[:1].islower()}
    if quiet:  # marked `skip-worktree` or `assume-unchanged`: git does not look at them
        found += [x for x in unsaved(tree, sha("HEAD", tree)) if x in quiet and x not in found]
    return found


def hidden(tree: Path, commit: str) -> list[str]:
    """What `commit` lacks and only a personal ignore list (`core.excludesFile`) keeps out of `dirty` and `unsaved`."""
    return [x for x in unsaved(tree, commit, everyone=True) if x.rsplit("/", 1)[-1].casefold() not in LITTER]


def unsaved(tree: Path, commit: str, everyone=False) -> list[str]:
    """The files in `tree` that `commit` does not hold just so. Not a missing one, nor an ignored one. It asks neither
    the lane's index nor its `.git`: a killed git leaves half of them, or none. `everyone`: by the project's rules
    alone."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as own:
        env = {**os.environ, "GIT_DIR": told("rev-parse", "--path-format=absolute", "--git-common-dir").strip(),
               "GIT_WORK_TREE": str(tree), "GIT_INDEX_FILE": str(Path(own) / "index")}
        told("read-tree", "--no-sparse-checkout", commit, cwd=tree, env=env)
        rules = told("ls-files", "-z", "--", ":(glob)**/.gitignore", cwd=tree, env=env).split("\0")
        if gone := [x for x in rules if x and (tree / x).parent.is_dir() and not (tree / x).exists()]:
            told("update-index", "--skip-worktree", "--", *gone, cwd=tree, env=env)  # read from the index then
        rows = status(tree, "--no-renames", *["--untracked-files=all"] * everyone, env=env, everyone=everyone)
        return [name for code, name in rows if code[1] not in " D"]


def status(tree: Path, *more, env=None, everyone=False) -> list[tuple[str, str]]:
    """(git's two letters, the name) of each file, whatever the user's settings hide. A link the kit made is none:
    `folder/` in .gitignore misses a symlink."""
    links = [f":(exclude){x}" for x in common.settings()["links"] if is_link(tree / x)]
    out, rows = [], iter(told(*["-c", "core.excludesFile="] * everyone, "status", "--porcelain", "-z",
                              "--untracked-files=normal", "--ignore-submodules=none", *more, "--", ".", *links,
                              cwd=tree, env=env).split("\0"))
    for row in rows:
        if not row:
            continue
        if set(row[:2]) & set("RC"):
            next(rows, None)  # the old name
        out.append((row[:2], row[3:]))
    return out
