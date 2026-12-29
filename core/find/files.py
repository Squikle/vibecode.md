"""Docs (what git tracks in the main checkout, and in the hidden folder beside its code) and reports (the notes in `.work/`) as two sources."""
import datetime
import functools
import os
import re
import stat
from pathlib import Path

import common
from find.chats import Unread, pieces as cut
from find.mask import mask

TEXT = (".md", ".txt", ".rst")
BIG = 1_000_000  # bytes: past this a note in `.work/` is a log, and is named in the answer; a doc is read at any size
DEEP = 4  # folders below `.work/`
COPIES = {".git", ".obsidian"}  # a folder with one of these inside is a clone or a generated vault
SKIP = {"node_modules", "kit", "ci"}
PACK = re.compile(r"^pack\b.*\.md$", re.I)  # a review pack: a copy of code and diffs
PRIVATE = re.compile(r"secret|passw|credential|api[-_ ]?keys?\b|\.env\b|\bid_(?:rsa|dsa|ecdsa|ed25519)"
                     r"|logins?(?:\.[^/]*)?$|\.(?:pem|key|pfx|p12|ppk|netrc|npmrc)$", re.I)
PRIVATE_NAME, OUTSIDE, GONE = "a private name", "a link out of this project", "gone, or a link to nothing"
HEADING = re.compile(r"^(#{1,6})\s+(.*)")
RULE = re.compile(r"^\|[\s|:-]+\|?$")
DATE = re.compile(r"\b20\d\d-[01]\d-[0-3]\d\b")
LINES = 12  # of one paragraph or list
ONE_BY_ONE = 5  # so many files are asked of git each alone; more by one pass over its log


def _iso(seconds):
    return datetime.datetime.fromtimestamp(seconds).isoformat(timespec="seconds")


def _linked(st):
    """A symbolic link, or a junction of Windows."""
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400


def _tops():
    """The checkouts whose docs count: the project's own and, where there is one, the hidden folder."""
    return list(dict.fromkeys((common.project(), common.home())))


class Found:
    """The files of one source, and those that stay out, by reason. `is_doc(path)`: it is no log, however big it is."""

    def __init__(self, is_doc):
        self.is_doc = is_doc
        self.ours, self.items, self.out, self.unread = {common.home(), common.main_tree(common.place())}, {}, {}, []

    def real(self, path):
        """Where a path really ends: its place in this project's checkout or worktree; None when that is elsewhere."""
        try:
            at = Path(os.path.realpath(path))
            return at.relative_to(common.root(at)).as_posix() if common.main_tree(at) in self.ours else None
        except (common.Refused, OSError, ValueError, IndexError):
            return None

    def add(self, path, rel, real, look):
        """`real`: as above, for the path without its last part's link; `look()`: its `stat`, the link's own."""
        try:
            st = look()
            if _linked(st):
                real, st = self.real(path), os.stat(path)
            if real is None:
                self.leave(OUTSIDE, rel)
            elif PRIVATE.search(rel) or PRIVATE.search(real) or mask(rel) != rel:  # a key in the name of a file
                self.leave(PRIVATE_NAME, rel)
            elif st.st_size > BIG and not self.is_doc(path):
                self.leave(f"over {BIG // 1_000_000} MB", rel)
            else:
                self.items[rel] = {"mark": f"{st.st_size}:{st.st_mtime_ns}", "name": "", "role": None, "path": str(path),
                                   "at": _iso(st.st_mtime)}
        except FileNotFoundError:
            self.leave(GONE, rel)
        except OSError as e:
            self.unread.append(f"NOT READ {rel}: {e.strerror}")

    def leave(self, why, rel):
        self.out.setdefault(why, []).append(rel)

    def all(self):
        notes = [f"left out, {why}: {', '.join(sorted(names)[:3])}{f' and {len(names) - 3} more' * (len(names) > 3)}"
                 for why, names in self.out.items()]
        return self.items, self.unread + notes


def docs():
    try:
        names = {top: common.git("ls-files", "-z", "--", *common.settings()["docs"], cwd=top).split("\0") for top in _tops()}
    except common.Refused as e:
        raise Unread(e.why)
    found, folders = Found(is_doc=lambda path: True), {}
    for top, rel in ((top, rel) for top in names for rel in names[top] if rel.lower().endswith(TEXT)):
        folder, _, name = (top / rel).as_posix().rpartition("/")
        if folder not in folders:  # a tracked folder may be a link by now
            folders[folder] = found.real(folder)
        real = folders[folder]
        shown = rel if top == common.project() else f"{common.HIDDEN}/{rel}"  # both may have a file of this name
        found.add(top / rel, shown, real and f"{real}/{name}", functools.partial(os.lstat, top / rel))
    return found.all()


def _docs_folder():
    """The project's docs, which may stand in `.work/`; None when the setting names no folder that docs may stand in."""
    try:
        return common.docs()
    except common.Refused:  # the search goes on without it
        return None


def reports():
    work, docs_folder = common.work(), _docs_folder()
    found = Found(is_doc=lambda path: docs_folder is not None and Path(path).is_relative_to(docs_folder))
    vault = common.home() / str(common.settings()["vault"])

    def walk(folder, rel, real, depth):
        try:
            entries = list(os.scandir(folder))
        except FileNotFoundError:  # gone while we looked
            return found.leave(GONE, rel)
        except OSError as e:
            return found.unread.append(f"NOT READ {rel}: {e.strerror}")
        if depth and COPIES & {e.name for e in entries}:
            return
        for e in entries:
            name = f"{rel}/{e.name}"
            try:
                inside = e.is_dir()
                below = found.real(e.path) if inside and _linked(e.stat(follow_symlinks=False)) else f"{real}/{e.name}"
            except OSError as why:
                found.unread.append(f"NOT READ {name}: {why.strerror}")
                continue
            if inside:
                if depth < DEEP and e.name not in SKIP and e.name[0] != "." and Path(e.path) != vault:
                    walk(e.path, name, below, depth + 1) if below else found.leave(OUTSIDE, name)
            elif name.lower().endswith(".md") and not PACK.search(e.name):
                found.add(e.path, name, below, functools.partial(e.stat, follow_symlinks=False))
    if work.is_dir():
        real = found.real(work)
        walk(work, ".work", real, 0) if real else found.leave(OUTSIDE, ".work")
    return found.all()


def date(items):
    """Gives each doc the time of its last commit: a checkout stamps every file with the time of the checkout."""
    left = {Path(item["path"]): item for item in items.values()}
    for top in reversed(_tops()):  # the hidden folder first: it lies in the project's
        mine, out = {at.relative_to(top).as_posix(): left.pop(at) for at in [*left] if at.is_relative_to(top)}, {}
        few = len(mine) <= ONE_BY_ONE
        for ask in [["-1", "--", rel] for rel in mine] if few else [["--", *common.settings()["docs"]]]:
            log = common.git("log", "--format=%x00%ct", "--name-only", "--no-renames", *ask, cwd=top)
            for block in log.split("\0")[1:]:
                when, *names = [line for line in block.split("\n") if line]
                for name in names:
                    out.setdefault(name, _iso(int(when)))
        for rel, item in mine.items():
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
        if text is None:
            raise FileNotFoundError("gone")
    except (common.Refused, OSError, UnicodeDecodeError) as e:
        raise Unread(f"{type(e).__name__}: {e}")
    out = []
    for line, head, body in pieces(mask(text)):
        # A long-lived page holds old decisions: the newest day that a piece names is its age.
        named = max((d for d in DATE.findall(f"{head} {body}") if d <= item["at"][:10]), default=None)
        at = item["at"] if named in (None, item["at"][:10]) else f"{named}T12:00:00"
        out += [(str(line), n, "file", at, head[:200], part, "") for n, part in enumerate(cut(body))]
    return None, out, None
