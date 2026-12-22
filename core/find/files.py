"""Docs (what git tracks in the main checkout) and reports (the notes in `.work/`) as two sources."""
import datetime
import os
import re
from pathlib import Path

import common
from find.chats import Unread, pieces as cut
from find.mask import mask

TEXT = (".md", ".txt", ".rst")
BIG = 1_000_000  # bytes: past this it is a log, and is named in the answer
DEEP = 4  # folders below `.work/`
COPIES = {".git", ".obsidian"}  # a folder with one of these inside is a clone or a generated vault
SKIP = {"node_modules", "kit", "ci"}
PACK = re.compile(r"^pack\b.*\.md$", re.I)  # a review pack: a copy of code and diffs
PRIVATE = re.compile(r"secret|passw|credential|\.env\b|id_rsa", re.I)
HEADING = re.compile(r"^(#{1,6})\s+(.*)")
RULE = re.compile(r"^\|[\s|:-]+\|?$")
DATE = re.compile(r"\b20\d\d-[01]\d-[0-3]\d\b")
LINES = 12  # of one paragraph or list
ONE_BY_ONE = 5  # so many files are asked of git each alone; more by one pass over its log


def _iso(seconds):
    return datetime.datetime.fromtimestamp(seconds).isoformat(timespec="seconds")


def _item(path, st):
    return {"mark": f"{st.st_size}:{st.st_mtime_ns}", "name": "", "role": None, "path": str(path), "size": st.st_size,
            "at": _iso(st.st_mtime)}


def _kept(found):
    big = sorted(rel for rel, item in found.items() if item["size"] > BIG)
    private = sorted(rel for rel in found if PRIVATE.search(rel))
    notes = []
    for why, names in ((f"over {BIG // 1_000_000} MB", big), ("a private name", private)):
        if names:
            more = f" and {len(names) - 3} more" if len(names) > 3 else ""
            notes.append(f"left out, {why}: {', '.join(names[:3])}{more}")
    return {rel: item for rel, item in found.items() if rel not in {*big, *private}}, notes


def docs():
    try:
        top = common.main_checkout()
        names = common.git("ls-files", "-z", "--", *common.settings()["docs"], cwd=top).split("\0")
    except common.Refused as e:
        raise Unread(e.why)
    out = {}
    for rel in names:
        if rel.lower().endswith(TEXT):
            try:
                out[rel] = _item(top / rel, os.stat(top / rel))
            except FileNotFoundError:  # deleted, and not committed yet
                continue
            except OSError as e:
                raise Unread(f"{rel}: {e.strerror}")
    return _kept(out)


def reports():
    work, out, notes = common.work(), {}, []
    vault = common.main_tree() / str(common.settings()["vault"])

    def walk(folder, rel, depth):
        try:
            entries = list(os.scandir(folder))
            if depth and COPIES & {e.name for e in entries}:
                return
            for e in entries:
                name = f"{rel}/{e.name}"
                if e.is_dir(follow_symlinks=False):
                    if depth < DEEP and e.name not in SKIP and e.name[0] != "." and Path(e.path) != vault:
                        walk(e.path, name, depth + 1)
                elif name.lower().endswith(".md") and not PACK.search(e.name):
                    out[name] = _item(e.path, e.stat())
        except FileNotFoundError:  # gone while we looked
            pass
        except OSError as e:
            notes.append(f"NOT READ {rel}: {e.strerror}")
    if work.is_dir():
        walk(work, ".work", 0)
    kept, more = _kept(out)
    return kept, notes + more


def date(items):
    """Gives each doc the time of its last commit: a checkout stamps every file with the time of the checkout."""
    top, out = common.main_checkout(), {}
    few = len(items) <= ONE_BY_ONE
    for ask in [["-1", "--", rel] for rel in items] if few else [["--", *common.settings()["docs"]]]:
        log = common.git("log", "--format=%x00%ct", "--name-only", "--no-renames", *ask, cwd=top)
        for block in log.split("\0")[1:]:
            when, *names = [line for line in block.split("\n") if line]
            for name in names:
                out.setdefault(name, _iso(int(when)))
    for rel, item in items.items():
        item["at"] = out.get(rel, item["at"])


def pieces(text):
    """[(first line, headings, text)]: paragraphs, lists and single table rows, each under its headings."""
    out, para, heads, start, fence = [], [], [], 0, False

    def flush():
        if para:
            out.append((start, " > ".join(h for h in heads if h), "\n".join(para)))
            para.clear()
    for n, line in enumerate(text.splitlines(), 1):
        bare = line.strip()
        if bare.startswith(("```", "~~~")):
            fence = not fence
        elif not fence and (m := HEADING.match(line)):
            flush()
            heads = (heads + [""] * 6)[:len(m[1]) - 1] + [m[2].strip()]
            continue
        elif not fence and bare.startswith("|"):
            flush()
            if not RULE.match(bare):
                out.append((n, " > ".join(h for h in heads if h), line))
            continue
        if not bare:
            flush()
            continue
        start = start if para else n
        para.append(line)
        if len(para) >= LINES:
            flush()
    flush()
    return out


def read(rel, item, last):
    """As `chats.read`; a changed file is read whole."""
    try:
        text = common.read(item["path"])
    except (common.Refused, OSError, UnicodeDecodeError) as e:
        raise Unread(f"{type(e).__name__}: {e}")
    out = []
    for line, head, body in pieces(mask(text or "")):
        # A long-lived page holds old decisions: the newest day that a piece names is its age.
        named = max((d for d in DATE.findall(f"{head} {body}") if d <= item["at"][:10]), default=None)
        at = item["at"] if named in (None, item["at"][:10]) else f"{named}T12:00:00"
        out += [(str(line), n, "file", at, head[:200], part) for n, part in enumerate(cut(body))]
    return None, out, None
