"""The only code that writes a note, so that no word of the owner's is ever lost.

`.vaultify/base/<note>` is what the build last brought there: a note equal to it is written over, a changed one gets the new
docs by a merge of three. Where both changed the same line, the owner's note stays and the new one waits in
`.vaultify/conflicts/<note>`. A note is swapped whole, and what stood there until that moment is looked at once more: saved
in between, it is put back and merged anew, or gets a note of its own in `saved/`. A build that is cut off leaves each note old
or new, and `.vaultify/next/<note>`, from which the next one sees how far it came. A file that another program holds waits for
the next build."""
import contextlib
import errno
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import common
from vault import bases

HUB_LINE = re.compile(rb"(?m)^> \[!info\] rev \S+ \xc2\xb7 built \d{4}-\d\d-\d\d \d\d:\d\d(?= )")
FRONT = re.compile(rb"\A---\r?\n(.*?\r?\n)??---\r?\n", re.S)
OLDER = ((rb"\bwaits_for\b", b"waits_on"), (rb"\bfor_(?!owner\b)\w+(?= == true)", b"for_owner"))
ALWAYS_NEW = ("rev", "source_hash")          # the build's own; nobody's word
BUILDING = "building"                        # stands there while notes are written: a build that was cut off leaves it
HELD_S = 1                                   # tried again so long while another program has the file
QUIET_S = 0.5                                # an edit younger than this may still be on its way to the disk
TRIES = 5                                    # saves between look and swap that are followed in one build
SAVED = re.compile(r" [0-9a-f]{6}(\.\w+)?$")  # how the name of a note ends that `_aside` made
WIN_PATH = 247                               # from here on Windows may refuse a folder's path, a file's from 260 on


def h12(data):
    return hashlib.sha256(data).hexdigest()[:12]


def stable(data):
    """The bytes without the commit in the properties and the hub's minute: they alone rewrite nothing. A line `rev: ...`
    further down is the owner's."""
    if m := FRONT.match(data):
        data = re.sub(rb"(?m)^rev: .*\n", b"", m[0]) + data[m.end():]
    return HUB_LINE.sub(b"", data)


def bytes_of(path):
    with contextlib.suppress(FileNotFoundError, NotADirectoryError):
        return path.read_bytes()


def save(path, data):
    if bytes_of(path) != data:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name[:40] + ".tmp")
        temp.write_bytes(data)
        os.replace(temp, path)


def saved(vault):
    """The notes in `saved/` that hold a save of the owner's, until they are moved, renamed or deleted."""
    return sorted(p.relative_to(vault).as_posix() for p in (vault / "saved").glob("*") if SAVED.search(p.name) and p.is_file())


def table(data):
    """A `*.base` as data. One with a comment has none: the comment would be lost, so its lines are merged."""
    text = data.decode("utf-8")
    if re.search(r"(?m)^\s*#", text):
        raise bases.Unsupported("a comment")
    return bases.load(text)


def by_line(mine, base, new):
    """`git merge-file`: the merged bytes in the line ends of `mine`, or None when both changed the same lines."""
    with tempfile.TemporaryDirectory() as folder:
        at = [Path(folder) / name for name in ("yours", "base", "docs")]
        for path, data in zip(at, (mine, base, new)):
            path.write_bytes(data.replace(b"\r\n", b"\n"))
        try:
            done = subprocess.run(["git", "merge-file", "-p", *map(str, at)], capture_output=True, timeout=30,
                                  creationflags=common.FLAGS if common.WIN else 0)
        except (OSError, subprocess.TimeoutExpired):
            return None
    return None if done.returncode else done.stdout.replace(b"\n", b"\r\n") if b"\r\n" in mine else done.stdout


def merged(rel, mine, base, new):
    """(the bytes that hold both, or None; [what both changed]). Properties and tables merge by meaning: Obsidian writes them
    anew in its own order and quotes when one of them is touched."""
    try:
        if rel.endswith(".base"):
            tree, clash = bases.merge3(table(mine), table(base), table(new))
            return (None, clash) if clash else (_ends(bases.dump(tree).encode("utf-8"), mine), [])
        heads = [FRONT.match(x) for x in (mine, base, new)]
        if all(heads) and stable(heads[0][0]) != stable(heads[1][0]):
            m, b, n = (table(h[1] or b"") for h in heads)
            for key in ALWAYS_NEW:
                m[key], b[key] = n.get(key), n.get(key)
            tree, clash = bases.merge3(m, b, n)
            if clash:
                return None, clash
            body = by_line(*(x[h.end():] for x, h in zip((mine, base, new), heads)))
            return body if body is None else _ends(b"---\n" + bases.dump(tree).encode("utf-8") + b"---\n", mine) + body, []
        if all(heads):                       # the properties are as the build left them: only the text is merged
            body = by_line(*(x[h.end():] for x, h in zip((mine, base, new), heads)))
            return body if body is None else _ends(heads[2][0], mine) + body, []
    except (bases.Unsupported, UnicodeDecodeError):
        pass
    return by_line(mine, base, new), []


def _renamed(data, base):
    """A table of the older tool, asking for the properties by the names they have now: else its columns stay empty. Only names that
    the tool itself wrote (`base`): another one is the owner's."""
    for old, new in OLDER:
        data = re.sub(old, lambda m: new if m[0] in base else m[0], data)
    return data


def _ends(data, like):
    return data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n") if b"\r\n" in like else data


class Keep:
    """One build's writes: `put` each note, `sweep` what is gone, then `close`. `before()` runs once, ahead of the first change. `fresh`: another
    tool built this vault, so its tables stay as they are, but for names that changed. `made`: {note: its hash}, more that it made
    and nobody changed (`history.untouched`)."""

    def __init__(self, vault, before=lambda: None, fresh=False, made=()):
        self.vault, self.meta, self.before, self.fresh = vault, vault / ".vaultify", before, fresh
        self.old = self._json("manifest.json") or {p.relative_to(self.meta / "base").as_posix(): "" for p in (self.meta / "base").rglob("*") if p.is_file()}
        self.seen = self._json("seen.json")
        self.new, self.saw, self.conflicts, self.clashes, self.held, self.long = {}, {}, [], {}, [], []
        self.written = self.merged = self.deleted = 0
        self.old.update(made)
        self._left_over()
        for half in (self.meta / "next").rglob("*.tmp"):
            half.unlink()                    # `save` was cut off: what it stood for is not there
        self.cut = {p.relative_to(self.meta / "next").as_posix() for p in (self.meta / "next").rglob("*") if p.is_file()}

    def _json(self, name):
        try:
            got = json.loads((self.meta / name).read_text(encoding="utf-8"))
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}

    def put(self, rel, data):
        """Brings `data` to the note `rel`, in whatever state it is."""
        path, hashed = self.vault / rel, h12(stable(data))
        with contextlib.suppress(OSError):
            stat = path.stat()
            if rel not in self.cut and self.seen.get(rel) == [hashed, stat.st_size, stat.st_mtime_ns] and (
                    self.meta / "base" / rel).is_file():
                self.new[rel], self.saw[rel] = self.old.get(rel, ""), self.seen[rel]
                return
        try:
            for _ in range(TRIES):
                if self._once(rel, path, data):
                    break
            else:
                raise PermissionError("it is being written to all the time")
        except OSError as e:                 # held, no right to write, a path too long: this note only
            self._not_now(rel, e)
            if rel in self.old:
                self.new[rel] = self.old[rel]
            return
        if rel not in self.conflicts:
            stat = path.stat()
            self.saw[rel] = [hashed, stat.st_size, stat.st_mtime_ns]

    def _not_now(self, rel, e):
        """A held file is free one day, so the next build tries again. A path that is too long stays so."""
        long = e.errno == errno.ENAMETOOLONG or common.WIN and (isinstance(e, FileNotFoundError) or e.errno == errno.EINVAL) and (
            len(str(self.meta / "conflicts" / rel)) >= WIN_PATH)
        (self.long if long else self.held).append(rel)

    def _once(self, rel, path, data):
        """One look and one swap. False: the owner saved in between, look again."""
        mine, base = bytes_of(path), bytes_of(self.meta / "base" / rel)
        if rel in self.cut:
            base = self._after_cut(rel, mine, base)
        if mine is None:
            return self._bring(rel, path, None, data, data)
        if base is None and self.old.get(rel) == h12(mine):
            base = mine                      # of a build before there were base copies
        if stable(mine) == stable(data):
            save(self.meta / "base" / rel, data)
            self.new[rel] = h12(mine)
            return True
        if self.fresh and rel.endswith(".base") and base is not None:
            return self._bring(rel, path, mine, _renamed(mine, base), data)
        if base is None:
            return self._conflict(rel, data)  # nobody knows what the owner changed in it
        if stable(base) == stable(data):      # the docs did not change: the owner's note stands
            self.new[rel] = self.old.get(rel, h12(base))
            return True
        if self._same(rel, mine, base):
            return self._bring(rel, path, mine, data, data)
        if (wait := QUIET_S - abs(time.time() - path.stat().st_mtime)) > 0:
            time.sleep(wait)                 # saved a moment ago: is it whole?
            return False
        both, clash = merged(rel, mine, base, data)
        if both is None:
            if clash:
                self.clashes[rel] = clash
            return self._conflict(rel, data)
        return self._bring(rel, path, mine, both, data, merge=True)

    def _same(self, rel, a, b):
        with contextlib.suppress(bases.Unsupported, UnicodeDecodeError):
            return stable(a) == stable(b) or rel.endswith(".base") and table(a) == table(b)
        return False

    def _after_cut(self, rel, mine, base):
        """The last build was killed at this note. Had it been swapped already? Then what it brought is the base."""
        nxt = self.meta / "next" / rel
        brought = bytes_of(nxt)
        there = mine is not None and brought is not None and (
            stable(mine) == stable(brought) or base is not None and merged(rel, mine, base, brought)[0] == mine)
        if there:
            save(self.meta / "base" / rel, brought)
        nxt.unlink(missing_ok=True)
        self.cut.discard(rel)
        return brought if there else base

    def _bring(self, rel, path, mine, text, base, merge=False):
        """Swaps the note and keeps `base` as what the docs said. In this order a kill at any point can be told."""
        self._first()
        nxt = self.meta / "next" / rel
        save(nxt, base)
        try:
            done = text == mine or self._swap(path, mine, text)
        except OSError:
            if bytes_of(path) != text:       # else it was swapped: the next build must know
                nxt.unlink(missing_ok=True)
            raise
        if not done:
            nxt.unlink(missing_ok=True)
            return False
        to = self.meta / "base" / rel
        to.parent.mkdir(parents=True, exist_ok=True)
        os.replace(nxt, to)
        self.new[rel] = h12(text)
        self.merged, self.written = self.merged + merge, self.written + (not merge)
        return True

    def _first(self):
        if self.before:
            self.before, act = None, self.before
            act()
            save(self.meta / BUILDING, b"")

    def _swap(self, path, mine, text):
        """The new note in place of `mine`, whole. A second name for the old file shows what stood there at the very moment:
        a program that saved in between wrote into it. Then it goes back, and the answer is False."""
        temp, was = self.meta / "tmp" / "new", self._was(path, mine)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp.unlink(missing_ok=True)         # a build killed in `_new` leaves it as a second name of a note: never write into that
        temp.write_bytes(text)
        if mine is None:
            return not path.exists() and _patient(lambda: _new(temp, path))
        try:
            os.link(path, was)
            here = path.samefile(was)        # not: a program that saves by a swap of its own did so just now
        except OSError:                      # a disk without second names: a last look has to do
            here = bytes_of(path) == mine
        if not here or not _patient(lambda: (was.exists() or bytes_of(path) == mine) and os.replace(temp, path) is None):
            return False
        if was.exists():
            if was.read_bytes() != mine:
                self._back(was, path, text)
                return False
        return True

    def _was(self, path, mine):
        """A second name for a note, that says what this build saw in it. The last one is looked at once more now: a program that
        had the old file open may have written since."""
        (self.meta / "tmp").mkdir(parents=True, exist_ok=True)
        self._left_over()
        return self._second(path, mine)

    def _second(self, path, seen):
        return self.meta / "tmp" / f"was-{h12(seen or b'')}-{uuid.uuid4().hex[:6]} {path.stem[:80]}{path.suffix}"

    def _back(self, was, path, text):
        """Puts the owner's save back in place of `text`, the build's (None: of nothing). Saved once more since: then both stay."""
        last = self._second(path, text)      # what is saved right before this swap has a second name as well

        def act():
            if text is None:
                return _new(was, path) or self._aside(was)
            if bytes_of(path) != text:
                return self._aside(was)
            with contextlib.suppress(OSError):
                os.link(path, last)
            os.replace(was, path)
        _patient(act)

    def _aside(self, was):
        """A second name that a killed build left, or one that could not be put back. Holds it what no note holds, it becomes one."""
        data = was.read_bytes()
        if was.stat().st_nlink > 1 or h12(data) == was.name[4:16]:
            return was.unlink()
        name = Path(was.name[24:])
        to = self.vault / "saved" / f"{name.stem} {was.name[17:23]}{name.suffix}"
        to.parent.mkdir(exist_ok=True)
        _new(was, to)                        # never over a note that is there: then it waits in `tmp/`

    def _left_over(self):
        for was in list((self.meta / "tmp").glob("was-*")):
            with contextlib.suppress(OSError):
                self._aside(was)

    def _conflict(self, rel, data=None):
        if data is not None:
            save(self.meta / "conflicts" / rel, data)
        self.conflicts.append(rel)
        if rel in self.old:
            self.new[rel] = self.old[rel]
        return True

    def sweep(self, made, leave=()):
        """What the docs no longer have goes, unless the owner wrote in it. `leave`: folders this build knows nothing of."""
        low = {rel.lower(): rel for rel in made}
        for rel in [r for r in self.old if r not in made]:
            path = self.vault / rel
            if rel.startswith(tuple(leave)):
                self.new[rel] = self.old[rel]
                continue
            try:
                self._gone(rel, path, low.get(rel.lower()))
            except OSError as e:
                self._not_now(rel, e)
                self.new[rel] = self.old[rel]

    def close(self):
        """Keeps the lists for the next build, and drops what waited for a conflict that is over."""
        self._left_over()
        for path in [p for p in (self.meta / "conflicts").rglob("*") if p.is_file()]:
            if path.relative_to(self.meta / "conflicts").as_posix() not in self.conflicts:
                path.unlink()
                prune(path, self.meta / "conflicts")
        for name, what in (("manifest.json", self.new), ("seen.json", self.saw)):
            save(self.meta / name, (json.dumps(what, ensure_ascii=False, sort_keys=True, indent=0) + "\n").encode("utf-8"))
        (self.meta / BUILDING).unlink(missing_ok=True)

    def _gone(self, rel, path, other):
        base = self.meta / "base" / rel
        if other and path.exists() and path.samefile(self.vault / other):
            return                           # only its capitals changed, and this disk knows no difference
        mine, brought = bytes_of(path), bytes_of(base)
        if rel in self.cut:
            brought = self._after_cut(rel, mine, brought)
        if mine is not None:
            if not (self._same(rel, mine, brought) if brought is not None else self.old[rel] == h12(mine)):
                self._conflict(rel)
                return
            self._first()
            was = self._was(path, mine)
            _patient(lambda: os.replace(path, was))
            if was.read_bytes() != mine:     # saved this very moment
                self._back(was, path, None)
                self._conflict(rel)
                return
            prune(path, self.vault)
            self.deleted += 1
        base.unlink(missing_ok=True)
        prune(base, self.meta / "base")


def _patient(act):
    end = time.monotonic() + HELD_S
    while True:
        try:
            return act()
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.05)


def _new(temp, path):
    """The first of its name. False: a program put a file there this very moment, and that is the owner's."""
    try:
        if common.WIN:
            os.rename(temp, path)            # refuses a name that is taken; elsewhere it writes over it
        else:
            os.link(temp, path), temp.unlink()
    except FileExistsError:
        return False
    except PermissionError:
        raise
    except OSError:                          # a disk without second names
        if path.exists():
            return False
        os.replace(temp, path)
    return True


def prune(path, top):
    """Removes the empty folders above `path`, up to `top`."""
    for folder in path.parents:
        if folder == top or not folder.is_dir() or any(folder.iterdir()):
            break
        folder.rmdir()


def resolve(vault, rel):
    """The owner merged a conflict by hand: the waiting version counts as brought, the note as it is as theirs. One whose
    source is gone is from now on nobody's but the owner's. False: `rel` is no conflict."""
    meta, note = vault / ".vaultify", bytes_of(vault / rel)
    ours = Keep(vault).old
    if (waits := bytes_of(meta / "conflicts" / rel)) is not None:
        save(meta / "base" / rel, waits)
        (meta / "conflicts" / rel).unlink()
        prune(meta / "conflicts" / rel, meta / "conflicts")
        ours[rel] = h12(note or b"")
    elif rel in ours:
        del ours[rel]
        (meta / "base" / rel).unlink(missing_ok=True)
        prune(meta / "base" / rel, meta / "base")
    else:
        return False
    save(meta / "manifest.json", (json.dumps(ours, ensure_ascii=False, sort_keys=True, indent=0) + "\n").encode("utf-8"))
    return True
