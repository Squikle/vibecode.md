"""What two or more commands of `branch/` need."""
import importlib.util
import os
import re
import stat
from datetime import datetime
from pathlib import Path

import common
from branch import state

GIT = (2, 38)  # the first with `merge-tree --write-tree`
GIT_S = 120  # seconds for one git command
SHOWN = 5  # names of files in one refusal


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
        common.refuse(found["stop"]["why"], "correct that file, then run this again")
    return found


def git(*args, cwd=None):
    """git with its exit code left to the caller; from the main checkout unless `cwd` says where."""
    return common.run(["git", "-c", "core.quotepath=off", *args], GIT_S, cwd=cwd or common.main_checkout())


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
    spec = importlib.util.spec_from_file_location("kit_profile", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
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


def dirty(tree: Path) -> list[str]:
    """Changed, staged and untracked files. A link the kit made is none: `folder/` in .gitignore misses a symlink."""
    links = [f":(exclude){x}" for x in common.settings()["links"] if is_link(tree / x)]
    done = git("status", "--porcelain", "-z", "--", ".", *links, cwd=tree)
    if done.returncode:
        common.refuse(f"git status in {tree}: {said(done)}", "see git's message")
    out, rows = [], iter(done.stdout.split("\0"))
    for row in rows:
        if not row:
            continue
        if row[0] in "RC":
            next(rows, None)  # the old name
        out.append(row[3:])
    return out
