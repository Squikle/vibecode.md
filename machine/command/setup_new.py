"""Puts the new core into a folder without a kit, for `vibecode` (vibecode_cli.py's `start`): the core's own `kit deploy`
of this clone's newest version tag, never of a branch, then its clock on.

- Before the owner's yes no git looks into the folder: a `.git` that came in a zip names programs, and git starts them at a
  look. What is said until then comes from the names of files alone (`holds_git`).
- All that can refuse runs before the first write: `--dry-run`, for an empty folder in a scratch project.
- A folder with files, or with a `.git`, is asked about once. Without a commit it is refused with the lines that make one: the core's
  builders see committed files only, and what belongs in git is the owner's to say. A folder without files is empty only
  if its git holds nothing either: a first commit there would hide work on another branch.
- Ctrl+C does nothing while it writes, a few seconds. What a run left that was killed or went wrong, the next
  `vibecode` there finishes: MARK stays until the clock is on, by this file or by the owner's own `kit tick mode`.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import contextlib, importlib.util, json, os, pathlib, signal, tempfile

_spec = importlib.util.spec_from_file_location("where", pathlib.Path(__file__).with_name("home.py"))
where = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(where)

KIT = where.TOP / "core/kit.py"
MARK = "vibecode-setup"  # in the project's git folder: a set-up began here and has not ended
LITTER = {".git", ".DS_Store", "Thumbs.db", "desktop.ini"}  # a folder with only these is empty
TIMER = ("import os, sys; os.chdir(sys.argv[1]); sys.path.insert(0, 'tools/kit'); import common; "
         "common.engine().timer()")  # makes none where there is one
OLD = "Old vibecode: `vibecode --env opencode` in that folder."


def git(run, folder, *args) -> str | None:
    """What git says in `folder`; None: it failed."""
    done = run(["git", "-C", str(folder), *args])
    return done.stdout.strip() if done.returncode == 0 else None


def release(run) -> str:
    """The newest version tag this clone's checkout holds, as a full ref; the final version beats its betas; "": none."""
    tags = git(run, KIT.parents[1], "-c", "versionsort.suffix=-", "tag", "--merged", "HEAD", "--list", "v[0-9]*",
               "--sort=-v:refname")
    return f"refs/tags/{tags.split()[0]}" if tags and KIT.is_file() else ""


def kit(run, file, *args):
    done = run([sys.executable, "-I", "-X", "utf8", str(file), *map(str, args)])
    return done.returncode, (done.stdout + done.stderr).rstrip()


def holds_git(folder) -> bool:
    """By its files: git itself is not asked before the owner's yes."""
    return (folder / ".git").is_file() or os.path.lexists(folder / ".git/HEAD")


def opens(run, folder) -> int:
    """0: a program may start in `folder`. It asks the owner itself, once, when this computer did not make the hidden folder
    there: one that came with the project would run its own programs."""
    return run([sys.executable, "-I", "-X", "utf8", str(KIT), "owner", "open", str(folder)], capture=False).returncode


def first_commit(run, folder) -> bool:
    return all(git(run, folder, *args) is not None for args in (
        ("symbolic-ref", "HEAD", "refs/heads/main"), ("commit", "-q", "--allow-empty", "-m", "Start.")))


@contextlib.contextmanager
def no_break():
    """Ctrl+C reaches neither this process nor what it starts: a child takes the ignored signal over, on Windows the
    console's own switch for it."""
    switch = lambda on: os.name == "nt" and __import__("ctypes").windll.kernel32.SetConsoleCtrlHandler(None, on)
    was = signal.signal(signal.SIGINT, signal.SIG_IGN)
    switch(True)
    try:
        yield
    finally:
        switch(False)
        signal.signal(signal.SIGINT, was)


def mark(run, folder) -> pathlib.Path | None:
    where = git(run, folder, "rev-parse", "--absolute-git-dir")
    return where and pathlib.Path(where) / MARK


def unfinished(run, folder) -> bool:
    """Did a set-up begin here and not end? It is over, and its mark goes, once the kit is committed and the clock has any
    mode: from then on both are the owner's, and to finish would turn a rule back on or take a newer version unasked."""
    if not (at := mark(run, folder)) or not at.is_file():
        return False
    home = where.load("projects").core_home(folder)
    try:
        mode = json.loads((home / ".work/kit/state.json").read_text(encoding="utf-8")).get("mode")
    except (OSError, ValueError):
        return True
    if not mode or git(run, home, "cat-file", "-e", "refs/heads/main:tools/kit/manifest.json") is None:
        return True
    at.unlink(missing_ok=True)
    return False


def write(run, folder, ref) -> int:
    print("setting up, about a minute; Ctrl+C waits for the end", flush=True)
    with no_break():
        if not mark(run, folder):  # in a project that has git it would add the hooks of the owner's git template
            git(run, folder, "init", "-q")
        if at := mark(run, folder):
            at.touch()
        if not at or git(run, folder, "rev-parse", "-q", "--verify", "HEAD") is None and not first_commit(run, folder):
            print(f"git could not make a first commit in {folder}: run `vibecode` there again once it can", file=sys.stderr)
            return 1
        home = lambda: where.load("projects").core_home(folder)  # there once the first of these has run
        for step in (lambda: (KIT, "deploy", folder, "--from", ref), lambda: ("-c", TIMER, home()),
                     lambda: (home() / "tools/kit/kit.py", "tick", "mode", "all", "live")):
            file, *args = step()
            rc, said = kit(run, file, *args)
            if rc and file != "-c":  # without a timer `kit start` makes it
                print(f"{said}\nnot finished: run `vibecode` there again once that is repaired", file=sys.stderr)
                return rc
        at.unlink(missing_ok=True)  # another start may have ended first
        print(f"new vibecode is in {folder}")
    return 0


def no_commit(folder, top) -> int:
    print(f"{folder} has files and no commit; new vibecode works on what is committed. Nothing written. There:\n"
          + "  git init -b main\n" * (not top) + "  git add -A\n  git status        <- no passwords, no huge folders? "
          "Those go into .gitignore first\n  git commit -m \"Start\"\nthen `vibecode` again.\n" + OLD, file=sys.stderr)
    return 1


def set_up(run, folder: pathlib.Path, ask=input) -> int:
    """0: it is in. Else why not, said, and nothing written. The one question comes before the first look of git."""
    ref = release(run)
    if not ref:
        print(f"this vibecode has no released version of new vibecode: `vibecode update`, then again.\n{OLD}", file=sys.stderr)
        return 1
    top = next((p for p in (folder, *folder.parents) if holds_git(p)), None)
    if top and top != folder:
        print(f"{folder} lies in the git project {top}: run `vibecode` there. Nothing written.", file=sys.stderr)
        return 1
    if not top and os.path.lexists(folder / ".git"):  # out of a zip, say: a `git init` there keeps the programs that it names
        print(f"{folder} has a .git without a HEAD, so git sees no project in it, but it can name programs. "
              "Is there nothing of yours in it? Delete it, then `vibecode` again. Nothing written.", file=sys.stderr)
        return 1
    if folder in (home := pathlib.Path.home().resolve(), *home.parents) or not top and any(
            (p / ".git").exists() for p in folder.iterdir()):
        print(f"{folder} holds more than one project: make a folder for the new project, and run `vibecode` there. "
              "Nothing written.", file=sys.stderr)
        return 1
    files = [p.name for p in folder.iterdir() if p.name not in LITTER]
    if files and not top:
        return no_commit(folder, False)
    print(f"New vibecode ({ref.rpartition('/')[2]}) goes into {folder}: one hidden folder, .vibecode, which"
          " your git passes over. Your files stay as they are. It works in OpenCode, which then looks"
          f" every 5 minutes for work that is due; without any, that costs no tokens.\n{OLD}"
          + "\nThe folder has a .git. If it came to you in a zip, answer no and delete that .git first: it can name programs,"
          " and they start from your yes on. After a `git clone` of your own there are none." * bool(top))
    if top and ask("Set it up? [y/N]: ").strip().lower() not in ("y", "yes"):
        print("nothing written", file=sys.stderr)
        return 1
    born = top and git(run, folder, "rev-parse", "-q", "--verify", "HEAD") is not None
    if not born and top and git(run, folder, "rev-list", "-n", "1", "--all") != "":
        print(f"{folder}: the branch checked out has no commit, but others here do; a set-up now would hide them. "
              "Nothing written. There:\n  git branch -a       <- the branches with your work\n"
              "  git switch main     <- or the one of them that has it\nthen `vibecode` again.", file=sys.stderr)
        return 1
    if not born and not files and top and git(run, folder, "-c", "core.fsmonitor=false", "ls-files") != "":
        print(f"{folder}: git holds staged files that are gone from the folder. Nothing written. There:\n"
              "  git status          <- which ones\n  git restore .       <- brings them back, or, to forget them:\n"
              "  git rm -r -q --cached .\nthen `vibecode` again.", file=sys.stderr)
        return 1
    if files and not born:
        return no_commit(folder, True)
    if born and (rc := opens(run, folder)):  # before the dry run: that one names the folder to OpenCode already
        return rc
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as scratch:
        at = folder if born else pathlib.Path(scratch).resolve()
        rc, said = kit(run, KIT, "deploy", at, "--from", ref, "--dry-run") if (
            born or git(run, at, "init", "-q") is not None and first_commit(run, at)) else (
            1, "git can make no commit: give it your name and mail (git config --global user.name, user.email)")
    if rc:
        print(f"{said}\nNothing written.", file=sys.stderr)
        return rc
    return write(run, folder, ref)
