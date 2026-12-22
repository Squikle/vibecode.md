#!/usr/bin/env python3
"""The one command of the kit: `kit <command> ...`. It finds the part and calls its `main(argv)`; `argv[0]` is the
command. Exit codes: 0 done, 1 refused or red, 2 wrong arguments or cannot run, 3 not now."""
import sys
if sys.version_info < (3, 10):
    print(f"gate: Python {sys.version.split()[0]} is too old; fix: run it with Python 3.10 or newer", file=sys.stderr)
    sys.exit(2)

import contextlib
import importlib
import subprocess
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python -I` leaves it off
import common  # noqa: E402

PARTS = {"deploy": ("deploy", "move", "status"), "roles": ("roles", "spawn", "owner"), "guard": ("level",),
         "branch": ("start", "ready", "check", "review", "merge", "drop", "batch"), "gate": ("gate",),
         "tick": ("tick",), "view": ("view", "menu", "ask"), "plan": ("plan",), "find": ("find",)}
PART = {command: part for part, commands in PARTS.items() for command in commands}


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


def call(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(f"kit <command> ...: {', '.join((*PART, 'selftest'))}")
        return 0 if argv else 2
    if argv[0] == "selftest":  # tests the code beside it, so also a lane's own
        import selftest
        return selftest.main(argv)
    if argv[0] not in PART:
        common.refuse(f"no command {argv[0]!r}", f"one of {', '.join((*PART, 'selftest'))}", 2)
    if other := main_copy():
        sys.stdout.flush()
        return subprocess.call([sys.executable, "-I", "-X", "utf8", str(other), *argv])
    part = PART[argv[0]]
    if not (HERE / part / "cli.py").is_file():
        common.refuse(f"kit {argv[0]}: not built", f"add {part}/cli.py", 2)
    return importlib.import_module(f"{part}.cli").main(argv)


def main(argv):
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
