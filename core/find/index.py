"""The index: one SQLite file with full-text search. It may be deleted at any time; the sources are only read."""
import concurrent.futures
import contextlib
import hashlib
import sqlite3
import time
from datetime import datetime
from pathlib import Path

import common
from find import chats, files

# kind: (what there is, one of it, a step before the changed ones are read)
SOURCES = {"chats": (chats.listing, chats.read, None), "docs": (files.docs, files.read, files.date),
           "reports": (files.reports, files.read, None)}
HERE = Path(__file__).resolve().parent
BUILD_S = 90  # so long a call waits while another one builds the first index
TABLES = (
    "create table meta (k text primary key, v text)",
    "create table source (id integer primary key, kind text, key text, mark text, name text, role text, last text, "
    "newest int, unique (kind, key))",
    "create table piece (id integer primary key, source int, ref text, n int, who text, at text, beside text)",
    "create index piece_source on piece (source, at)",
    "create index piece_ref on piece (ref)",
    "create virtual table words using fts5 (head, body, columnsize = 0, tokenize = 'porter unicode61')")


def place():
    return common.work() / "kit" / "find.sqlite"


def _code():
    """An index made by other code is built again; `rank.py` and `cli.py` may change without that."""
    return hashlib.sha256(b"".join((HERE / name).read_bytes() for name in (
        "chats.py", "files.py", "index.py", "mask.py", "../engine/said.py"))).hexdigest()[:12]


def _open():
    db = sqlite3.connect(place(), timeout=30, isolation_level=None)
    try:
        db.execute("pragma journal_mode = wal")  # a search goes on while another call writes
        db.execute("pragma synchronous = normal")
        db.execute("pragma cache_size = -32000")
        return db
    except BaseException:
        db.close()
        raise


def meta(db, key):
    row = db.execute("select v from meta where k = ?", (key,)).fetchone()
    return row and row[0]


def _set(db, key, value):
    db.execute("insert or replace into meta values (?, ?)", (key, value))


def _wipe():
    end = time.monotonic() + common.RETRY_S
    for tail in ("", "-wal", "-shm"):
        path = Path(f"{place()}{tail}")
        while path.exists():
            try:
                path.unlink(missing_ok=True)
            except PermissionError:  # Windows: another search still has it open
                if time.monotonic() > end:
                    common.refuse(f"{path} is broken and another process holds it", "try again in a moment", 3)
                time.sleep(0.05)


def _ready(db):
    """Makes the tables, or empties an index that other code made."""
    there = {name for name, in db.execute("select name from sqlite_master")}
    if "meta" in there and meta(db, "code") == _code():
        return True
    if there:
        return False
    with _write(db):
        for table in TABLES:
            db.execute(table)
        _set(db, "code", _code())
    return True


@contextlib.contextmanager
def _write(db):
    db.execute("begin immediate")
    try:
        yield
    except BaseException:
        with contextlib.suppress(sqlite3.Error):
            db.execute("rollback")
        raise
    db.execute("commit")


def _drop(db, source, since=None):
    ids = [(i,) for i, in db.execute("select id from piece where source = ? and at >= ?", (source, since or ""))]
    db.executemany("delete from words where rowid = ?", ids)
    db.executemany("delete from piece where id = ?", ids)


def _put(db, kind, key, item, since, pieces, last):
    db.execute("insert into source (kind, key) values (?, ?) on conflict do nothing", (kind, key))
    source = db.execute("select id from source where kind = ? and key = ?", (kind, key)).fetchone()[0]
    _drop(db, source, since)
    for ref, n, who, at, head, body, beside in pieces:
        row = db.execute("insert into piece (source, ref, n, who, at, beside) values (?, ?, ?, ?, ?, ?)",
                         (source, ref, n, who, at, beside)).lastrowid
        db.execute("insert into words (rowid, head, body) values (?, ?, ?)", (row, head, body))
    db.execute("update source set mark = ?, name = ?, role = ?, last = ?, newest = ? where id = ?",
               (item["mark"], item["name"], item["role"], last, item.get("newest", 0), source))


def _update(db, kind, listed):
    """Takes in what is new of one source; its notes. What cannot be read keeps its old mark, so the next call tries."""
    _, read, prepare = SOURCES[kind]
    now = datetime.now().isoformat(timespec="seconds")
    try:
        items, notes = listed.result()
        old = {key: (row, mark, last, name, newest) for row, key, mark, last, name, newest in db.execute(
            "select id, key, mark, last, name, newest from source where kind = ?", (kind,))}
        new = {key: item for key, item in items.items()
               if key not in old or old[key][1] != item["mark"] or item.get("newest", 0) > old[key][4]}
        if prepare and new:
            prepare(new)
    except (chats.Unread, common.Refused) as e:
        return [f"NOT READ {kind}: {e}"], False
    failed = []
    todo = list(new)
    for at in range(0, len(todo), 50):  # a build cut off goes on from here
        with _write(db):
            for key in todo[at:at + 50]:
                try:
                    _put(db, kind, key, new[key], *read(key, new[key], old[key][2] if key in old else None))
                except chats.Unread as e:
                    failed.append(f"{key} ({e})")
    gone = [old[key][0] for key in old.keys() - items.keys()]
    named = [(item["name"], item["role"], old[key][0]) for key, item in items.items()
             if key in old and key not in new and item["name"] != old[key][3]]
    with _write(db):
        for source in gone:
            _drop(db, source)
            db.execute("delete from source where id = ?", (source,))
        db.executemany("update source set name = ?, role = ? where id = ?", named)
        _set(db, f"read {kind}", now)
    if failed:
        notes.append(f"NOT READ {len(failed)} of the {kind}: {'; '.join(failed[:2])[:300]}")
    return notes, True


def _refresh(db, kinds):
    notes, blind = [], []
    with concurrent.futures.ThreadPoolExecutor() as pool:  # they wait for the disk and for git: side by side
        listed = {kind: pool.submit(SOURCES[kind][0]) for kind in kinds}
    for kind in kinds:
        more, ok = _update(db, kind, listed[kind])
        notes += more
        if not ok:
            at = meta(db, f"read {kind}")
            notes[-1] += f"; what stands here is of {at}" if at else ""
            blind += [] if at else [kind]
    return notes, blind


def _look(kinds, ask, held):
    if held and not place().is_file():
        common.refuse("another call builds the index right now", "try again in a minute", 3)
    with contextlib.closing(_open()) as db:
        if held:
            if not _ready(db) or not all(meta(db, f"read {kind}") for kind in kinds):
                common.refuse("another call builds the index right now", "try again in a minute", 3)
            return ask(db), ["NOT UP TO DATE: another call takes in the newest right now"], []
        if not _ready(db):
            raise sqlite3.DatabaseError("made by other code")
        notes, blind = _refresh(db, kinds)
        return ask(db), notes, blind


def search(kinds, ask):
    """Brings the index up to date and gives (`ask(db)`, notes, the kinds that were never read)."""
    place().parent.mkdir(parents=True, exist_ok=True)
    whole = place().is_file() and place().stat().st_size
    for again in (False, True):
        try:
            try:
                with common.lock("find", wait=common.RETRY_S if whole else BUILD_S):
                    try:
                        return _look(kinds, ask, False)
                    except sqlite3.DatabaseError:
                        if again:
                            raise
                        _wipe()
            except common.Held:
                return _look(kinds, ask, True)
        except sqlite3.Error as e:
            if again:
                common.refuse(f"the index {place()} cannot be used: {e}", "see the free space of the disk", 2)
