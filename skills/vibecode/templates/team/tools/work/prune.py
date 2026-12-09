"""`flow.py prune`: each worktree of the repository sorted REMOVE / LIST / KEEP; `--yes` removes the REMOVE ones, so
dead lane trees and their merged branches stop piling up.

python3 -I -X utf8 tools/work/flow.py prune [--yes] [--keep <folder or branch>,...] [--all]
    one line per REMOVE and LIST worktree (KEEP ones too with --all), then the counts. Dry by default; --yes removes
    each REMOVE worktree by `git worktree remove` (never `--force`: a tree git finds dirty stays), then deletes its
    branch by `git branch -d` in main's worktree (never `-D`: an unmerged branch stays), logged in
    `<main tree>/.work/flow/prune.log` (the deleted branch's sha: `git branch <b> <sha>` brings it back).
Exit 0; 1 a removal failed, or --yes while the sessions can't be read; 2 usage.

A worktree is the first that holds:
  KEEP    protected: the main tree, a `flow.QUIET` branch (`main`, ...), a tree under `.work`
  KEEP    --keep names its folder or branch
  KEEP    live: a gate of its head runs, is queued or held (`flow.gate_live`), or a child of the coordinator not DONE
          by `sessions.state` (RUNNING, WAITING, KEEP, WARM) names its branch or folder as a whole token of its title
  REMOVE  merged and clean: its branch `flow.merged`, or its head (a detached one too) in main and older than STALE_S
  LIST    merged but dirty (an uncommitted or untracked file, `git status` failing), or stale: not merged, no commit
          for STALE_S
  KEEP    the rest (a fresh branch not merged)
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import functools
import os
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `-I` leaves it off
import flow  # noqa: E402
import sessions  # noqa: E402

STALE_S = 3 * 86400          # no commit for 3 days: a tree nobody works in
REMOVE_S = 300               # one `git worktree remove`: a lane tree with its installed packages
KINDS = ("REMOVE", "LIST", "KEEP")


class Real:
    """The outside world; the test passes a fake with the same methods. `repo`: any worktree of the project."""

    def __init__(self, repo: Path):
        self.repo = repo

    def sessions(self) -> list[dict] | None:
        real = sessions.Real(self.repo)
        parent = real.coordinator()
        return real.sessions(parent) if parent else None

    def jobs(self) -> dict[str, str] | None:
        return sessions.Real(self.repo).jobs()

    def gate_live(self, sha: str) -> bool:
        return flow.gate_live(flow.main_work(self.repo), sha)

    def remove(self, path: Path) -> tuple[int, str]:
        """`git worktree remove`'s exit code (0 removed) and its last line."""
        try:
            r = subprocess.run(["git", "-C", str(self.repo), "worktree", "remove", str(path)], capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=REMOVE_S)
        except (OSError, subprocess.SubprocessError) as e:
            return 1, str(e)
        said = (r.stdout + r.stderr).strip().splitlines()
        return r.returncode, said[-1] if said else f"exit {r.returncode}"


def same_path(a, b) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def live_titles(real, repo, work: Path, now: float) -> list[tuple[str, str, str]] | None:
    """(id, state, title) of each child of the coordinator not DONE; None when the sessions or jobs can't be read."""
    data, jobs = real.sessions(), real.jobs()
    if data is None or jobs is None:
        return None
    head = lambda b: flow.git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{b}")
    merged = functools.cache(lambda b: bool(head(b)) and flow.merged(repo, b, head(b)))
    # no session's own gate (`gates`): a tree whose head has a live gate is kept by `gate_live` before this
    rows = sessions.table(data, now * 1000, sessions.keep_ids(work), merged, set(), jobs)
    return [(s["id"], st, s.get("title") or "") for st, _, s in rows if st != "DONE"]


def protected(w: dict, main_tree: Path) -> str:
    path = Path(w["path"])
    if same_path(path, main_tree):
        return "protected: the main tree"
    if w.get("branch") in flow.QUIET:
        return f"protected: {w['branch']}"
    if any(same_path(p, main_tree / ".work") for p in path.parents):
        return "protected: a tool's tree under .work"
    return ""


def dirt(path: Path) -> str:
    """`git status --porcelain` of the tree; a git error or timeout is dirt too, never clean (`flow.git` gives "")."""
    if not path.is_dir():
        return "?? (folder gone)"
    try:
        r = subprocess.run(["git", "-C", str(path), "--no-optional-locks", "status", "--porcelain"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return f"?? (git status failed: {type(e).__name__})"
    return r.stdout.strip() if r.returncode == 0 else f"?? (git status exit {r.returncode})"


def sort(w: dict, repo, real, keep: set[str], titles, now: float, main_tree: Path) -> tuple[str, str]:
    """(kind, why) of one worktree (`flow.worktrees`' row)."""
    path, branch, head = Path(w["path"]), w.get("branch"), w.get("head", "")
    if why := protected(w, main_tree):
        return "KEEP", why
    if keep & {path.name, branch}:
        return "KEEP", "--keep"
    if head and real.gate_live(head):
        return "KEEP", "live: a gate of its head"
    names = [n for n in (branch, path.name) if n]
    if who := next((f"{sid} {st}" for sid, st, title in titles or [] if any(flow.token(n, title) for n in names)), ""):
        return "KEEP", f"live: {who}"
    made = flow.git(repo, "log", "-1", "--format=%ct", head) if head else ""
    old = made.isdigit() and now - int(made) > STALE_S
    in_main = bool(head) and flow.ok(repo, "merge-base", "--is-ancestor", head, "main")
    merged = in_main and ((bool(branch) and flow.merged(repo, branch, head)) or old)
    if not (merged or old):
        return "KEEP", "fresh"
    dirty = dirt(path)
    first = dirty.splitlines()[0] if dirty else ""
    if merged:
        return ("LIST", f"merged but dirty: {first}") if dirty else ("REMOVE", "merged" if branch else "detached, in main")
    age = f"no commit for {int((now - int(made)) // 86400)} d"
    return "LIST", f"stale: {age}" + (f", dirty: {first}" if dirty else "")


def survey(repo, real, keep: set[str], now: float, work: Path | None = None) -> list[dict]:
    main_tree = flow.main_work(repo).parent
    titles = live_titles(real, repo, work or main_tree / ".work", now)
    rows = []
    for w in flow.worktrees(repo):
        kind, why = sort(w, repo, real, keep, titles, now, main_tree)
        rows.append({**w, "name": Path(w["path"]).name, "kind": kind, "why": why, "blind": titles is None})
    return rows


def remove(rows: list[dict], repo, real, work: Path, now: float) -> int:
    """Each REMOVE row's tree by `real.remove`, then its branch by `git branch -d` in main's worktree; a line each as
    it goes. A tree that fails stays, with its branch; the next one is tried."""
    main_wt = next((w["path"] for w in flow.worktrees(repo) if w.get("branch") == "main"), None)
    log = work / "flow" / "prune.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    stamp, failed = time.strftime("%Y-%m-%d %H:%M", time.localtime(now)), 0
    with log.open("a", encoding="utf-8") as f:
        for r in (r for r in rows if r["kind"] == "REMOVE"):
            code, said = real.remove(Path(r["path"]))
            if code:
                failed += 1
                print(f"FAILED {r['name']}: {said}", flush=True)
                f.write(f"{stamp} {r['path']} FAILED exit {code}: {said}\n")
                f.flush()
                continue
            gone = ""
            if r.get("branch") and main_wt:
                gone = "branch deleted" if flow.ok(main_wt, "branch", "-d", r["branch"]) else "branch kept (-d refused)"
            f.write(f"{stamp} {r['path']} {r.get('branch') or '(detached)'} {r.get('head', '')} {gone}\n")
            f.flush()
            print(f"removed {r['name']}" + (f", {gone}" if gone else ""), flush=True)
    print(f"log {log}")
    return 1 if failed else 0


def main(argv: list[str], real=None, repo=None, work: Path | None = None, now: float | None = None) -> int:
    args, keep = list(argv), set()
    if "--keep" in args:
        k = args.index("--keep")
        if k + 1 >= len(args) or args[k + 1].startswith("--"):
            return usage()
        keep = {n.strip() for n in args.pop(k + 1).split(",") if n.strip()}
        args.pop(k)
    if not set(args) <= {"--yes", "--all"} or len(set(args)) != len(args):
        return usage()
    repo = repo or Path.cwd()
    real, now = real or Real(repo), now or time.time()
    work = work or flow.main_work(repo)
    rows = survey(repo, real, keep, now, work)
    shown = [r for r in rows if r["kind"] != "KEEP" or "--all" in args]
    out = [f"{r['kind']:<6} {r['name']:<24} {r.get('branch') or '(detached)':<28} {r['why']}"
           for r in sorted(shown, key=lambda r: (KINDS.index(r["kind"]), r["name"]))]
    count = {k: sum(r["kind"] == k for r in rows) for k in KINDS}
    out.append(f"worktrees: {len(rows)}; " + ", ".join(f"{k} {n}" for k, n in count.items()))
    if rows and rows[0]["blind"]:
        out.append("no sessions: the coordinator's children or OpenCode's jobs can't be read, so a live lane is not "
                   "seen; --yes refuses")
    if "--yes" not in args:
        print("\n".join(out + ["dry run: --yes removes the REMOVE ones"]))
        return 0
    if rows and rows[0]["blind"]:
        print("\n".join(out + ["refused: nothing removed"]))
        return 1
    print("\n".join(out), flush=True)
    code = remove(rows, repo, real, work, now)
    print(f"worktrees: {len(rows)} before, {len(flow.worktrees(repo))} after")
    return code


def usage() -> int:
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2
