"""Builds the graph of a checkout or of an old commit, and keeps in one file what need not be read twice:
`.work/kit/relate.sqlite`. Delete it at any time. Every worktree shares it: what it holds is named by content, not by place."""
import contextlib
import functools
import hashlib
import io
import json
import sqlite3
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import common
from relate import learn, lines, past, sources
from relate.graph import Graph

HERE = Path(__file__).resolve().parent
MAPS = 8  # graphs kept
STATUS = ("--no-optional-locks", "status", "--porcelain=v2", "--branch", "-uall", "--no-renames", "-z")
BIG = 1_000_000  # bytes: a bigger file of code is a node, its text is not read; a doc is read at any size


def git_at(root):
    """git in one checkout, as text. It fails: a refusal, else a map with holes would be kept as the right one."""
    def git(*args, stdin=None, raw=False):
        done = subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=off", *args], capture_output=True, timeout=120,
                              input=stdin.encode() if stdin is not None else None, creationflags=common.FLAGS if common.WIN else 0)
        if done.returncode and args[0] != "rev-parse":  # that one asks whether there is such a commit
            common.refuse(f"git {args[0]} failed: {done.stderr.decode('utf-8', 'replace').strip()[:200] or done.returncode}", "ask again; if it stays, see git's message")
        return done.stdout if raw else done.stdout.decode("utf-8", "replace")
    return git


class Kept:
    """What was read once, by kind and hash, in one file for all worktrees."""

    def __init__(self, path):
        self.path, self.db = path, None
        path.parent.mkdir(parents=True, exist_ok=True)
        self._do(lambda: None)

    def _do(self, act):
        """`act` on the open store; a damaged one is deleted and begun anew, as all in it can be read again."""
        for last in (False, True):
            try:
                if not self.db:
                    self.db = sqlite3.connect(self.path, timeout=30)
                    self.db.execute("create table if not exists kept(kind text, key text, at real, value text, primary key(kind, key)) without rowid")
                return act()
            except sqlite3.DatabaseError as e:
                if self.db:  # None: it could not even be opened
                    self.db.close()
                self.db = None
                if not last and not isinstance(e, sqlite3.OperationalError):
                    with contextlib.suppress(OSError):  # Windows: another process has it open
                        self.path.unlink(missing_ok=True)
                        continue
                common.refuse(f"{self.path}: {e}", f"ask again in a moment; if it stays, tell the owner: {self.path} is only a cache, and once they delete it, it is made anew", 3)

    def many(self, kind, keys):
        keys = list(keys)
        return self._do(lambda: self._many(kind, keys))

    def _many(self, kind, keys):
        out = {}
        for i in range(0, len(keys), 500):
            some = keys[i:i + 500]
            out.update(self.db.execute(f"select key, value from kept where kind = ? and key in ({','.join('?' * len(some))})", (kind, *some)))
        return {k: json.loads(v) for k, v in out.items()}

    def keep(self, kind, what):
        self._do(lambda: self._keep(kind, what))

    def _keep(self, kind, what):
        with self.db:
            self.db.executemany("insert or replace into kept values (?, ?, ?, ?)",
                                [(kind, k, time.time(), json.dumps(v, ensure_ascii=False)) for k, v in what.items()])
            if kind in ("map", "list"):
                self.db.execute("delete from kept where kind = ? and key not in (select key from kept where kind = ? "
                                "order by at desc limit ?)", (kind, kind, MAPS))


class Tree:
    """The files of a checkout as it stands, or of a commit (`rev`), without checking it out. One call of git tells what changed
    since the head; the list of all files is read only when the graph has to be built."""

    def __init__(self, root, git, rev=None, more=(), said=""):
        self.root, self.git, self.held, self.own, self.kept = root, git, {}, {}, None
        said = f"# branch.oid {rev}" if rev else said or git(*STATUS)
        rows = said.split("\0")
        self.head = next((r[13:] for r in rows if r.startswith("# branch.oid ") and "(" not in r), "")
        parts = {"1": 8, "u": 10, "?": 1}  # words before the path
        for path in {*(r.split(" ", parts[r[0]])[-1] for r in rows if r[:1] in parts), *more}:
            at = lines.at(root, path)
            self.own[path] = f"{at.stat().st_size} {at.stat().st_mtime_ns}" if at.is_file() else ""  # "": it is gone

    @functools.cached_property
    def blobs(self):
        held = self.kept.many("list", [self.head]) if self.kept else {}
        said = held.get(self.head) or (self.git("ls-tree", "-r", "-z", self.head) if self.head else "")
        if self.kept and self.head and not held:
            self.kept.keep("list", {self.head: said})
        rows = (row.split("\t", 1) for row in said.split("\0") if row)
        return {path: about.split()[2] for about, path in rows if about.startswith("100") and path not in self.own}

    @functools.cached_property
    def paths(self):
        return sorted({*self.blobs, *(p for p, how in self.own.items() if how)})

    def key(self, more=""):
        h = hashlib.sha1(json.dumps([self.head, more, sorted(self.own.items())]).encode())
        for f in sorted(HERE.glob("*.py")):
            h.update(f.read_bytes().replace(b"\r\n", b"\n"))
        return h.hexdigest()

    def fetch(self, paths):
        """Many files with one call of git: opening each took 3 ms under a virus scanner."""
        want = [p for p in paths if p in self.blobs and p not in self.held]
        data = io.BytesIO(self.git("cat-file", "--batch", stdin="".join(self.blobs[p] + "\n" for p in want), raw=True) if want else b"")
        for p in want:
            about = data.readline().split()
            if len(about) != 3:  # "<hash> missing": git ends with 0 all the same
                common.refuse(f"git has no text of {p} ({self.blobs[p][:8]})", "git fsck; a clone without all files needs its server")
            self.held[p] = clean(p, data.read(int(about[2])))
            data.read(1)

    def text(self, path):
        if path in self.own and path not in self.held:
            self.held[path] = clean(path, lines.at(self.root, path).read_bytes()) if self.own[path] else ""
        elif path in self.blobs:
            self.fetch([path])
        return self.held.get(path, "")


def clean(path, data):
    return "" if past.is_code(path) and len(data) > BIG else data.decode("utf-8-sig", "replace").replace("\r\n", "\n")


def build(tree, kept, docs="docs/", found=()):
    """The graph of a tree. `found`: what `kit relate miss` was told, as `learn.read` gives it."""
    g = Graph()
    code = [p for p in tree.paths if past.is_code(p) and not p.startswith(docs)]
    for p in code:
        g.node(f"file:{p}", "test" if past.is_test(p) else "file", path=p)
        g.add_file(p)
    tree.fetch([p for p in tree.paths if p.startswith(docs) and p.endswith(".md")])
    texts = sources.Docs(g, tree.paths, tree.text, docs)
    texts.read()
    name = {p: hashlib.sha1(tree.text(p).encode()).hexdigest() if p in tree.own else tree.blobs[p] for p in code}
    asks = [p for p in code if p.endswith((*past.SCRIPT, ".py"))]
    known = kept.many("asks", {name[p] for p in asks})
    new = [p for p in asks if name[p] not in known]
    tree.fetch(new)
    fresh = {name[p]: past.imports(p, tree.text(p)) for p in new}
    kept.keep("asks", {k: v for k, v in fresh.items() if v is not None})  # a newer Python may read the others
    said = {p: fresh[name[p]] if name[p] in fresh else known[name[p]] for p in asks}
    past.link_code(g, {p: said[p] or [] for p in asks})
    history = past.commits(tree.git, tree.head, kept) if tree.head else []
    often = past.link_past(g, history, texts.merged, docs + "specs/done/")
    texts.finish()
    g.about = {"head": tree.head, "past": len(history), "docs": docs, "unread": [p for p in asks if said[p] is None]}
    learn.link(g, history, often, learn.reviewed(tree.text(docs + learn.REVIEWED)), found)
    return g


def place():
    return common.work() / "kit" / "relate.sqlite"


def docs_folder(root):
    """(`docs/`, its files when the git of `root` does not see them: under `.work/`, or in the hidden folder beside the project's code)"""
    at, own = common.docs(top=root), common.desk(root) == root
    under = at.is_relative_to(common.work())
    top = common.home() if under else root if own else common.place()
    return at.relative_to(top).as_posix() + "/", [] if own and not under else [p.relative_to(top).as_posix() for p in at.rglob("*.md")]


def graph_at(root, rev, kept):
    """The graph of an old commit, not kept. Docs that the git of `root` does not see are those of today: `cli.TODAY` says so."""
    docs, hidden = docs_folder(root)
    return build(Tree(root, git_at(root), rev, hidden), kept, docs)


def graph(root, force=False):
    """The graph of the checkout `root` as it stands now."""
    git, t0 = git_at(root), time.time()
    with ThreadPoolExecutor(1) as pool:  # two calls of git at once: they are nearly all the time of a repeated answer
        said = pool.submit(git, *STATUS)
        docs, hidden = docs_folder(root)
        tree = Tree(root, git, more=hidden, said=said.result())
    kept, found = Kept(place()), learn.read(learn.place())
    key = tree.key(docs + json.dumps(found))
    if not force and (held := kept.many("map", [key])):
        return Graph(*held[key])
    tree.kept = kept
    g = build(tree, kept, docs, found)
    g.about["seconds"] = round(time.time() - t0, 1)
    kept.keep("map", {key: json.loads(g.dump())})
    return g
