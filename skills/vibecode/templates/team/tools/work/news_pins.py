#!/usr/bin/env python3
"""Each open pin of this project in the news plug-in's store, with its newest log hit, flagged when that hit or a merge
may have settled it: a pin question that lists pins settled hours before, by the owner's word or a done step, costs
them a round. `flow.py pins` runs it; `watch` is `coord-watch.py`'s `WATCH[pins-stale]` (through `tree_watch.py`):
N flagged waits and bugs, quieted by `coord-watch.py ack pins-stale` till N grows.

    python3 -I -X utf8 tools/work/flow.py pins [--work <main tree>/.work] [--store <folder>] [--days N] [--all]

- **The store** (`STORE`): `$NEWS_DATA`, else `~/.local/share/news` (the plug-in's `index.js` `DATA`); `items.json`,
  `checks.json` and `dones.json`. A pin is this project's when its `directory` is one of the repository's worktrees
  (`git worktree list`) or inside one; open as `news-core.js`'s `isOpen`: no check, or a check of another kind or
  text; and, but for a wait, no `dones.json` done line since its update (any session's).
- **Its hit:** the last line of `.work/coordinator-log.md` naming its tag as a whole word; that line's stamp
  (`2026-01-02 19:09`, `19:2x`, `~20`; an unstamped line: the nearest stamp above it). `newer`: the stamp is after the
  pin's last update. `merged`: main's log says its batch merged (`Log the <tag> merge.`, `Merge <ids>: ...`).
- Blocks, then waits on you, then bugs, flagged first; news (FYI) with `--all`. `--days N`: pins updated in the last N days.
Exit 0: it only reports; 2 a usage error.
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import os
import re
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STORE = Path(os.environ.get("NEWS_DATA") or Path.home() / ".local" / "share" / "news")
LEDGER = "coordinator-log.md"
SHORT = {"blocks": "blocks", "waits on you": "waits", "bug": "bug", "news": "news"}  # `news-core.js` `KINDS` order
STAMP = re.compile(r"^(?:- )?(\d{4}-\d{2}-\d{2}) ~?(\d{1,2})(?::(\d)([\dx]))?\b")
MERGED = re.compile(r"^(?:Log the (\S+) merge\.$|Merge ((?:[\w.-]+, )*[\w.-]+)[:,])")
ROUND_EXT = r"-(r[0-9]+|rev[0-9]*)"  # a round's or a review fix's branch suffix (`<id>-r2`, `<id>-rev2`): the
ROUND = re.compile(f"({ROUND_EXT})+$")  # one rule, for Python and for `git log -E --grep` (its readers import it)
GIT_S = 30  # the watchdog runs it: a hung git never holds its beat
TEXT = 60   # a pin's text shown
PIN = "\U0001F4CC"
USAGE = "usage: flow.py pins [--work <main tree>/.work] [--store <folder>] [--days N] [--all]"


class Pin:
    """A plain class: a dataclass needs `sys.modules`, which the kit's loaders (`flow.py`, `coord-watch.py`) skip."""
    def __init__(self, tag: str, kind: str, text: str, at: float):
        self.tag, self.kind, self.text, self.at = tag, kind, text, at  # at: its last update, s
        self.hit_line, self.hit = 0, ""  # its newest log line, 1-based; 0: none
        self.flag = ""                   # "newer", "merged" or ""


def git(repo: Path, *args: str) -> str:
    """Its stdout; "" when git fails or hangs."""
    try:
        out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=GIT_S)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout if out.returncode == 0 else ""


def load(store: Path, name: str, key: str) -> dict:
    try:
        got = json.loads((store / name).read_text(encoding="utf-8")).get(key)
    except (OSError, ValueError, AttributeError):
        return {}
    return got if isinstance(got, dict) else {}


def norm(path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def trees(repo: Path) -> list[str]:
    """The repository's worktrees, normalized; none when `repo` is no checkout."""
    return [norm(line[len("worktree "):]) for line in git(repo, "worktree", "list", "--porcelain").splitlines()
            if line.startswith("worktree ")]


def mine(directory, roots: list[str]) -> bool:
    d = norm(directory) if directory else ""
    return any(d == r or d.startswith(r.rstrip(os.sep) + os.sep) for r in roots) if d else False


def done_at(store: Path) -> dict[str, float]:
    """Each tag's newest done line in `dones.json` (`{"dones": [{"tag", "sessionID", "at"}]}`), ms."""
    try:
        got = json.loads((store / "dones.json").read_text(encoding="utf-8")).get("dones")
    except (OSError, ValueError, AttributeError):
        return {}
    out = {}
    for d in got if isinstance(got, list) else []:
        if isinstance(d, dict) and isinstance(d.get("at"), (int, float)):
            out[str(d.get("tag"))] = max(out.get(str(d.get("tag")), 0), d["at"])
    return out


def open_pins(store: Path, roots: list[str], days: float | None, now: float) -> list[Pin]:
    """This project's items with no check of their kind and text (a done line or a press writes one), and no done
    line since their last update (`pin-done-close`: the plugin writes the check only for a done of the session that
    pinned it, so bugs other sessions closed stayed listed). A wait or a block closes only by the owner's check or walk, never by
    a done line."""
    checks, dones, out = load(store, "checks.json", "checks"), done_at(store), []
    for tag, it in load(store, "items.json", "items").items():
        if not isinstance(it, dict) or not mine(it.get("directory"), roots):
            continue
        c = checks.get(tag)
        if isinstance(c, dict) and c.get("kind") == it.get("kind") and c.get("text") == it.get("text"):
            continue
        ms = it.get("updated") or it.get("created") or 0
        if it.get("kind") not in ("blocks", "waits on you") and dones.get(str(it.get("tag", tag)), -1) >= ms:
            continue
        at = ms / 1000
        if days is None or now - at <= days * 86400:
            out.append(Pin(str(it.get("tag", tag)), str(it.get("kind", "")), str(it.get("text", "")), at))
    return out


def when(line: str) -> float | None:
    """A log line's stamp, local time; `x` and `~` read as their earliest minute."""
    m = STAMP.match(line)
    try:
        return time.mktime(time.strptime(f"{m[1]} {m[2]}:{m[3] or 0}{(m[4] or '0').replace('x', '0')}",
                                         "%Y-%m-%d %H:%M")) if m else None
    except ValueError:
        return None


def hits(pins: list[Pin], ledger: str) -> None:
    """Each pin's newest log line and its time (the nearest stamp at or above it)."""
    if not pins:
        return
    word = re.compile(r"(?<![\w.-])(" + "|".join(re.escape(p.tag) for p in pins) + r")(?![\w-]|\.\w)", re.I)
    by = {p.tag.lower(): p for p in pins}
    stamp = None
    for n, line in enumerate(ledger.splitlines(), 1):
        stamp = when(line) or stamp
        for tag in {m[1].lower() for m in word.finditer(line)}:
            p = by[tag]
            p.hit_line, p.hit = n, line.strip()
            p.flag = "newer" if stamp and stamp > p.at else ""


def merged_ids(repo: Path) -> set[str]:
    """The batches main's log says merged (`ready.in_main`'s subjects), from one `git log`."""
    out = set()
    for m in filter(None, map(MERGED.match, git(repo, "log", "main", "--format=%s", "-n", "5000").splitlines())):
        got = {m[1]} if m[1] else set(m[2].split(", "))
        out |= got | {ROUND.sub("", i) for i in got}  # a review's branch (`<id>-rev`) merges its id too
    return out


def sweep(work: Path, days: float | None = None, now: float | None = None) -> list[Pin]:
    roots = trees(work.parent)
    pins = open_pins(STORE, roots, days, time.time() if now is None else now) if roots else []
    try:
        hits(pins, (work / LEDGER).read_text(encoding="utf-8", errors="replace"))
    except OSError:
        pass  # no log: every pin shows with no hit
    done = merged_ids(work.parent) if pins else set()
    for p in pins:
        p.flag = "merged" if p.tag in done else p.flag
    return sorted(pins, key=lambda p: (list(SHORT).index(p.kind) if p.kind in SHORT else 3, not p.flag, p.tag))


def watch(work: Path, _now: float = 0) -> list[str]:
    """The line while a wait or a bug pin is flagged; its count leads the text (`coord-watch.COUNTED`: an ack holds
    till it grows). No log or no store says nothing."""
    if not (work / LEDGER).is_file():
        return []
    flagged = [p for p in sweep(work) if p.flag and p.kind != "news"]
    return [f"WATCH[pins-stale]: {len(flagged)} open pin(s) a later log line or a merge may have "
            f"settled ({', '.join(p.tag for p in flagged[:6])}{', ...' if len(flagged) > 6 else ''}): `flow.py pins`; "
            f"close each settled one (`{PIN} [tag] done`) before any pin list or question"] if flagged else []


def why(p: Pin) -> str:
    seen = f"L{p.hit_line}: {p.hit[:100]}" if p.hit_line else "no log hit"
    return {"merged": f"its batch merged into main (main's log); {seen}", "newer": f"newer {seen}"}.get(p.flag, seen)


def main_work() -> Path:
    common = git(HERE, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return Path(common).parent / ".work"


def main(argv: list[str]) -> int:
    global STORE
    opts, args = {}, list(argv)
    while args:
        a = args.pop(0)
        if a == "--all":
            opts[a] = True
        elif a in ("--work", "--store", "--days") and args:
            opts[a] = args.pop(0)
        else:
            print(USAGE, file=sys.stderr)
            return 2
    try:
        days = float(opts["--days"]) if "--days" in opts else None
    except ValueError:
        print(USAGE, file=sys.stderr)
        return 2
    STORE = Path(opts["--store"]) if "--store" in opts else STORE
    work = Path(opts["--work"]) if "--work" in opts else main_work()
    got = sweep(work, days)
    shown = [p for p in got if p.kind != "news"]
    n = {k: sum(p.kind == k for p in got) for k in SHORT}
    print(f"pins {len(shown)} open of {work.parent} ({n['blocks']} blocks, {n['waits on you']} waits, {n['bug']} bug; {n['news']} news: "
          f"--all): {sum(bool(p.flag) for p in shown)} flagged ({work / LEDGER}; {STORE})")
    for p in got if opts.get("--all") else shown:
        text = p.text if len(p.text) <= TEXT else p.text[:TEXT - 3] + "..."
        stamp = time.strftime("%m-%d %H:%M", time.localtime(p.at))
        print(f"{'! ' if p.flag else ''}{SHORT.get(p.kind, p.kind)} {p.tag}  pinned {stamp}  {text}  | {why(p)}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
