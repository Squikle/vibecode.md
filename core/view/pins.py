"""Pins of the owner's own list (`/todo` in OpenCode), written by code and closed by code: a merged job is news, a stopped one
a bug, what waits on them a wait. One pin a job, one a question.

The news plug-in's own program writes them, so all its rules hold; its files are only read here. No plug-in on this machine: no pins,
the page has it all. A pin of another project, of an agent or of the owner is never touched. What the owner ticked off stays so. What an AI
ticked off, or a walk through the list in some other chat, comes back while it waits: no answer came to the project with that."""
import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import common
from view.now import OWNERS, stamp, stop_text, unmarked, waits

BY, SHOWN = "kit", 180                  # who a check is by; signs of a pin, the plug-in keeps 200
NEWS = timedelta(hours=24)              # so long a merged job stays news
WAIT, BUG, TELL = "waits on you", "bug", "news"
ASKED = re.compile(r"Question \d+\b")   # so begins the pin of a question, and no other


def program():
    """The command that writes pins, or None."""
    home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    path, node = home / "opencode" / "plugins" / "news" / "pins.js", shutil.which("node")
    return [node, str(path)] if node and path.is_file() else None


def store():
    return Path(os.environ.get("NEWS_DATA") or Path.home() / ".local" / "share" / "news")


def update(f, name, top, by, chat=None, lanes=()):
    """`f`: the page's facts; `name`, `top`: the project and its folder; `by`: `program()`; `chat`: the owner's, which a pin opens;
    `lanes`: the folders of its jobs, where agents pin too. Returns the pins that somebody else wrote about a job merged since."""
    items, checks = (_kept(store() / f"{x}.json", x) for x in ("items", "checks"))
    want, mine = wanted(f), _mine(items, top)
    put, close, reopen = plan(want, f, name, top, items, checks, chat)
    f["ticked"] = {int(what[9:]) for what in want if re.fullmatch(r"question-\d+", what) and (tag := _tag(name, what, top, items, mine)) in mine
                   and _checked(mine[tag], checks.get(tag)) and checks[tag].get("by") != BY}         # the page says that no answer came
    old = settled(f, [top, *lanes], items, checks, common.read(store() / "dones.json"))
    if put:
        lines = "".join(f"\U0001F4CC [{tag}] {kind}: {text}\n" for tag, kind, text in put)
        _run([*by, "capture", "--session", chat or BY, "--dir", str(top), "--title", name, "--by", BY], lines)
    for act, tags in (("close", close), ("reopen", reopen)):
        for tag in tags:
            _run([*by, act, tag, *(["--by", BY] if act == "close" else [])])
    return old


def wanted(f):
    """{what: (kind, text)}, `what` being a job's id or a key of `now.waits`. The last one of a job counts: a wait before a bug before news."""
    out, names = {}, f["names"]
    for b in f["batches"]:
        title = f"\"{b['title']}\""
        if b.get("merged_at") and f["now"] - b["merged_at"] < NEWS:
            out[b["id"]] = TELL, f"{title} is in the project" + (f". Try: {b['try']}" if b["try"] else "")
        if b["state"] == "stopped" and OWNERS not in b["why"]:
            out[b["id"]] = BUG, f"{title} stands still: {stop_text(b, names)}"
        elif b.get("after_error"):
            out[b["id"]] = BUG, f"{title} is in the project, but a step after it failed"
    for key, _, text in waits(f):
        kind, _, what = key.partition(":")
        out[what if kind in ("held", "push") else key.replace(":", "-")] = WAIT, text
    return {what: (kind, _cut(unmarked(text))) for what, (kind, text) in out.items()}


def plan(wanted, f, name, top, items, checks, chat=None):
    """([(tag, kind, text)] to write, tags to close, tags to open again). Touches nothing. `chat`: known now, for a pin that has none yet."""
    put, close, reopen, tags, mine = [], [], [], {}, _mine(items, top)
    for what, (kind, text) in wanted.items():
        tag = _tag(name, what, top, items, mine)
        tags[tag], has, check = what, mine.get(tag), checks.get(tag)
        if not has or (has.get("kind"), has.get("text")) != (kind, text) or chat and has.get("sessionID") == BY and not _checked(has, check):
            put.append((tag, kind, text))
        elif _checked(has, check) and check.get("by") in ((BY, "walk", "ai") if kind == WAIT else (BY,)):
            reopen.append(tag)
    over = {_tag(name, old, top, items, mine) for old in f["over"] if old}
    for tag, x in mine.items():
        if tag in tags or _checked(x, checks.get(tag)):
            continue
        fresh = x.get("kind") == TELL and f["now"].timestamp() - (x.get("updated") or 0) / 1000 < NEWS.total_seconds()
        known = not f["partial"] or f.get("asks_whole") and ASKED.match(str(x.get("text")))        # else what it waits for may only be unread
        if x.get("kind") == TELL and (tag in over or not fresh) or x.get("kind") != TELL and known:
            close.append(tag)
    return put, close, reopen


def settled(f, folders, items, checks, dones):
    """The texts of open pins which an agent wrote about a job before that job was merged. Only named: they are not the kit's to close."""
    merged, said = {b["id"]: b["merged_at"] for b in f["batches"] if b.get("merged_at")}, {}
    for x in (dones.get("dones") if isinstance(dones, dict) else None) or []:                       # `[tag] done`, in anybody's chat
        said[x.get("tag")] = max(x.get("at") or 0, said.get(x.get("tag"), 0))
    return [str(x.get("text")) for tag, x in items.items()
            if tag in merged and not _kits(x) and any(_same(x.get("directory"), folder) for folder in folders) and not _checked(x, checks.get(tag))
            and (x.get("kind") not in (TELL, BUG) or said.get(tag, -1) < (x.get("updated") or 0))   # a wait ends only by the owner's word
            and (at := stamp((x.get("updated") or 0) / 1000)) and at < merged[tag]]


def _tag(name, what, top, items, mine):
    """`<project>.<what>`, as the plug-in takes it: at most 40 signs. One that stands for something else already gets a mark of its own."""
    plain = re.sub(r"[^a-z0-9._-]+", "-", f"{name}.{what}".lower()).lstrip("._-") or "pin"
    marked = f"{plain[:33]}-{hashlib.sha256(f'{top}|{what}'.encode()).hexdigest()[:6]}"
    return marked if len(plain) > 40 or marked in mine or plain in items and plain not in mine else plain


def _mine(items, top):
    return {tag: x for tag, x in items.items() if _kits(x) and _same(x.get("directory"), top)}


def _kits(item):
    return str(item.get("messageID")).startswith(f"{BY}-")


def _checked(item, check):
    return bool(check) and (check.get("kind"), check.get("text")) == (item.get("kind"), item.get("text"))


def _same(folder, top):
    return bool(folder) and os.path.normcase(os.path.normpath(folder)) == os.path.normcase(os.path.normpath(top))


def _cut(text):
    text = " ".join(text.split())
    text = text if len(text) <= SHOWN else text[:SHOWN].rsplit(" ", 1)[0] + "…"
    return text.strip("*_ ")            # the plug-in takes them away, and then it would never be the same text


def _kept(path, key):
    """The plug-in's own file: another program may be writing it, and nothing in it is a reason to end here."""
    try:
        found = json.loads(path.read_text(encoding="utf-8")).get(key)
    except FileNotFoundError:
        return {}
    return {tag: x for tag, x in found.items() if isinstance(x, dict)}


def _run(args, text=""):
    done = subprocess.run(args, input=text.encode("utf-8"), capture_output=True, timeout=30, **({"creationflags": subprocess.CREATE_NO_WINDOW} if common.WIN else {}))
    if done.returncode not in (0, 1):   # 1: somebody closed it a moment ago
        raise OSError((done.stderr or done.stdout).decode("utf-8", "replace").strip()[-200:] or f"exit {done.returncode}")
