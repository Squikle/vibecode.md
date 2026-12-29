"""The kit's files in a folder of the owner's: `Now.md` and all in `sessions/`. Git ignores both; every other file is the owner's.

The last line of each, a comment no viewer shows, holds the file's key and a digest of all above it. What is not, but for its
line ends, what that line says holds words of the owner's: it goes to a folder outside the vault before the kit writes.
"""
import contextlib
import hashlib
import os
import re
import uuid
from datetime import datetime
from pathlib import Path

import common

MARK = re.compile(rb"\A(.*)\n<!-- kit (\S+) [0-9a-f]{16} -->", re.S)       # the last one, whatever was typed below it
OLD = re.compile("""---\ntags:\n  - "[\\w-]+/now"\n---\n# Now\n(?:
The coordinator's jobs show here once `tools/vault/vault_now\\.py` has run \\(`tools/vault/README\\.md`\\)\\.\n|\
_(?:state of [\\d: -]+ \u00b7 )?built [\\d: -]+ from the coordinator's checkpoint \u00b7 \\d+ jobs?_\n
\\| State \\| Job \\|[\\w |]+\\|\n[|-]+\n(?:\\| (?:building|reviewing|gate|idle|waiting|done) \\|[^\n]*\\|\n)*(?:\n(?:- couldn't read row \\d+\n)+)?)\
""".encode("utf-8"))                                       # `Now.md` as the kit before this one wrote it: a table, or a word that it comes
LINES = ("/Now.md", "/sessions/", ".*.????????.tmp")       # the last: what `common.write` and `put` name a file for a moment
SAMPLES = ("Now.md", ".Now.md.00000000.tmp", *(f"sessions/{x}" for x in ("kit.00000000.md", ".kit.00000000.tmp", "old/kit.00000000.md", "old/.kit.00000000.tmp")))


def seal(key, body):
    """`body`, which ends with a line break, and its last line."""
    digest = hashlib.sha256(f"{key}\n{body}".encode("utf-8")).hexdigest()[:16]
    return f"{body}\n<!-- kit {key} {digest} -->\n"


def raw(path):
    """The bytes of a file, None when there is none. One that cannot be read is an error: nobody may write over it."""
    try:
        return common._again(Path(path).read_bytes, path)
    except FileNotFoundError:
        return None


def lines(data):
    """The bytes with the line ends the kit writes. An editor, git or a sync tool may have changed those: no word is lost with them."""
    data = data.removeprefix(b"\xef\xbb\xbf").replace(b"\r\n", b"\n")
    return data if data.endswith(b"\n") else data + b"\n"


def key_of(data):
    found = MARK.search(data)
    return found[2].decode("utf-8", "replace") if found else None


def body_of(data):
    data = lines(data)
    found = MARK.search(data)
    return (found[1] if found else data).decode("utf-8", "replace")


def intact(data):
    """Is this, but for its line ends, what the kit wrote?"""
    return bool(MARK.search(data)) and lines(data) == seal(key_of(data), body_of(data)).encode("utf-8")


class Shelf:
    """`live/` of the vault. `away`: the folder for the owner's texts; `kept`: those that went there in this run."""

    def __init__(self, live, away):
        self.live, self.away, self.kept = Path(live), Path(away), []

    def put(self, path, text):
        """Writes a file of the kit's."""
        seen = self.rescue(path)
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
        """Keeps what stands at `path` unless it is the kit's, word for word, or the old kit's. Returns its bytes."""
        data = raw(path)
        if data is not None and not intact(data) and not OLD.fullmatch(lines(data)):
            self._keep(path, data)
        return data

    def _keep(self, path, data):
        self.away.mkdir(parents=True, exist_ok=True)
        same = next((p for p in self.away.glob("*.md") if raw(p) == data), None)    # by this run, or by one that was killed after it
        if same:
            self.kept += [same] * (same not in self.kept)
            return
        for n in range(1, 1000):
            to = self.away / f"{datetime.now():%Y-%m-%d %H-%M-%S}{f' {n}' * (n > 1)} {path.name}"
            with contextlib.suppress(FileExistsError), open(to, "xb") as file:
                file.write(data)
                file.flush(), os.fsync(file.fileno())       # else a power cut may leave the kit's new text and an empty copy
                self.kept.append(to)
                return
        raise FileExistsError(f"999 texts of this second in {self.away}")

    def check(self):
        """On every run, before anything is written: git ignores the page and the folder of the notes. Else `live/` gets a list
        that says so; one that is there is not touched. Returns the notes that git stores all the same, those in `old/` too."""
        seen, stored = self._seen(), self._stored()
        if seen - stored:
            ignore = self.live / ".gitignore"
            if ignore.exists():
                common.refuse(f"git would store the kit's page and notes in {self.live}, with the owner's words",
                              f"add these {len(LINES)} lines to {ignore}: {' '.join(f'`{x}`' for x in LINES)}")
            common.write(ignore, "\n".join(["/.gitignore", *LINES]) + "\n")
            seen = self._seen()
        if "Now.md" in seen:
            common.refuse(f"git stores {self.live / 'Now.md'}, where the kit's page would show it the owner's words",
                          'ask the owner whether that page is theirs. They ask for it in their own `build` chat, for that folder: git mv it to another name if it is, else git rm --cached Now.md')
        return [x for x in sorted(stored) if x.startswith("sessions/") and key_of(raw(self.live / x) or b"")]

    def _seen(self):
        """Which of the samples git would store, or stores."""
        done = self._git("check-ignore", "--", *SAMPLES)
        if done.returncode not in (0, 1):
            try:
                common.root(self.live)
            except common.Refused:                          # in no repository: nothing can store them
                return set()
            common.refuse(f"git cannot say what it ignores in {self.live}: {done.stderr.strip()}", "see git's message")
        return set(SAMPLES) - set(done.stdout.splitlines())

    def _stored(self):
        """What git has of the page and the notes folder. Nothing in no repository; `_seen` told a git that fails."""
        return set(self._git("ls-files", "-z", "--", "Now.md", "sessions").stdout.split("\0")) - {""}

    def _git(self, *args):
        return common.run(["git", "-c", "core.quotepath=off", *args], 60, cwd=self.live)
