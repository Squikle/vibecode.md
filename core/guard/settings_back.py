"""`kit settings back`: `.kit/kit.json` as the last commit has it, after something wrote over it (README.md beside this file). It takes
no name of a file or a commit, and it asks neither the coding tool nor the settings: those are what is broken when it is needed."""
import argparse
import contextlib
import json
import os
from datetime import datetime

import common
from branch import land, shared

FILE = ".kit/kit.json"
HELD = "run this again; if it is refused again, tell the owner what the error names, and close no program that you did not start"
LAST_WHOLE = f"git log -- {FILE}; tell the owner which commit has the last whole one"


def main(argv):
    ap = argparse.ArgumentParser(prog="kit settings", allow_abbrev=False)
    ap.add_argument("back", choices=["back"], help=f"{FILE} as the last commit has it; what stood there is kept")
    ap.parse_args(argv[1:])
    for name in [x for x in os.environ if x.upper().startswith("GIT_")]:  # set in front of the call it could name another repository, and its settings would come in
        del os.environ[name]
    common.OF = "vibecode" if common.home().name == common.HIDDEN else None  # the settings lie in the hidden folder's repository, where there is one
    top = common.main_checkout()
    if top != common.home():
        common.refuse(f"{common.home()} is not on main, but {top} is", "git lets only one folder have main: tell the owner, and change neither")
    with common.lock("merge"):
        return _back(top)


def _back(top):
    if stop := land.busy():
        common.refuse(stop, "end it only if you began it; else wait, and tell the owner if it lasts and no way out is named here; then run this again", 3)
    saved = _text(top, f"HEAD:{FILE}")
    if saved is None:
        common.refuse(f"the last commit in {top} has no {FILE}", LAST_WHOLE)
    if not _an_object(saved):
        common.refuse(f"{FILE} of the last commit cannot be read either", LAST_WHOLE)
    path = top / FILE
    if path.resolve() != path or path.exists() and not path.is_file():
        common.refuse(f"{path} is a link or a folder", "find out what made it, and tell the owner")
    lies, staged = _lies(path), _staged_differs(top)
    commit = shared.told("log", "-1", "--format=%h of %as", "--", FILE, cwd=top).strip()
    if not staged and _same(lies, saved):
        print(f"SETTINGS as saved: {FILE} is as commit {commit} has it, nothing to bring back. If a guard still says that it could not be read, the owner types opencode service restart in a terminal (it cuts every agent on this computer)")
        return 0
    in_index = _text(top, f":{FILE}") if staged else None
    kept = _keep(lies, None if _same(in_index, lies) else in_index)
    if lies is not None:
        with contextlib.suppress(OSError):  # another user's file: git can replace it all the same, and what it did is looked at below
            os.utime(path)  # with the old size and the old time git would take it for unchanged, and write nothing
    done = shared.git("restore", "--source=HEAD", "--staged", "--worktree", "--ignore-skip-worktree-bits", "--", FILE, cwd=top)
    if done.returncode:
        gone = _put_again(path, lies)
        common.refuse(f"git could not write {FILE}{gone}: {shared.said(done)}",
                      f"run this again; if git still cannot, tell the owner what it says, and close no program that you did not start; what stood there is kept too: {_names(kept)}", 3)
    if _staged_differs(top) or not _same(path.read_bytes(), saved):
        common.refuse(f"{FILE} is still not as the last commit has it", f"tell the owner what git status says; what stood there: {_names(kept)}")
    print(f"SETTINGS back: {FILE} is as commit {commit} has it")
    print(f"  what stood there: {_names(kept) or 'no file'}")
    print("  tell the owner both: their change may be in what stood there. If OpenCode started while the file was wrong: kit restart, or, where a guard refuses it, the owner types opencode service restart in a terminal (it cuts every agent on this computer)")
    return 0


def _an_object(text):
    try:
        return isinstance(json.loads(text.decode("utf-8-sig")), dict)
    except ValueError:
        return False


def _lies(path):
    try:
        return path.read_bytes() if path.exists() else None
    except OSError as e:
        common.refuse(f"{FILE} cannot be read, so nothing was changed: {e}", HELD, 3)


def _text(top, name):
    """What git has under this name, byte for byte, or None."""
    found = shared.git("rev-parse", "-q", "--verify", name, cwd=top)
    return shared.blob_bytes(found.stdout.strip()) if found.returncode == 0 else None


def _same(one, other):
    """But for line ends. The file itself is read: git can be told not to look at it, and then calls a torn one unchanged."""
    return None not in (one, other) and one.replace(b"\r\n", b"\n") == other.replace(b"\r\n", b"\n")


def _staged_differs(top):
    done = shared.git("diff", "--quiet", "--no-ext-diff", "--cached", "--", FILE, cwd=top)
    if done.returncode not in (0, 1):
        common.refuse(f"git diff in {top}: {shared.said(done)}", "see git's message")
    return done.returncode == 1


def _keep(lies, staged):
    """Copies of what goes, in the kit's own records: the file byte for byte, and what was staged when that is a third text."""
    folder, stamp, kept = common.work() / "kit" / "settings", f"{datetime.now():%Y-%m-%dT%H-%M-%S-%f}", []
    try:
        for name, data in (("kit.json", lies), ("staged.json", staged)):
            if data is not None:
                folder.mkdir(parents=True, exist_ok=True)
                kept.append(folder / f"{stamp}-{name}")
                kept[-1].write_bytes(data)
    except OSError as e:
        common.refuse(f"what stands in {FILE} could not be kept, so nothing was changed: {e}", HELD, 3)
    return kept


def _put_again(path, lies):
    """git takes the old file away before it writes the new one, and the guards read no file as "nothing set". "", or that it is gone."""
    if lies is None or path.exists():
        return ""
    try:
        path.write_bytes(lies)
    except OSError as e:
        return f", and the file is gone now ({e})"
    return ""


def _names(paths):
    return ", ".join(x.as_posix() for x in paths)
