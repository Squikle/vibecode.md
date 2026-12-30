"""Who may run now (`gate.py`): the CPU and software slots, stop-older, the precheck, the busy check and a sha's
exported tree. The gate slots and their line: `gate_queue.py`."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import os
import re
import shutil
import stat
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import gate_core as core
import lock
from lock import TOUCH_S, check_stop, drop_if, hold_text, say, since, stamp


def loads(part: dict) -> bool:
    """Whether a part loads this machine: any local part not marked `light` (a type check, a lint)."""
    return not part.get("remote") and not part.get("light")


def software(part: dict) -> bool:
    return not part.get("remote") and part.get("renderer") == "software"


class Slot:
    """One of `limit` slots in `.work/ci/<room>/` (the CPU admission above), held while a part runs. Held back (all
    taken, or the CPU at `top` while another runs), it tries again each `WAIT_S` until `end` (WAITED)."""

    def __init__(self, config: dict, room: str, limit: int, who: str, tag: str, top: float | None = None):
        self.room, self.what, self.limit, self.top = core.out_dir(config) / room, room, int(limit), top
        self.who, self.tag, self.wait_m = who, tag, config["wait_minutes"]
        self.path, self.mine = None, ""

    def holders(self) -> list[str]:
        """The live slots' `<who> since <time>`, a dead gate's slot dropped on the way."""
        out = []
        for k in range(1, self.limit + 1):
            path = self.room / f"slot{k}"
            text = hold_text(path)
            if not path.exists():
                continue
            if core.live(path, text):
                out.append(since(text))
            else:
                drop_if(path, text)
        return out

    def try_take(self) -> bool:
        mine = f"{self.who} {stamp()}\npid {os.getpid()}"
        for k in range(1, self.limit + 1):
            path = self.room / f"slot{k}"
            try:
                with open(path, "x", encoding="utf-8") as out:
                    out.write(mine)
            except FileExistsError:
                continue
            self.path, self.mine = path, mine
            return True
        return False

    def take(self, end: float) -> str | None:
        self.room.mkdir(parents=True, exist_ok=True)
        seen = None
        while True:
            others = self.holders()
            if len(others) >= self.limit:
                where = f"{len(others)} of {self.limit} {self.what} slots"
            elif self.top is not None and others and (cpu := core.CPU()) >= self.top:
                where = f"the CPU under {self.top:g}% (it is {cpu:.0f}% with {len(others)} other run{'s' * (len(others) > 1)})"
            elif self.try_take():
                return None
            else:  # taken since the look: the next look says
                where = f"{len(others)} of {self.limit} {self.what} slots"
            if (where.split(" (")[0], others) != seen:
                say(f"{self.tag}: waiting for {where}" + (f", held by {' and '.join(others)}" if others else ""))
                seen = (where.split(" (")[0], others)
            left = end - time.monotonic()
            if left <= 0:
                return f"{self.wait_m:g} min for {where}"
            check_stop()
            time.sleep(min(lock.WAIT_S, left))  # inside one foreground call, not a session polling

    def release(self) -> None:
        if self.path and hold_text(self.path) == self.mine:
            lock.drop(self.path)
        self.path = None


# ---------------------------------------------------------------- stop-older
# A lane that commits a fix while its gate still waits or runs would else run two gates of one branch, the older
# one's verdict moot. `run` marks `gate.pid` with its sha and its tree's branch; a whole run then writes `stop` into
# the folder of each live whole gate of its branch whose sha is an ancestor of its own: never on `main` (the ship
# gate), never by or to an `--only` run. The older gate reads it (`check_stop`) in its waits and before each part,
# and ends `GATE <sha8> STOPPED`, exit 3.

SHA_LINE, BRANCH_LINE = re.compile(r"^sha (\S+)\s*$", re.M), re.compile(r"^branch (\S+)\s*$", re.M)


def branch(sha: str = "", repo: Path | None = None) -> str:
    """The branch of the caller's tree (`core.caller`); "" when detached, or, given `sha`, when that tree's HEAD is
    not it: a lane's sha gated from another lane's folder would else carry that lane's mark, and that lane's newer
    head stop it. The script's own tree marked every lane gate run by main's gate.py as main's."""
    where = core.caller(repo)
    if sha and core.run(["git", "rev-parse", "HEAD"], cwd=where).stdout.strip() != sha:
        return ""
    return core.run(["git", "symbolic-ref", "--short", "-q", "HEAD"], cwd=where).stdout.strip()


def stop_older(config: dict, logs: Path, sha: str, name: str) -> list[str]:
    """`stop` written into each live whole gate's folder of branch `name` whose sha is a strict ancestor of `sha`;
    the sha8s stopped."""
    if not name or name in core.TRUNKS or logs.name.endswith(".only"):
        return []
    done = []
    for pid in sorted(core.out_dir(config).glob("*/gate.pid")):
        folder, text = pid.parent, hold_text(pid)
        old, on = SHA_LINE.search(text), BRANCH_LINE.search(text)
        if folder == logs or folder.name.endswith(".only") or not old or not on or on.group(1) != name:
            continue
        if old.group(1) != sha and core.live(pid, text) and core.run(
                ["git", "merge-base", "--is-ancestor", old.group(1), sha], cwd=config["main"]).returncode == 0:
            (folder / "stop").write_text(f"{sha[:8]} {name}", encoding="utf-8")
            done.append(old.group(1)[:8])
    return done


# ---------------------------------------------------------------- gate-stale-head
# A gate waiting in the gate line whose branch moved on or is gone would gate a head no one merges. A caller
# finds each one (`stale_queued`) and stops it (`stop_stale`): the
# `stop` file `stop_older` writes and `check_stop` reads, so it ends STOPPED in its next wait, nothing run. Never a
# gate holding a slot, an `--only` run or the ship gate on `main`.

def queued(config: dict) -> dict[str, tuple[str, str]]:
    """{run folder: (sha, branch)} of each live whole gate waiting in the line: its pid owns a live ticket in `line/`
    and holds no gate slot (`gate/slot*`; a gate that takes one is in both for a moment)."""
    out = core.out_dir(config)

    def pids(paths) -> set[int]:
        return {int(m.group(1)) for p in paths if core.live(p, text := hold_text(p)) and (m := core.PID.search(text))}
    waiting, found = pids((out / "line").glob("*")) - pids((out / "gate").glob("slot*")), {}
    for pid in sorted(out.glob("*/gate.pid")):
        text = hold_text(pid)
        own, sha, on = core.PID.search(text), SHA_LINE.search(text), BRANCH_LINE.search(text)
        if (own and sha and on and int(own.group(1)) in waiting and not pid.parent.name.endswith(".only")
                and core.live(pid, text)):
            found[pid.parent.name] = (sha.group(1), on.group(1))
    return found


def stale_queued(config: dict) -> list[tuple[str, str, str, str]]:
    """(run folder, sha, branch, its head now or "" when gone) of each queued gate whose sha is not its branch's head
    in the main tree (worktrees share the branches); never `main`. A failed git raises: an empty answer would read
    every branch as gone."""
    r = core.run(["git", "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads"], cwd=config["main"])
    if r.returncode != 0:
        raise RuntimeError(f"git for-each-ref: {r.stderr.strip()[:200]}")
    heads = {ref.removeprefix("refs/heads/"): sha for ref, sha in (ln.split()[:2] for ln in r.stdout.splitlines()
                                                                   if ln.strip())}
    return [(folder, sha, on, heads.get(on, "")) for folder, (sha, on) in sorted(queued(config).items())
            if on not in core.TRUNKS and heads.get(on) != sha]


def stop_stale(config: dict, folder: str, head: str, name: str) -> bool:
    """The queued gate of run `folder` stopped: `stop` holds `<head sha8> <branch> moved`, or `gone <branch>`, when it
    still waits in the line (looked at again here); False when it took a slot or ended since."""
    if folder not in queued(config):
        return False
    (core.out_dir(config) / folder / "stop").write_text(f"{head[:8]} {name} moved" if head else f"gone {name}",
                                                        encoding="utf-8")
    return True


# ---------------------------------------------------------------- the precheck
# Before a lane's whole gate queues: refused in seconds, not after a gate's minutes (`EXIT_PRECHECK`), when
# - `--base` is older than the sha's fork with local `main` (its plan holds main's own changes too; `origin/main` by
#   name passes: the ship gates from it);
# - ci.json's `precheck` command (a size or structure check of seconds) fails in the worktree whose HEAD is the sha
#   (the caller's first, `trees`); skipped when no worktree's HEAD is the sha or that tree has uncommitted changes
#   (it tests the files on disk), or on a timeout.
# Skipped: `--only`, a sha in main.

EXIT_PRECHECK = 6
GIT_LOOK_S = 45


def said(args: list[str], cwd) -> tuple[int, str]:
    done = core.run(["git", *args], cwd=str(cwd), timeout=GIT_LOOK_S)
    return done.returncode, done.stdout.strip()


def stale(sha: str, base: str, root: Path) -> str:
    """The fork `merge-base <sha> main` when the plan's start (`merge-base <base> <sha>`) is strictly older; ""
    for the fork itself, a stacked base past it, a base off main, `origin/main` by name, or git that cannot say."""
    name = core.trunk(root)
    code, fork = said(["merge-base", sha, f"refs/heads/{name}"], root)
    code2, since = said(["merge-base", base, sha], root)
    if (code or code2 or since == fork
            or said(["rev-parse", "--symbolic-full-name", base], root)[1] == f"refs/remotes/origin/{name}"):
        return ""
    return fork if said(["merge-base", "--is-ancestor", since, fork], root)[0] == 0 else ""


def trees(root: Path) -> list[tuple[Path, str]]:
    """`root`'s repository's worktrees as (folder, HEAD sha), from `git worktree list --porcelain`; `root` first, then
    in git's order. A gone folder is left out."""
    found, path = [], None
    for line in said(["worktree", "list", "--porcelain"], root)[1].splitlines():
        if line.startswith("worktree "):
            path = Path(line[len("worktree "):])
        elif line.startswith("HEAD ") and path is not None and path.is_dir():
            found.append((path, line[len("HEAD "):].strip()))
    top = os.path.normcase(str(Path(root).resolve()))
    return sorted(found, key=lambda t: os.path.normcase(str(t[0].resolve())) != top)


def caps(config: dict, sha: str, root: Path) -> tuple[bool, str]:
    """ci.json's `precheck` command in the worktree whose HEAD is `sha`, `root` first: (refused, its lines)."""
    if not config.get("precheck"):
        return False, ""
    here = said(["rev-parse", "HEAD"], root)[1]
    tree = root if here == sha else next((p for p, h in trees(root) if h == sha), None)
    if tree is None:
        return False, f"precheck: skipped, {sha[:8]} is no worktree's HEAD (this tree's: {here[:8]})"
    dirty = said(["status", "--porcelain", "--untracked-files=all"], tree)[1]
    if dirty:
        return False, (f"precheck: skipped, uncommitted changes in {'this tree' if tree == root else tree} "
                       f"({dirty.splitlines()[0].strip()})")
    done = core.run(config["precheck"], cwd=str(tree), shell=True, timeout=float(config["precheck_minutes"]) * 60)
    lines = [ln for ln in (done.stdout + "\n" + done.stderr).splitlines() if ln.strip()]
    if done.returncode == -9:
        return False, f"precheck: skipped, timed out after {config['precheck_minutes']:g} min"
    if done.returncode == 0:
        return False, f"precheck: {lines[-1] if lines else 'passed'}{'' if tree == root else f' (in {tree})'}"
    return True, "\n".join([f"GATE {sha[:8]} PRECHECK - `{config['precheck']}` exit {done.returncode}; nothing queued. "
                            f"Fix it, commit, gate the new head", *lines[-10:]])


def precheck(config: dict, sha: str, base: str, only: bool, root: Path | None = None) -> tuple[bool, str]:
    """(refused, the lines to say) for `run <sha>` in `root` (the caller's tree, `core.caller`); `base` the one given
    (`--base` or ci.json's), "" for none."""
    root = root or core.caller()
    if only or said(["merge-base", "--is-ancestor", sha, f"refs/heads/{core.trunk(root)}"], root)[0] == 0:
        return False, ""
    if base and (fork := stale(sha, base, root)):
        return True, (f"GATE {sha[:8]} PRECHECK - --base {base} is older than {sha[:8]}'s fork with main {fork[:9]}: "
                      f"its plan would run main's own changes too; nothing queued. kit gate run {sha[:8]} --base {fork[:9]}")
    return caps(config, sha, root)


PRECHECK = precheck  # the tests' seam


def busy(config: dict) -> str | None:
    """Why the machine is too busy for a `heavy` part (a perf or GPU suite), or None."""
    listed = {p.lower() for p in config["busy"].get("processes", [])}
    hit = sorted(core.processes() & listed) if listed else []
    return f"running: {', '.join(hit)}" if hit else None


# ---------------------------------------------------------------- one part

def export(sha: str, config: dict, name: str) -> Path:
    """The sha checked out alone (a detached worktree under `.work/ci/src/<name>`): no lane's tree is touched, nor another
    run's (`name` is the run's folder: an `--only` run beside the whole gate of one sha has its own). Whole, also when
    the main tree shows only some folders (a sparse checkout, which git gives to a new worktree too), or it refuses.
    `-f`: over git's entry of this very folder, left by a gate that was killed."""
    tree = core.out_dir(config) / "src" / name
    if os.path.lexists(tree):
        remove(tree)
    core.git("-c", "core.sparseCheckout=false", "worktree", "add", "-q", "-f", "--detach", str(tree), sha, cwd=config["main"])
    if lost := missing(tree, sha):
        remove(tree)
        raise SystemExit(f"GATE {sha[:8]}: its checkout lacks files of the commit ({lost}); nothing ran")
    return tree


def remove(tree: Path) -> None:
    """The folder first, by `wipe`: git's own `worktree remove` empties the folder behind a junction on Windows. Then
    git's entry of this folder, by its name: `git worktree prune` takes the entry, and the staged work in it, of every
    worktree whose folder is away at that moment. A folder that could not go keeps its entry until its next `export`."""
    own = core.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=str(tree)).stdout.strip() if (tree / ".git").is_file() else ""
    wipe(tree)
    if not os.path.lexists(tree):  # the folder around it may be another repository
        core.run(["git", *["--git-dir", own] * bool(own), "worktree", "remove", "--force", "--force", str(tree)], cwd=str(tree.parent))


def missing(tree: Path, sha: str) -> str:
    """What the export lacks of its commit: its parts may not have seen those files. "" when it is whole. By the commit's
    own list: git's index calls a file left out by a sparse checkout not deleted."""
    if not (tree / ".git").exists():
        return "all of it"
    done = core.run(["git", "ls-tree", "-r", "-z", "--full-tree", sha], cwd=str(tree), timeout=core.GIT_S)
    at = long_path(tree)
    lost = [path for meta, _, path in (line.partition("\t") for line in core.paths(done.stdout))
            if " commit " not in meta and not os.path.lexists(os.path.join(at, *path.split("/")))]
    return (f"git cannot list it ({done.stderr.strip()[:100]})" if done.returncode else
            f"{lost[0]}{f' and {len(lost) - 1} more' if lost[1:] else ''}" if lost else "")


def long_path(path: Path) -> str:
    """`path` as Windows takes it also over 260 characters."""
    return ("\\\\?\\" if core.WINDOWS else "") + os.path.abspath(path)


def is_link(path) -> bool:
    """A symbolic link, or a junction (Windows), which Python calls a folder."""
    at = os.lstat(path)
    return stat.S_ISLNK(at.st_mode) or getattr(at, "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1)


def wipe(path: Path) -> None:
    """A folder of the gate's deleted. A link or a junction in it goes, what it points at stays. What cannot be deleted
    is left, and the next export of that name fails."""
    at = long_path(path)

    def loosen(folder: str) -> None:  # a read-only file (Windows) or folder stops the first try
        os.chmod(folder, stat.S_IRWXU)
        for entry in list(os.scandir(folder)):
            if is_link(entry.path):
                continue
            if entry.is_dir(follow_symlinks=False):
                loosen(entry.path)
            elif core.WINDOWS:
                os.chmod(entry.path, stat.S_IWRITE)
    try:
        if is_link(at):
            os.unlink(at)
            return
        shutil.rmtree(at, ignore_errors=True)  # it deletes a link or a junction, and never goes through one
        if os.path.lexists(at):
            loosen(at)
            shutil.rmtree(at, ignore_errors=True)
    except OSError:
        pass


def refused(logs: Path, sha: str) -> str:
    """The one line of a `run` refused by `take`: the live gate's pid and since when, and what to run instead."""
    pid = logs / "gate.pid"
    try:
        found, at = core.PID.search(pid.read_text(encoding="utf-8", errors="replace")), pid.stat().st_mtime
    except OSError:
        found, at = None, None
    since = time.strftime("%H:%M:%S", time.localtime(at)) if at is not None else "?"
    return (f"GATE {sha[:8]} RUNNING - a gate of this commit runs (pid {found.group(1) if found else '?'}, since "
            f"{since}): its logs are {logs}; its result: `kit gate wait {sha[:8]}"
            f"{' --only' if logs.name.endswith('.only') else ''}`")
