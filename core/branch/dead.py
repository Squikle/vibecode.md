"""`kit drop --dead`: every worktree and branch of this repository, also those that are no job of the kit, sorted into what
goes, what somebody has to look at, and what stays. With `--go` the first kind goes, each looked at once more just before.

What is not known for sure stays. Nothing goes by force: a worktree goes as `kit drop <id>` lets one go (`drop.py`), its
links first; a branch by `git branch -d`. The line that brings each back is written to `.work/kit/dead.log` before."""
import re
import time
from pathlib import Path

import common
from branch import drop, half, land, merge_gate, shared, spare, state

DAY = 86400
QUIET = 3 * DAY  # no commit for so long: nobody works on it
MANY = 5  # dead lanes, from which on `kit batch` says so
SHARED = re.compile(r"main|master|trunk|dev|devel|develop|development|staging|production|gh-pages|release.*|kit-work-.*", re.I)
MIDDLE = "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG", "rebase-merge", "rebase-apply"
ANEW = re.compile(r"commit \(amend\)|(rebase|pull)\b.* \((?!abort)\w+\)")  # what git's log says of the commit that took another's place
GOES, LOOK, STAYS = "GOES", "LOOK", "STAYS"


def dead(go: bool, keep: list[str]) -> int:
    """`kit drop --dead [--go] [--keep <name> ...]`."""
    seen, rows = World(keep), []
    for tree in seen.all():
        rows.append((*seen.kind(tree), tree))
    for kind in GOES, LOOK:
        for _, why, tree in (x for x in rows if x[0] == kind and not (go and kind == GOES)):
            print(f"{kind} {_name(tree)}: {why}")
    if go:
        rows = [(*_take(tree, keep), tree) if kind == GOES else (kind, why, tree) for kind, why, tree in rows]
        with common.lock("start", 60):
            shared.keep_out()
    for why in dict.fromkeys(why for kind, why, _ in rows if kind == STAYS):
        same = [_name(tree) for kind, because, tree in rows if (kind, because) == (STAYS, why)]
        print(f"{STAYS} {len(same)}, {why}: {shared.names(same)}")
    count = {kind: sum(x[0] == kind for x in rows) for kind in (GOES, LOOK, STAYS)}
    print(f"{count[GOES]} {'gone' if go else 'would go'}, {count[LOOK]} to look at, {count[STAYS]} stay"
          + ("; to let them go: kit drop --dead --go" if count[GOES] and not go else "")
          + (f"; what brings each back: {_log()}" if count[GOES] and go else ""))
    return 0


def lanes(every: list[dict]) -> int:
    """How many worktrees `main` holds already and no open job has, by git's lists alone: nobody has looked into them."""
    merged = set(shared.told("for-each-ref", "--merged", land.MAIN, "--format=%(refname:short)", "refs/heads").splitlines())
    merged -= {b["branch"] for b in every if b["below"] != "closed"}
    work = common.work().resolve()
    return sum(x["branch"] in merged and not SHARED.fullmatch(x["branch"]) and work not in Path(x["path"]).resolve().parents
               for x in drop.listed()[1:] if x["branch"])


def _log() -> Path:
    return common.work() / "kit" / "dead.log"


def _name(tree: dict) -> str:
    return Path(tree["path"]).name if tree["path"] else f"branch {tree['branch']}"


def _take(tree: dict, keep: list[str]) -> tuple[str, str]:
    """Lets one go, or says why it stays after all."""
    with common.lock("start", 60):  # no `kit start` makes a lane of it meanwhile
        kind, why = World(keep).kind(tree)
        if kind != GOES:
            return STAYS, why
        path, branch, head = tree["path"], tree["branch"], tree["head"]
        back = f"git branch '{branch}' {head}" if branch else f"git worktree add --detach '{path}' {head}"
        back += f" && git worktree add '{path}' '{branch}'" * bool(path and branch)
        _log().parent.mkdir(parents=True, exist_ok=True)
        with open(_log(), "a", encoding="utf-8", newline="\n") as file:
            file.write(f"{shared.now()} {back}\n")
        try:
            why = path and drop._remove(Path(path).name, Path(path), head, True, False)
        except common.Refused as e:
            why = e.why
        if why:
            return STAYS, why
        if branch and (done := shared.git("branch", "-d", branch)).returncode:
            print(f"kit: the branch {branch} stays: {shared.said(done)}")
    print(f"GONE {_name(tree)}: {_stood(tree)}", flush=True)
    return GOES, ""


def _stood(tree: dict) -> str:
    return f"it stood at {tree['head'][:12]}" + f", on branch {tree['branch']}" * bool(tree["path"] and tree["branch"])


class World:
    """What git, the records and the coding tool say at one moment."""

    def __init__(self, keep: list[str]):
        self.keep = set(keep)
        self.top, self.main, self.work = (x().resolve() for x in (common.main_tree, common.main_checkout, common.work))
        self.trees, self.bench = drop.listed(), shared.lane(".merge").resolve()
        self.home = Path(shared.told("rev-parse", "--path-format=absolute", "--git-common-dir").strip())
        rows = shared.told("for-each-ref", "--format=%(objectname) %(committerdate:unix) %(refname:short)", "refs/heads").splitlines()
        self.tips = {name: (head, int(made or 0)) for head, made, name in (x.split(" ", 2) for x in rows)}
        self.jobs = {}  # their branches and folders
        for b in state.batches():
            if b["below"] != "closed":
                self.jobs |= dict.fromkeys((b["branch"], shared.lane(b["id"]).resolve(), b["tree"] and Path(b["tree"]).resolve()), b["id"])
        self.line = set(shared.told("rev-list", "--first-parent", land.MAIN).split())
        self.merged = set(shared.told("for-each-ref", "--merged", land.MAIN, "--format=%(refname:short)", "refs/heads").splitlines())
        self.sessions = _sessions()
        self.now = time.time()

    def all(self) -> list[dict]:
        """Each worktree, then each branch that none has checked out."""
        have = {x["branch"] for x in self.trees}
        return self.trees + [{"path": None, "head": head, "branch": name, "locked": False} for name, (head, _) in self.tips.items() if name not in have]

    def kind(self, tree: dict) -> tuple[str, str]:
        """(goes, look or stays, why). One that git cannot read ends no list: it is a row of it."""
        try:
            return self._kind(tree)
        except (common.Refused, OSError) as e:
            return LOOK, f"it cannot be looked into: {getattr(e, 'why', e)}"

    def _kind(self, tree: dict) -> tuple[str, str]:
        path, branch, head = Path(tree["path"]).resolve() if tree["path"] else None, tree["branch"], tree["head"]
        if why := self._kept(path, branch, tree["locked"]):
            return STAYS, why
        if path and not path.is_dir():
            return LOOK, "its folder is not there; leave its entry; `git branch <name> <commit>` keeps a commit that no branch holds"
        now, made = self.tips.get(branch, (None, 0)) if branch else (shared.sha(head or "-"), 0)
        if not now or now != head:
            return LOOK, "it stands at no commit" if not now else "its branch has moved just now"
        if merge_gate.live(self.work / "ci", head):
            return STAYS, "a gate runs at its commit"
        if not (branch in self.merged if branch else shared.in_main(head)):
            made = made or int(shared.told("log", "-1", "--format=%ct", head).strip())
            days = int((self.now - made) // DAY)
            return (LOOK, f"not merged, and no commit for {days} days") if self.now - made > QUIET else (STAYS, "not merged yet")
        git = _own_git(path) if path else None
        if path and not git:
            return LOOK, "its folder is no worktree any more"
        if git and any((git / x).exists() for x in MIDDLE):
            return STAYS, "git is in the middle of a merge or a rebase there"
        moved = self._moved(path, branch, git)
        if self.now - moved < (QUIET if head in self.line else DAY):
            return STAYS, "worked in not long ago"
        if head in self.line and not path:
            return LOOK, "a branch with no commit of its own, so it may be a mark"
        if who := self._session(path, branch):
            return STAYS, who
        if why := _holds(path, branch, head):
            return LOOK, why
        return GOES, "main holds it, and nobody works there" if path else "main holds it, and no worktree has it"

    def _kept(self, path: Path | None, branch: str | None, locked: bool) -> str:
        if path in (self.top, self.main):
            return "the project's own folder"
        if self.keep & {branch, path and path.name}:
            return "kept by --keep"
        if path and self.work in path.parents:
            return "a tool's, under .work/"
        if path and path == self.bench:
            return "the kit makes its merges there"
        if branch and SHARED.fullmatch(branch):
            return "by its name more than one job uses it"
        if path and Path.cwd().resolve().is_relative_to(path):
            return "this command runs in it"
        if branch and branch in self.jobs or path and path in self.jobs:
            return "a job of the kit, see kit batch"
        return "git has it locked" if locked else ""

    def _moved(self, path: Path | None, branch: str | None, git: Path | None) -> float:
        """When its head last moved, by a commit, a reset or a switch; for a branch alone, when that did."""
        for file in ((git / "logs/HEAD", path / ".git") if path else (self.home / "logs/refs/heads" / branch, self.home / "refs/heads" / branch)):
            try:
                return half.long(file).stat().st_mtime
            except OSError:
                continue
        return 0

    def _session(self, path: Path | None, branch: str | None) -> str:
        """Why the coding tool keeps it, or "": a session that began in it, or that has its name in its title."""
        if self.sessions is None:
            return "the coding tool does not say who works where"
        names = {x for x in (path and path.name, branch) if x}
        for job, title, folder in self.sessions:
            if job in names or any(re.search(rf"(?<![\w./-]){re.escape(x)}(?![\w/-])", title) for x in names) \
                    or path and folder and Path(folder).resolve().is_relative_to(path):
                return "a session is there"
        return ""


def _own_git(path: Path) -> Path | None:
    """The worktree's part of `.git`, from the file in it that names it: a question to git for each would take minutes."""
    try:
        git = path / (path / ".git").read_text(encoding="utf-8").partition("gitdir:")[2].strip()
    except (OSError, ValueError):
        return None
    return git if git != path and git.is_dir() else None


def _sessions() -> list[tuple] | None:
    """(job, title, folder) of each one of the last days that nobody closed; None when that cannot be known."""
    try:
        engine, where = common.engine(), {}
        rows = [x for x in engine.sessions(QUIET / 3600) if not x["closed"]]
        if rows and hasattr(engine, "chats"):
            with engine.database() as db:
                where = {x["id"]: x["folder"] for x in engine.chats(db)[0]}
        return [(x.get("batch"), x.get("title") or "", x.get("folder") or where.get(x["id"])) for x in rows]
    except Exception:  # whatever it is, nobody knows who works there
        return None


def alone(path: Path | None, branch: str | None, held=()) -> list[str]:
    """Commits that only the log of this worktree's head or of this branch names, and these logs go with them: made off every
    branch, or taken back. One made anew is not meant: the log's next entry says that an amend or a rebase put another in its
    place, or `main` has the very same patch. A time proves nothing. A merge has no patch to compare, so it is named.
    `held`: commits that are kept elsewhere, with all below them."""
    log, amended, rebased = {}, set(), set()
    for ref in [x for x in (path and _log_of(path), branch and f"refs/heads/{branch}") if x]:
        newer, seen = "", set()
        for row in filter(None, shared.told("log", "-z", "-g", "--format=%H %gs", ref, "--").split("\0")):  # the newest first
            name, _, how = row.partition(" ")
            if name not in seen and (how_anew := ANEW.match(newer)):
                (rebased if how_anew[1] else amended).add(name)
            seen.add(name)
            log[name], newer = None, how

    def lost(names) -> list[str]:  # not by the head of this very worktree: it would hold itself
        return [x for some in half._parts(names) for x in shared.told("rev-list", "--single-worktree", "--topo-order", *some, "--not", "--all", *held).split()]
    old = amended | set(lost(rebased))  # with those below it: a rebase replays them all, an amend none
    return [x[:12] for x in dict.fromkeys(lost(log)) if x in log and x not in old
            and all(x in shared.told("rev-list", "--right-only", "--cherry-pick", f"{y}...{x}").split() for y in (land.MAIN, *held))]


def _log_of(path: Path) -> str | None:
    """The name of the log of this worktree's head, in git's own record of it: that is there also when the folder is gone, or lost
    its `.git`. None: git does not know the worktree, so there is no log either."""
    for file in Path(shared.told("rev-parse", "--path-format=absolute", "--git-common-dir").strip()).glob("worktrees/*/gitdir"):
        try:
            where = file.read_text(encoding="utf-8").strip()
        except FileNotFoundError:  # that one went just now
            continue
        if (file.parent / where).parent.resolve() == path.resolve():
            return f"worktrees/{file.parent.name}/HEAD"
    if drop._registered(path):
        common.refuse(f"git knows {path}, but not where its log is", "look at it: git worktree list")
    return None


def _holds(path: Path | None, branch: str | None, head: str) -> str:
    """What in that worktree, or in that branch's log, nobody else has, or ""."""
    if path and (files := shared.dirty(path)):
        return f"main holds its commits, but not {shared.names(files)}"
    if path and (files := shared.hidden(path, head)):
        return f"only a personal ignore list hides {shared.names(files)}"
    if path and (files := spare.wanted(path, head)):
        return f"git ignores {shared.names(files)}, and no tool makes that again"
    if lone := alone(path, branch):
        return f"main holds its branch, but no branch holds {shared.names(lone)}, made there; is that wanted: git branch <name> {lone[0]}"
    return ""
