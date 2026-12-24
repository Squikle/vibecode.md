"""Update the kit from GitHub, then the copies of it installed outside every project: `vibecode update`.

Usage: vibecode update [--check] [--auto on|off]
- The clone: the git checkout this file runs from (the install line's `~/vibecode.md`); the CLI, the skills and the
  templates are its files. It fetches `main` from the clone's `origin` (else REPO) and fast-forwards. It refuses and
  changes nothing when the clone is on another branch, holds commits of its own, or has edits to tracked files.
- A pull that was cut off is finished first (bin/start.py's finish()).
- The installed copies (`targets()`): the skill and its command in OpenCode's config folder, and each add-on installed
  there (copies.py says how one is told the kit's from the owner's). Only what is installed is touched: a missing file
  is ADDED; one the kit ever shipped, here or at its place before machine/, is UPDATED, or REMOVED when the kit dropped
  it; one that matches no kit version is the owner's: EDITED, kept, the kit's file named beside it. An add-on with such
  a file is HELD: all of it stays and it gets nothing new; the file is named, and the way to take the kit's.
- The update that brought machine/ was run by the updater before it, which does not know that place: the next start of
  `vibecode` looks at the copies once (first_look()).
- A project's files: never. `vibecode` in a project runs `deploy.py upgrade --apply` before its chat
  within the kit's major, the plan only across one (the Next line).
- Offline (the fetch fails, or takes over FETCH_S): says so, keeps the clone as it is, still syncs the copies from it.
- --check: fetches and prints the commits the clone lacks; changes nothing.
- --auto on|off: `vibecode` (the start) checks once a day, CHECK_S at most: off (the default) prints the line to run,
  on runs the update. Kept in the clone's git folder, `vibecode-update.json`.
Exit: 0 done or up to date; 1 behind (--check); 2 refused, or no clone; 3 offline.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse, importlib.util, json, os, pathlib, subprocess, sys, time

_spec = importlib.util.spec_from_file_location("where", pathlib.Path(__file__).with_name("home.py"))
where = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(where)
copies = where.load("copies")

REPO = "https://github.com/Squikle/vibecode.md"
BRANCH = "main"
CLONE = where.TOP
FETCH_S, CHECK_S, DAY = 60, 10, 86400
SHOW = 8  # paths named per word; the rest counted
PLACE = "machine"  # the state's `copies`: they were compared with this place
WORDS = ("UPDATED", "ADDED", "REMOVED", "EDITED")


REPO_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")  # set inside a git hook: another repo's


def git(clone: pathlib.Path, *args, timeout=None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in REPO_VARS}
    return subprocess.run(["git", "-C", str(clone), "-c", "core.quotepath=off", *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=timeout,
                          env={**env, "GIT_TERMINAL_PROMPT": "0"})


def core_root(folder):
    """projects.core_root: by its path, since isolated mode (`-I`) puts no folder on sys.path."""
    spec = importlib.util.spec_from_file_location("projects", pathlib.Path(__file__).with_name("projects.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.core_root(folder)


def is_clone(clone: pathlib.Path) -> bool:
    r = git(clone, "rev-parse", "--show-toplevel")
    same = lambda p: os.path.normcase(os.path.realpath(p))
    return r.returncode == 0 and same(r.stdout.strip()) == same(clone) and any(
        (clone / p).exists() for p in ("machine/command", "skills/vibecode"))


def targets(clone: pathlib.Path, home: pathlib.Path) -> list:
    """(the kit's paths in the clone and their places in the copy, the installed copy, an add-on) for each installed one."""
    skill = (clone / "skills/vibecode/SKILL.md").is_file() or not (clone / "machine").is_dir()  # else the kit has it no more
    command = "machine/command/vibecode.md" if (clone / "machine/command/vibecode.md").is_file() else "commands/vibecode.md"
    rows = [(((command, ""),), home / "commands" / "vibecode.md", False)]
    for part in copies.PARTS:
        src = clone / "machine" / part
        rows += [(((f"machine/{part}/{p.name}", ""),), home / part / p.name, True)
                 for p in (sorted(src.iterdir()) if src.is_dir() else []) if p.name != "__pycache__"]
    rows += [(copies.SKILL, home / "skills" / "vibecode", False)] if skill else []  # last: its many files would hide the rest
    return [row for row in rows if os.path.lexists(row[1])]


def fetch(clone: pathlib.Path, timeout: int):
    """None when `main` is fetched into FETCH_HEAD; else why not, one line. The version tags come by a call of their own:
    git brings none along with a branch named like this, and one that moved on GitHub must not read as offline."""
    remote = "origin" if git(clone, "remote", "get-url", "origin").returncode == 0 else REPO
    try:
        git(clone, "fetch", "--quiet", "--tags", remote, timeout=timeout)
        r = git(clone, "fetch", "--quiet", remote, BRANCH, timeout=timeout)
    except subprocess.TimeoutExpired:
        return f"no answer from {remote} in {timeout} s"
    return None if r.returncode == 0 else next(iter(r.stderr.strip().splitlines()), "git fetch failed")


def commits(clone: pathlib.Path, a: str, b: str) -> list:
    return git(clone, "log", "--format=%h %s", f"{a}..{b}").stdout.splitlines()


def show_copies(clone: pathlib.Path, home: pathlib.Path, quiet=False) -> list:
    """Renews them and says what became of each; `quiet`: only when something did."""
    print("".join(f"kit: {line}\n" for line in copies.put_back(home)), end="")
    pairs, rows, held = targets(clone, home), [], []
    if not pairs:
        if not quiet:
            print(f"copies: none installed in {home.as_posix()} (deploy.py --install, `vibecode addons`)")
        return []
    for parts, root, whole in pairs:
        got, why = copies.renew(clone, home, root, parts, whole)
        if why:
            held.append((root.stem, why))
        else:
            rows += got
    if quiet and not held and all(r[0] == "EDITED" for r in rows):
        return rows
    rel = lambda p: p.relative_to(home).as_posix()
    said = [f"{w} {n}" for w in WORDS if (n := sum(r[0] == w for r in rows))] + [f"HELD {len(held)}"] * bool(held)
    print(f"copies in {home.as_posix()}: {len(pairs)} installed, " + (", ".join(said) or "all up to date"))
    for word in WORDS:
        mine = [r for r in rows if r[0] == word]
        for _, dst, src in mine[:SHOW]:
            print(f"  {word} {rel(dst)}" + ("" if word != "EDITED" else f": yours, kept; the kit's is {src.as_posix()}"
                                             if src else ": yours, kept; the kit dropped it"))
        if len(mine) > SHOW:
            print(f"  {word} {len(mine) - SHOW} more")
    mine = [name for name, why in held if why.startswith(copies.CHANGED)]
    for name, why in held:
        print(f"  HELD {name}: {why}" + (", so it gets nothing new" if name in mine else ""))
    if mine:
        name = mine[0] if len(mine) == 1 else "<name>"
        print(f"  To take the kit's: `vibecode addons remove {name}`, then `vibecode addons install {name}`; yours is moved aside,"
              f" to {(home / copies.ASIDE).as_posix()}")
    if any(r[0] != "EDITED" and rel(r[1]).split("/")[0] in ("plugins", "tui-plugins", "agents") for r in rows):
        print("restart OpenCode (then its TUI) to load the changed plugins and agents")
    return rows


def state_file(clone: pathlib.Path) -> pathlib.Path:
    return pathlib.Path(git(clone, "rev-parse", "--absolute-git-dir").stdout.strip()) / "vibecode-update.json"


def load(clone: pathlib.Path) -> dict:
    try:
        return json.loads(state_file(clone).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(clone: pathlib.Path, state: dict) -> None:
    state_file(clone).write_text(json.dumps(state) + "\n", encoding="utf-8")


def local_branch(clone: pathlib.Path, own: list) -> str:
    """Why this checkout is a local branch or ahead of GitHub (so `vibecode update` would refuse), else ""."""
    branch = git(clone, "symbolic-ref", "--quiet", "--short", "HEAD").stdout.strip()
    if branch != BRANCH:
        return f"local branch {branch or 'detached'}"
    if own:
        return f"local checkout ({len(own)} commits ahead of GitHub)"
    return ""


def update(clone: pathlib.Path = CLONE, check=False, home=None, folder=None, timeout=FETCH_S) -> int:
    if not is_clone(clone):
        print(f"{clone.as_posix()} is no git clone of the kit: get one with the install line (README, Start here)",
              file=sys.stderr)
        return 2
    home = pathlib.Path(home or where.config())
    if not check and (why := copies.start.finish(clone)) is not None:
        if why:
            print(f"refused: {why}", file=sys.stderr)
            return 2
        print("kit: finished an update that was cut off")
    old = git(clone, "rev-parse", "--short", "HEAD").stdout.strip()
    err = fetch(clone, timeout)
    if err:
        print(f"offline: {err}; the kit stays at {old}, which works as it is")
        if check:
            return 3
    else:
        new, own = commits(clone, "HEAD", "FETCH_HEAD"), commits(clone, "FETCH_HEAD", "HEAD")
        if check:
            if why := local_branch(clone, own):
                print(f"kit: {why} ({old}); `vibecode update` skipped")
                return 0
            print(f"kit: {len(new)} new commits on GitHub; `vibecode update` takes them" if new
                  else f"kit: up to date ({old})")
            return 1 if new else 0
        if new:
            branch = git(clone, "symbolic-ref", "--quiet", "--short", "HEAD").stdout.strip()
            dirty = git(clone, "status", "--porcelain", "--untracked-files=no").stdout.split("\n")[0][3:]
            work = pathlib.Path(copies.start.said(clone, "rev-parse", "--absolute-git-dir"))
            why = ("a git rebase is at work in the clone" if any((work / n).exists() for n in ("rebase-merge", "rebase-apply"))
                   else f"the clone is on {branch or 'no branch'}, not {BRANCH}" if branch != BRANCH
                   else f"the clone holds {len(own)} commits of its own" if own
                   else f"the clone has edits to tracked files, first {dirty}" if dirty else "")
            r = None if why else git(clone, "merge", "--ff-only", "--quiet", "FETCH_HEAD")
            if why or r.returncode:
                why = why or next(iter(r.stderr.strip().splitlines()), "git merge --ff-only failed")
                print(f"refused: {why}; nothing changed (git -C {clone.as_posix()} status)", file=sys.stderr)
                return 2
            now = git(clone, "rev-parse", "--short", "HEAD").stdout.strip()
            print(f"kit: {old} to {now}, {len(new)} commits")
            print("\n".join(f"  {c}" for c in new[:SHOW]) + (f"\n  {len(new) - SHOW} more" if len(new) > SHOW else ""))
        else:
            print(f"kit: up to date ({old})")
    try:
        first_look(clone, home, now=True)
    except OSError as e:  # another `vibecode` at work there, or a file that this one may not read or write
        print(f"the installed copies are not all renewed: {str(e)[:300]}; `vibecode update` again", file=sys.stderr)
        return 1
    deployed = folder and not core_root(folder) and any(  # the new core is not this kit's to bring up
        (pathlib.Path(folder) / "tools" / "work" / n).is_file() for n in ("kit.json", "roles.json"))
    print("Next: `vibecode` " + ("here" if deployed else "in each project")
          + " brings its kit files up (deploy.py upgrade --apply within the kit's major, the plan and the line to run"
          " across one; edited ones are parked, never overwritten)")
    print(f"Asked to update a project? An agent reads {(clone / 'UPDATE.md').as_posix()} first: it moves a project of the older kit to the new one")
    return 3 if err else 0


def unpublished(clone: pathlib.Path) -> bool:
    """A clone somebody works in, off `main` or ahead of GitHub: its files go into no installed copy unasked."""
    return (git(clone, "symbolic-ref", "--quiet", "--short", "HEAD").stdout.strip() != BRANCH
            or git(clone, "merge-base", "--is-ancestor", "HEAD", f"origin/{BRANCH}").returncode != 0)


def first_look(clone: pathlib.Path, home: pathlib.Path, now=False) -> None:
    """The installed copies against the clone: `now`, or when they were never looked at from this new place."""
    if now:
        show_copies(clone, home)
    elif load(clone).get("copies") != PLACE and not unpublished(clone):
        show_copies(clone, home, quiet=True)
    if load(clone).get("copies") != PLACE and not unpublished(clone):
        save(clone, {**load(clone), "copies": PLACE})


def notice(clone: pathlib.Path = CLONE, now=None, home=None) -> None:
    """The start's check, once a day: prints the line to update, or with `--auto on` updates."""
    home = pathlib.Path(home or where.config())
    print("".join(f"kit: {line}\n" for line in copies.put_back(home)), end="")
    if not is_clone(clone):
        return
    first_look(clone, home)
    state, now = load(clone), time.time() if now is None else now
    if "checked" in state and now - state["checked"] < DAY:
        return
    save(clone, {**state, "checked": now})
    if state.get("auto"):
        print("kit: the daily update (vibecode update --auto off stops it)")
        update(clone, home=home, timeout=CHECK_S)
        return
    if err := fetch(clone, CHECK_S):
        print(f"kit: update check skipped, offline: {err}")
    elif local_branch(clone, commits(clone, "FETCH_HEAD", "HEAD")):
        return
    elif n := len(commits(clone, "HEAD", "FETCH_HEAD")):
        print(f"kit: {n} new commits on GitHub; `vibecode update` takes them (`--auto on`: each day by itself)")


def main(argv: list, folder=None) -> int:
    p = argparse.ArgumentParser(prog="vibecode update", description=__doc__.split("\n")[0])
    p.add_argument("--check", action="store_true", help="say how far behind; change nothing")
    p.add_argument("--auto", choices=("on", "off"), help="the start's daily check updates (on) or only says (off)")
    a = p.parse_args(argv)
    if a.auto:
        if not is_clone(CLONE):
            return update()
        save(CLONE, {**load(CLONE), "auto": a.auto == "on"})
        print(f"auto update {a.auto}: `vibecode` " + ("updates the kit once a day" if a.auto == "on"
                                                     else "says once a day when the kit is behind"))
        return 0
    return update(check=a.check, folder=folder)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], pathlib.Path.cwd()))
