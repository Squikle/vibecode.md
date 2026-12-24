"""Obsidian itself: has it this vault open, and `kit vault open`."""
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

import common


def config():
    """Obsidian's own list of vaults."""
    if common.WIN:
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "obsidian/obsidian.json"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/obsidian/obsidian.json"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "obsidian/obsidian.json"


def vaults():
    """{folder: is it marked open} of Obsidian's list; {} without one, None when it cannot be read."""
    try:
        return {_same(v["path"]): bool(v.get("open")) for v in json.loads(config().read_text(encoding="utf-8"))["vaults"].values()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _same(path):
    return os.path.normcase(os.path.realpath(path))


def running():
    ask = ["tasklist", "/FI", "IMAGENAME eq Obsidian.exe", "/NH"] if common.WIN else ["pgrep", "-xi", "obsidian"]
    try:
        done = common.run(ask, 20)
    except OSError:
        return False
    return "obsidian.exe" in done.stdout.lower() if common.WIN else done.returncode == 0


def is_open(vault):
    """The list keeps its mark after a crash, so the process counts too. A list that cannot be read counts as open."""
    known = vaults()
    return (known is None or known.get(_same(vault), False)) and running()


def show(vault, hub):
    """Opens the hub in Obsidian. False: Obsidian does not know the folder yet, so its link would only bring an error."""
    if _same(vault) not in (vaults() or {}):
        return False
    link = "obsidian://open?path=" + quote(str((vault / hub).resolve()), safe="")
    if common.WIN:
        os.startfile(link)
    else:
        subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", link], timeout=20)
    return True
