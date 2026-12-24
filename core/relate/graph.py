"""The graph of what belongs to what: its nodes and links, and how much each kind of link says."""
import collections
import json
import re

# How much a link says. Written by hand (depends-on, part-of ...), read from the text or the code, or counted (co-changes).
EDGE = {"depends-on": 1.0, "applied-by": 0.9, "applies": 0.9, "supersedes": 1.0, "conflicts": 0.8, "shares-ui": 0.5,
        "part-of": 1.0, "same-files-as": 0.6, "specified-in": 1.0, "implemented-in": 0.9, "touches-file": 0.8,
        "binds": 0.8, "cites": 0.7, "amends": 1.0, "maps": 0.6, "imports": 0.7, "tested-by": 0.7, "mentions": 0.4,
        "in-feature": 0.6, "asks-about": 0.4, "co-changes": 0.5, "learned": 0.5, "accepted": 0.8}
REVERSE = {"depends-on": "needed-by", "applied-by": "applies", "applies": "applied-by", "supersedes": "superseded-by",
           "part-of": "has", "specified-in": "specifies", "implemented-in": "implements", "touches-file": "touched-by",
           "binds": "bound-by", "cites": "cited-by", "amends": "amended-by", "maps": "mapped-in",
           "imports": "imported-by", "tested-by": "tests", "mentions": "mentioned-by", "in-feature": "has-batch",
           "asks-about": "asked-in"}
BACK = {"implemented-in": 0.6, "touches-file": 0.6, "mentions": 0.6, "imports": 0.8, "asks-about": 0.5}  # read backwards
BY_HAND = {"depends-on", "applied-by", "applies", "shares-ui", "supersedes", "conflicts", "part-of", "not"}  # in `Links:`
KINDS = ("mod", "spec", "job", "dec", "area", "feat", "q", "file")
TICK = re.compile(r"`([^`\n]{1,160})`")


class Graph:
    """`nodes`: id -> {kind, l0 (its one line), path, status, line, ...}; `edges`: (from, type, to) -> [weight, how, where]."""

    def __init__(self, nodes=None, edges=(), alias=None, issues=(), about=None):
        self.nodes, self.alias, self.issues, self.about = nodes or {}, alias or {}, [tuple(i) for i in issues], about or {}
        self.edges = {(s, t, d): how for s, t, d, how in edges}
        self.files, self.by_name, self._near = set(), collections.defaultdict(list), None
        for node in self.nodes.values():
            if node["kind"] in ("file", "test"):
                self.add_file(node["path"])

    def dump(self):
        return json.dumps([self.nodes, [[*key, how] for key, how in self.edges.items()], self.alias, self.issues, self.about],
                          ensure_ascii=False, separators=(",", ":"))

    def add_file(self, path):
        self.files.add(path)
        self.by_name[path.rsplit("/", 1)[-1]].append(path)

    def node(self, nid, kind, l0="", path=None, status="", **more):
        n = self.nodes.setdefault(nid, {"kind": kind, "l0": "", "path": None, "status": ""})
        n["l0"], n["path"], n["status"] = n["l0"] or l0[:160], n["path"] or path, (status or n["status"])[:60]
        n.update(more)
        return n

    def edge(self, src, kind, dst, where="", how="", weight=None):
        """`how`: "!" written by hand, "*" counted, "~" learned, "" read."""
        if src == dst or src not in self.nodes or dst not in self.nodes:
            return
        weight, old = EDGE[kind] if weight is None else weight, self.edges.get((src, kind, dst))
        if not old or old[0] < weight or how == "!" != old[1]:
            self.edges[src, kind, dst], self._near = [round(weight, 4), how, where], None

    @property
    def near(self):
        """id -> [(other, type, how it reads from here, weight, how)]"""
        if self._near is None:
            self._near = collections.defaultdict(list)
            for (s, t, d), (weight, how, _) in self.edges.items():
                self._near[s].append((d, t, t, weight, how))
                self._near[d].append((s, t, REVERSE.get(t, t), weight * BACK.get(t, 1.0), how))
        return self._near

    def linked(self, nid, reads):
        return sorted({o for o, _, r, *_ in self.near.get(nid, ()) if r == reads})

    def file_of(self, token, bases=()):
        """The code file a token in backticks names: its path, `<base><token>`, or an end that only one file has."""
        t = token.strip().split()[0].split(":")[0].replace("\\", "/").removeprefix("./") if token.strip() else ""
        tries = [b + t for b in bases] + [t]
        if hit := next((c for c in tries if c in self.files), None):
            return hit
        if "." not in t.rsplit("/", 1)[-1]:
            return None
        for c in tries:
            hits = [h for h in self.by_name.get(c.rsplit("/", 1)[-1], ()) if "/" not in c or h.endswith("/" + c)]
            if len(hits) == 1:
                return hits[0]
        return None

    def ref(self, token):
        """`mod:x`, `spec:x`, `dec:3`, a bare id of a module, spec or job, or a path -> the id of its node, or None."""
        t = token.strip().replace("\\", "/")
        kind, _, key = t.partition(":")
        if kind in KINDS and key and kind != "file":
            return t if t in self.nodes else self.alias.get(t)
        t = key if kind == "file" and key else t
        for c in (f"spec:{t}", f"mod:{t}", f"job:{t}"):
            if c in self.nodes:
                return c
        f = self.file_of(t)
        return f"file:{f}" if f else self.alias.get(f"spec:{t}") or self.alias.get(f"file:{t}")
