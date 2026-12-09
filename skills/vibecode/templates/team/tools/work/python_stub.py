#!/usr/bin/env python3
"""`coord-watch.py`'s `WATCH[python-stub]`: an OS update can put a store stub ahead of the real Python on PATH (on
Windows the App Installer `python` under a `WindowsApps` folder: every bare `python` call fails, the kit's own tools
too). Of each name in `NAMES`, the first one on PATH (`shutil.which`, PATH's order) under a `WindowsApps` folder is
the stub, never run; another one runs `--version`, and "Python was not found" in its output, a nonzero exit or no
answer in `WAIT_S` is the stub too. A name not on PATH says nothing. Fix: `which -a python` (`where python` on
Windows) shows the order; remove the stub (its app execution alias) or put the real Python's folder first.
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import os
import shutil
import subprocess
from pathlib import Path

NAMES = ("python", "python3")
WAIT_S = 10
STUB = "Python was not found"


def lines(path: str | None = None) -> list[str]:
    """One watch line per name in `NAMES` whose first hit on `path` (PATH when None) is the stub."""
    out = []
    for name in NAMES:
        first = shutil.which(name, path=os.environ.get("PATH", "") if path is None else path)
        if not first:
            continue
        say = f"WATCH[python-stub]: the first `{name}` on PATH is {first}"
        fix = (f"; `which -a {name}` (`where {name}` on Windows) shows the order: remove the stub or put the real "
               "Python first")
        if any(part.lower() == "windowsapps" for part in Path(first).parts):
            out.append(f"{say}, under WindowsApps: the store stub{fix}")
            continue
        try:
            got = subprocess.run([first, "--version"], capture_output=True, text=True, timeout=WAIT_S,
                                 encoding="utf-8", errors="replace")
        except (OSError, subprocess.TimeoutExpired) as e:
            out.append(f"{say}: `{name} --version` gave no answer ({type(e).__name__}){fix}")
            continue
        said = " ".join((got.stdout + got.stderr).split())
        if STUB in said or got.returncode:
            out.append(f"{say}: `{name} --version` says {said[:120]!r}, exit {got.returncode}{fix}")
    return out
