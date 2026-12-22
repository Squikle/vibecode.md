"""The kit's own files in a folder of the owner's: nothing of the owner's is lost, shown to git, or hidden from it.

The last line of each file, a comment no viewer shows, holds the file's key and a digest of all above it. A file that is not
byte for byte what that line says holds something of the owner's: it is kept beside, under a clear name, before the kit writes.
"""
import contextlib
import hashlib
import os
import re
import uuid
from pathlib import Path

import common

MARK = re.compile(rb"\n(<!--|#) kit (\S+) ([0-9a-f]{16})(?: -->)?\s*\Z")
LINE = re.compile(rb"^<!-- kit \S+ [0-9a-f]{16} -->", re.M)           # anywhere: the text came from the kit, whatever was typed around it
TEMP = ".*.????????.tmp"              # what `common.write` and `put` name a file for a moment
LINES = ("/Now.md", "/Now (your copy*).md", "/sessions/", TEMP)          # all the kit may write, for a list of the owner's own


def seal(key, body, sign="<!--"):
    """`body`, which ends with a line break, and its last line."""
    digest = hashlib.sha256(f"{key}\n{body}".encode("utf-8")).hexdigest()[:16]
    return f"{body}\n{sign} kit {key} {digest}{' -->' if sign == '<!--' else ''}\n"


def raw(path):
    """The bytes of a file, None when there is none. One that cannot be read is an error: nobody may write over it."""
    try:
        return common._again(Path(path).read_bytes, path)
    except FileNotFoundError:
        return None


def key_of(data):
    found = MARK.search(data)
    return found[2].decode("utf-8", "replace") if found else None


def body_of(data):
    return MARK.sub(b"", data).decode("utf-8", "replace")


def intact(data):
    """Is this, to the last byte, what the kit wrote?"""
    found = MARK.search(data)
    return bool(found) and data == seal(key_of(data), body_of(data), found[1].decode()).encode("utf-8")


class Shelf:
    """`live/` of the vault. `kept`: where the owner's texts went in this run; `record`: the file that remembers which files
    without a line of the kit's are private all the same: the page, and copies of what git was not to see."""

    def __init__(self, live, record=None):
        self.live, self.kept, self.hidden, self.repo, self.record = Path(live), [], set(), True, record
        self.list = self.live / ".gitignore"
        try:
            common.root(live)
        except common.Refused:                              # in no repository: nothing can store it
            self.repo = False
        try:
            self.private = {Path(name) for name in (common.read(record) if record else None) or []}
        except (common.Refused, TypeError):                 # damaged: their names say enough
            self.private = {self.live / "Now.md", *self.live.rglob("*(your copy*).md")}

    # ---- writing ----

    def put(self, path, text):
        """Writes a file of the kit's."""
        seen = self.rescue(path)
        self.hide([path])
        # A second name for the old file: what the owner saves while the new one is being written is found there.
        last = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
        with contextlib.suppress(OSError):                  # no file yet, or a disk without second names
            os.link(path, last)
        try:
            common.write(path, text)
        finally:
            if last.exists():
                now = last.read_bytes()
                if now != seen:
                    self._keep(path, now)
                last.unlink()

    def rescue(self, path):
        """Keeps what stands at `path` unless it is the kit's to the last byte. Returns its bytes."""
        data = raw(path)
        if data is not None and not intact(data):
            if self.repo and self._git("ls-files", "--error-unmatch", "--", self._name(path)).returncode == 0:
                common.refuse(f"git stores {path}, and the kit's page there would hold the owner's words",
                              'git mv it to another name, or give another folder: kit owner set vault "<folder>"')
            self._keep(path, data)
        return data

    def _keep(self, path, data):
        # The kit's text is private whatever git sees now, and what git was not to see before, it does not see after.
        private = bool(LINE.search(data)) or self.repo and not self.ask([path])
        data = MARK.sub(b"\n", data)                        # with the kit's line the copy would pass for the file itself
        for n in range(1, 1000):
            to = path.with_name(f"{path.stem} (your copy{f' {n}' * (n > 1)}){path.suffix}")
            there = raw(to)
            if there is None or there == data:
                if private and to not in self.kept:         # else it was judged before the kit hid the name of the page
                    self.own(to)
                if there is None:
                    with open(to, "xb") as file:
                        file.write(data)
                self.kept += [to] * (to not in self.kept)
                return
        raise FileExistsError(f"{path.name} and 999 copies of it")

    def move(self, path, to):
        self.hide([to])
        to.parent.mkdir(parents=True, exist_ok=True)
        os.replace(path, to)

    # ---- git ----

    def guard(self):
        """Once a run, before anything is written: git may see by now what it did not see when it was written, as after a
        `git init` or without a line somebody took out. Returns what only the owner can put right."""
        if not self.repo:
            return []
        done = self._git("ls-files", "-z", "-t", "--cached", "--others", "--exclude-standard")     # one question for all files
        if done.returncode:
            common.refuse(f"git cannot say what it sees in {self.live}: {done.stderr.strip()}", "see git's message")
        seen = [(self.live / line[2:], line[0] != "?") for line in done.stdout.split("\0") if line.endswith(".md")]
        ours = [(path, stored) for path, stored in seen if path in self.private or LINE.search(raw(path) or b"")]
        self.hide([path for path, stored in ours if not stored])
        return [f"git stores {self._name(path)}, which holds your words: git rm --cached \"{self._name(path)}\", in {self.live}"
                for path, stored in ours if stored]

    def own(self, path):
        """From now on private, also when nothing in it tells."""
        self.hide([path])
        if path not in self.private:
            self._remember(self.private | {path})

    def _remember(self, paths):
        self.private = paths
        if self.record:
            common.write(self.record, sorted(p.as_posix() for p in paths))

    def ask(self, paths):
        """Which of these git would store, or stores."""
        ask = [p for p in dict.fromkeys(paths) if p not in self.hidden] if self.repo else []
        for i in range(0, len(ask), 100):
            names = {self._name(p): p for p in ask[i:i + 100]}
            done = self._git("check-ignore", "--", *names)
            if done.returncode not in (0, 1):
                common.refuse(f"git cannot say what it ignores in {self.live}: {done.stderr.strip()}", "see git's message")
            self.hidden |= {names[line] for line in done.stdout.splitlines() if line in names}
        return [p for p in ask if p not in self.hidden]

    def hide(self, paths, line=None):
        """Git ignores these files, by a line for each that nothing else hides. Before one is written, as it holds the owner's words."""
        seen = self.ask(paths)
        if not seen:
            return
        now = raw(self.list)
        if now is not None and not intact(now):             # the owner's own list: the kit writes nothing into it
            common.refuse(f"git would store the kit's files in {self.live}, such as {'Now.md' if line else self._name(seen[0])}, with the owner's words",
                          f"add these {len(LINES)} lines to {self.list}: {' '.join(f'`{x}`' for x in LINES)}")
        self._list([*self._lines(now), *([line] if line else map(self._line, seen))])
        for path in self.ask(seen)[:1]:
            stored = self._git("ls-files", "--error-unmatch", "--", self._name(path)).returncode == 0
            common.refuse(f"git would store {path}, which holds the owner's words",
                          f"git rm --cached \"{self._name(path)}\", there" if stored else f"add the line {line or self._line(path)} to {self.list}")

    def tidy(self):
        """Takes out the lines of files that are gone, so that they never hide one of the owner's."""
        gone = {p for p in self.private if p.is_relative_to(self.live) and not p.exists()}
        if gone:
            self._remember(self.private - gone)
        now = raw(self.list) if self.repo else None
        if now is not None and intact(now):
            have = self._lines(now)
            left = [x for x in have if not x.startswith("/") or (self.live / re.sub(r"\\(.)", r"\1", x[1:])).exists()]
            if left != have:
                self._list(left)

    def _lines(self, data):
        return [x for x in body_of(data).splitlines() if x] if data else ["/.gitignore", TEMP]

    def _list(self, lines):
        common.write(self.list, seal("ignore", "\n".join(dict.fromkeys(lines)) + "\n", "#"))

    def _line(self, path):
        return "/" + re.sub(r"([\\*?\[\]])", r"\\\1", self._name(path))

    def _name(self, path):
        return path.relative_to(self.live).as_posix()

    def _git(self, *args):
        return common.run(["git", "-c", "core.quotepath=off", *args], 60, cwd=self.live)
