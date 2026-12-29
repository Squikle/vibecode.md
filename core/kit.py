#!/usr/bin/env python3
"""The one command of the kit: `kit <command> ...`. It finds the part and calls its `main(argv)`; `argv[0]` is the
command. Exit codes: 0 done, 1 refused or red, 2 wrong arguments or cannot run, 3 not now."""
import sys
if sys.version_info < (3, 10):
    print(f"gate: Python {sys.version.split()[0]} is too old; fix: run it with Python 3.10 or newer", file=sys.stderr)
    sys.exit(2)

import contextlib
import importlib.machinery
import importlib.util
import os
import subprocess
import traceback
from pathlib import Path

os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"  # else Windows starts a `git.exe` that lies in the project's own folder; what the kit starts has it too
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python -I` leaves it off
sys.pycache_prefix = str(Path.home() / ".vibecode-cache")  # a `.pyc` beside our files may have come with a pull, and Python would run it for them
import common  # noqa: E402

# command: its part, the folder that holds it. One line for each, sorted, so that two branches which add one rarely clash.
PARTS = {
    "app": "app",
    "ask": "view",
    "backup": "branch",
    "batch": "branch",
    "check": "branch",
    "decide": "plan",
    "deploy": "deploy",
    "design": "design",
    "docs": "docs",
    "drop": "branch",
    "find": "find",
    "follow": "follow",
    "gate": "gate",
    "grep": "lookup",
    "habits": "habits",
    "lesson": "lesson",
    "level": "guard",
    "map": "lookup",
    "mend": "branch",
    "menu": "view",
    "merge": "branch",
    "move": "deploy",
    "night": "night",
    "owe": "owed",
    "own": "branch",
    "owner": "roles",
    "pack": "pack",
    "pictures": "pictures",
    "plan": "plan",
    "preview": "preview",
    "profile": "profile",
    "prove": "prove",
    "pull": "branch",
    "pulls": "pulls",
    "ready": "branch",
    "relate": "relate",
    "restart": "restart",
    "review": "branch",
    "roles": "roles",
    "say": "branch",
    "section": "lookup",
    "send": "branch",
    "settings": "guard",
    "spawn": "roles",
    "start": "branch",
    "status": "deploy",
    "tail": "lookup",
    "tally": "tally",
    "tell": "branch",
    "test": "lookup",
    "tick": "tick",
    "vault": "vault",
    "view": "view",
    "waits": "guard",
    "walk": "walk",
    "warm": "warm",
    "watch": "watch",
    "who": "lookup",
    "words": "view",
}


def main_copy():
    """The main checkout's `kit.py` when this one stands in a lane: no branch judges itself with code it changed."""
    try:
        top, main = common.root(HERE), common.main_checkout(HERE)
        if top == main:
            return None
        other = main / HERE.relative_to(top) / "kit.py"
        why = "" if other.is_file() else "the main checkout has none"
    except (common.Refused, OSError) as e:
        with contextlib.suppress(OSError):  # a clone that stands on a tag is no lane
            if not (HERE.parent / ".git/HEAD").read_text(encoding="utf-8").startswith("ref:"):
                return None
        why = str(e)
    if not why:
        return other
    print(f"kit: this lane's own copy runs: {why}", file=sys.stderr)
    return None


def not_here(argv):
    """Refuses the kit's own source inside a project that has a kit: it would hold that folder against its own files and commits. The
    project's copy is named and not run, since it may have come from a stranger."""
    told = argv[0] in ("deploy", "move", "status") or argv[:2] == ["owner", "open"]  # a project; the last by `vibecode`, before it opens one
    at = common.HOME is None and not told and common._hidden()
    if at and not HERE.is_relative_to(at) and (kit := at / "tools/kit/kit.py").is_file():
        common.refuse("this kit.py is vibecode's own source, and the project here has a copy", f"{common.by_hand(kit.as_posix())} {subprocess.list2cmdline(argv)}", 2)


def no_box():
    """Windows shows an error box for a program that was ended while it starts (0xc0000142), and the process stays until
    somebody clicks it: a merge would wait for such a git. With this it ends by itself; all that the kit starts inherits it."""
    if common.WIN:
        import ctypes
        kernel = ctypes.windll.kernel32
        kernel.SetErrorMode(kernel.GetErrorMode() | 1 | 2)  # SEM_FAILCRITICALERRORS, SEM_NOGPFAULTERRORBOX


def built():
    """The commands whose part stands here. Its folder becomes the package of that name: no part has an `__init__.py`, and
    Python would take an installed package (`docs`, `app`) before a folder without one."""
    here = [part for part in sorted(set(PARTS.values())) if (HERE / part / "cli.py").is_file()]
    for part in (*here, "engine"):  # it has no command of its own
        spec = importlib.machinery.ModuleSpec(part, None, is_package=True)
        spec.submodule_search_locations = [str(HERE / part)]
        sys.modules[part] = importlib.util.module_from_spec(spec)
    return [command for command, part in PARTS.items() if part in here]


def call(argv):
    there = built()
    if not argv or argv[0] in ("-h", "--help"):
        print(f"kit <command> ...: {', '.join((*there, 'selftest'))}")
        if later := [command for command in PARTS if command not in there]:
            print(f"not built: {', '.join(later)}")
        return 0 if argv else 2
    if argv[0] == "selftest":  # tests the code beside it, so also a lane's own
        import selftest
        return selftest.main(argv)
    if argv[0] == "lock":  # see below
        from branch import core_change
        return core_change.first(argv[1:])
    if argv[0] not in PARTS:
        common.refuse(f"no command {argv[0]!r}", f"one of {', '.join((*there, 'selftest'))}", 2)
    if other := main_copy():
        sys.stdout.flush()
        return subprocess.call([sys.executable, "-I", "-X", "utf8", str(other), *argv])
    if argv[:2] == ["owner", "open"]:  # a git folder that came with the project may name a program there, and each look of git starts it
        n = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
        os.environ.update({"GIT_CONFIG_COUNT": str(n + 1), f"GIT_CONFIG_KEY_{n}": "core.fsmonitor", f"GIT_CONFIG_VALUE_{n}": "false"})
    common.refuse_planted()
    not_here(argv)  # after it: the copy that it names may be one the project's git brought
    # the lock on vibecode's core, before a file is loaded that could answer for it
    if argv[0] == "merge" and (no := subprocess.call([sys.executable, "-I", "-X", "utf8", str(HERE / "kit.py"), "lock", *argv[1:]])):
        return no
    part = PARTS[argv[0]]
    if argv[0] not in there:
        common.refuse(f"kit {argv[0]}: not built", f"go on without it, it comes with {part}/cli.py", 2)
    done = importlib.import_module(f"{part}.cli").main(argv)
    if not done and (HERE / "view/chat.py").is_file():
        importlib.import_module("view.chat").after(argv)
    return done


def main(argv):
    no_box()
    try:
        return call(argv)
    except common.Refused as e:
        print(e, file=sys.stderr)
        return e.code
    except Exception:  # Python's own exit code for a crash is 1, which means "refused or red" here
        traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
