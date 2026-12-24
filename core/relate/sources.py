"""What the project's docs say belongs together: specs, backlog, decisions, questions, roadmap, merges, the code map, the
modules of `kmap/modules.md`, and the jobs in `.work/<id>/`."""
import fnmatch
import re

from relate.graph import BY_HAND, TICK

TITLE = re.compile(r"^#\s+(.+?)\s*$")
HEAD = re.compile(r"^(Status|Depends on|Same files as|Fit|Tech|Links):\s*(.*?)\s*$")
TITLE_IDS = re.compile(r"\s*\((?:`[^`]+`[,;\s]*(?:and\s+)?)+\)\s*$")  # a spec's title ends (`a`, `b`)
ID = re.compile(r"(?:(?:spec|mod|dec|area|feat|job):)?[a-z0-9][a-z0-9-]*")
CITE = re.compile(r"\b(?:decisions?|DECISIONS)\s+#?(\d+(?:\s*(?:,|and|or|&|to)\s*#?\d+)*)|\bD(\d{3})\b", re.I)
AMENDS = re.compile(r"\b(?:amends|replaces|supersedes)\s+(?:decision\s+)?#?(\d+)", re.I)
GONE = re.compile(r"^\s*(?:\*\*)?\s*→\s*(\d+)")  # a decision's row that starts `→ 12` is replaced by 12
ENTRY = re.compile(r"^### (\d{4}-\d\d-\d\d) \S+ · ([\w-]+) · (\w{7,40})$", re.M)  # of MERGES.md
PROSE = re.compile(r"[a-z]+|[0-9a-f]{7,40}")  # in free text a lone word or a sha that names nothing is no link
WHERE = ("path", "file", "where", "folder", "file or folder", "script", "files")  # a column of the code map
UNDER = 300  # files of a folder that one row of the code map names


def ids(text):
    return [t for t in TICK.findall(text) if ID.fullmatch(t)]


def cited(line):
    """The decisions a line names: "decision 12", "decisions 3, 4 and 7", "365 to 372", "D382"."""
    for m in CITE.finditer(line):
        if m[2]:
            yield str(int(m[2]))
            continue
        for a, b in re.findall(r"(\d+)(?:\s*to\s*#?(\d+))?", m[1]):
            yield from map(str, range(int(a), int(b) + 1)) if b and 0 < int(b) - int(a) <= 20 else filter(None, (a, b))


def tables(text):
    """(line number, header cells in small letters, cells) of each row."""
    header = None
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip().startswith("|"):
            header = None
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if header is None:
            header = [c.lower() for c in cells]
        elif not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            yield number, header, cells


def links(value):
    """`Links:` of a spec, `<type> `id` (why)` items split by ` · ` or `;` -> ([(type, id)], [what is no link])."""
    good, bad = [], []
    for part in filter(None, map(str.strip, re.split(r"\s+·\s+|\s*;\s*", value))):
        m, named = re.match(r"([a-z][a-z-]*)\s+`", part), TICK.findall(part)
        if part.lower().rstrip(".") in ("none", "-", "nothing"):
            continue
        if m and m[1] in BY_HAND and named:
            good += [(m[1], i) for i in named]
        else:
            bad.append(part)
    return good, bad


class Docs:
    """Reads the docs into a graph. `text(path)` gives a file's text, "" for none; `docs` is their folder, as `docs/`."""

    def __init__(self, graph, paths, text, docs="docs/"):
        self.g, self.paths, self.text, self.d = graph, paths, text, docs
        self.by_hand, self.later, self.titles, self.merged = [], [], {}, {}

    def read(self):
        """All but what waits for git (`finish`): a renamed file is known by its old name only then."""
        spec = re.compile(re.escape(self.d) + r"specs/(done/)?([\w-]+)\.md")
        self.specs = {m[2]: (p, bool(m[1])) for p in self.paths if (m := spec.fullmatch(p)) and not m[2].startswith(("_", "README"))}
        for sid, (path, done) in self.specs.items():
            self.g.node(f"spec:{sid}", "spec", path=path, status="done" if done else "")
        self.modules, self.orders = [], [[], []]
        for number, _, cells in tables(self.text(self.d + "kmap/modules.md")):
            if name := TICK.findall(cells[0]):
                mid, seeds = "mod:" + name[0].removeprefix("mod:"), TICK.findall(cells[2]) if len(cells) > 2 else []
                self.g.node(mid, "mod", cells[1] if len(cells) > 1 else "", self.d + "kmap/modules.md", line=number, seeds=seeds)
                self.modules.append((mid, seeds, f"{self.d}kmap/modules.md:{number}"))
        self.backlog()
        for day, name, sha in ENTRY.findall(self.text(self.d + "MERGES.md")):
            self.g.node(f"spec:{name}", "spec", status="" if self.g.nodes.get(f"spec:{name}", {}).get("status") else f"merged {day}")
            self.orders[1].append(name)
            self.merged.setdefault(sha[:7], []).append(f"spec:{name}")
        self.decisions()
        self.roadmap()
        self.code_map()
        for sid, (path, done) in self.specs.items():
            self.spec(f"spec:{sid}", path, done)
        for name, holders in sorted(self.titles.items()):  # the row of a built spec is gone: its id names the spec
            if len(holders) == 1:
                self.g.alias[name] = holders[0]
            else:
                self.g.issues.append(("warn", f"`{name[5:]}` is in the title of two built specs: {', '.join(holders)}"))
        self.questions()

    def backlog(self):
        for number, header, cells in tables(self.text(self.d + "BACKLOG.md")):
            row = dict(zip(header, cells))
            named = TICK.findall(row.get("batch", ""))
            if not named or "status" not in row:
                continue
            sid, where = f"spec:{named[0]}", f"{self.d}BACKLOG.md:{number}"
            self.orders[0].append(named[0])
            self.g.node(sid, "spec", re.sub(r"^\s*`[^`]+`\s*", "", row["batch"]).replace("`", "").strip() or row.get("what", ""),
                        status=row["status"], row=number)
            for name, kind in (("waits for", "depends-on"), ("waits on", "depends-on"), ("same files as", "same-files-as")):
                self.by_hand += [(sid, kind, t, where, False) for t in ids(row.get(name, ""))]
            self.later += [(sid, "specified-in", f"spec:{t.rsplit('/', 1)[-1][:-3]}", where)
                           for t in TICK.findall(row.get("spec", "")) if t.endswith(".md")]

    def decisions(self):
        self.binds, path = [], self.d + "DECISIONS.md"
        for number, _, cells in tables(self.text(path)):
            if len(cells) < 2 or not cells[0].isdigit():
                continue
            did, where = f"dec:{cells[0]}", f"{path}:{number}"
            self.g.node(did, "dec", re.split(r"(?<=[.!?])\s", re.sub(r"[*`]", "", cells[1]), maxsplit=1)[0], path, line=number)
            self.binds.append((did, TICK.findall(cells[-1]) if len(cells) > 2 else [], where))
            self.later += [(did, "amends", f"dec:{n}", where) for n in AMENDS.findall(" ".join(cells[1:]))]
            if m := GONE.match(cells[1]):
                self.later.append((f"dec:{m[1]}", "supersedes", did, where))

    def roadmap(self):
        """The table `| # | Feature | Batches | Left |`; `a` to `b` is all that stand between them in the backlog or the merges."""
        for number, header, cells in tables(self.text(self.d + "ROADMAP.md")):
            row = dict(zip(header, cells))
            if not cells[0].isdigit() or not {"feature", "batches"} <= set(header):
                continue
            self.g.node(f"feat:{cells[0]}", "feat", row["feature"], self.d + "ROADMAP.md", f"{row.get('left', '?')} left", line=number)
            named, _, without = row.get("batches", "").partition("but ")
            got = set(ids(named))
            for a, b in re.findall(r"`([\w-]+)` to `([\w-]+)`", named):
                order = next((o for o in self.orders if a in o and b in o), [])
                at = sorted((order.index(a), order.index(b))) if order else (0, -1)
                got |= set(order[at[0]:at[1] + 1])
            self.later += [(f"spec:{b}", "in-feature", f"feat:{cells[0]}", "") for b in sorted(got - set(ids(without)))]

    def code_map(self):
        """The tables of ARCHITECTURE.md and `architecture/*.md`: an area and the files it maps."""
        folder = self.d + "architecture/"
        for doc in [self.d + "ARCHITECTURE.md"] + sorted(p for p in self.paths if p.startswith(folder) and p.endswith(".md")):
            text, own = self.text(doc), doc[len(folder):-3] if doc.startswith(folder) else None
            title, bases, at = next(iter(TITLE.findall(text.split("\n", 1)[0])), own or ""), [], {}
            top = [t for t in TICK.findall(title) if t.endswith("/")]
            for number, line in enumerate(text.splitlines(), 1):  # a heading's folder: what bare names below it are under
                bases = [t for t in TICK.findall(line) if t.endswith("/")] + top if line.startswith("##") else bases or top
                at[number] = bases
            for number, header, cells in tables(text):
                self.area(doc, own, title, number, header, cells, at[number])

    def area(self, doc, own, title, number, header, cells, bases):
        col = next((i for i, h in enumerate(header) if h in WHERE), 0)
        job = cells[0] if "need" in header else next(filter(None, cells[col + 1:]), "")
        for tok in TICK.findall(cells[col]) if col < len(cells) else ():
            tok = (tok.split() or [""])[0].rstrip("/")
            if not tok:
                continue
            file, under = self.g.file_of(tok, bases), []
            if not file:
                tok = next((c for c in [b + tok for b in bases] + [tok] if any(f.startswith(c + "/") for f in self.g.files)), tok)
                under = sorted(f for f in self.g.files if f.startswith(tok + "/"))
            elif own or "need" in header:  # the other tables of ARCHITECTURE.md say where, not what a file is
                self.g.node(f"file:{file}", "file", job)
            aid = f"area:{own}" if own else f"area:{tok}" if under else None
            if aid and (file or under):
                self.g.node(aid, "area", title if own else cells[0] if col else job, doc, line=number)
                for f in [file] if file else under[:UNDER]:
                    self.g.edge(aid, "maps", f"file:{f}", f"{doc}:{number}", weight=None if file else 0.3)

    def spec(self, sid, path, done):
        lines = self.text(path).splitlines()
        first = next((i for i, x in enumerate(lines) if x.startswith("## ")), len(lines))
        head = [(m[1], m[2], i) for i, x in enumerate(lines[:first], 1) if (m := HEAD.match(x))]
        said = {name: (value, i) for name, value, i in head}
        title = next((m[1] for x in lines[:3] if (m := TITLE.match(x))), "")
        for t in ids(m[0]) if (m := TITLE_IDS.search(title)) else ():
            if f"spec:{t}" in self.g.nodes:  # one spec for several rows
                self.later.append((f"spec:{t}", "specified-in", sid, f"{path}:1"))
            elif done:
                self.titles.setdefault(f"spec:{t}", []).append(sid)
        node = self.g.nodes[sid]
        node["l0"] = TITLE_IDS.sub("", title)[:160] or node["l0"]
        node["status"] = "done" if done else node["status"] or said.get("Status", ("",))[0][:60]
        for name, kind in (("Depends on", "depends-on"), ("Same files as", "same-files-as")):
            value, i = said.get(name, ("", 0))  # after the first full stop comes free text
            self.by_hand += [(sid, kind, t, f"{path}:{i}", False) for t in ids(re.split(r"\.(?:\s|$)", value, maxsplit=1)[0])]
        value, i = said.get("Links", ("", 0))
        good, bad = links(value)
        self.g.issues += [("red", f"bad link: {path}:{i} `{part[:60]}`") for part in bad]
        self.by_hand += [(sid, kind, t, f"{path}:{i}", True) for kind, t in good]
        named = [(i, v, False) for name, v, i in head if name in ("Fit", "Tech")]
        self.mentions(sid, named + [(i, x, True) for i, x in enumerate(lines[first:], first + 1)], path)

    def mentions(self, sid, lines, path):
        """The files, specs and decisions a text names."""
        for i, line, body in lines:
            for t in TICK.findall(line):
                if ("/" in t or "." in t) and (f := self.g.file_of(t)):
                    self.g.edge(sid, "touches-file", f"file:{f}", f"{path}:{i}")
                elif body and f"spec:{t}" in self.g.nodes:
                    self.g.edge(sid, "mentions", f"spec:{t}", f"{path}:{i}")
            for d in cited(line) if body else ():
                self.g.edge(sid, "cites", f"dec:{d}", f"{path}:{i}")

    def questions(self):
        """A bullet with the lines below it, or a table's row, that names a spec or a file."""
        path, rows = self.d + "QUESTIONS.md", []
        for number, line in enumerate(self.text(path).splitlines(), 1):
            if line.startswith(("- ", "| ")) and set(line) - set("|-: "):
                rows.append([number, line])
            elif rows and line[:1] in (" ", "\t") and line.strip():
                rows[-1][1] += " " + line.strip()
        for number, text in rows:
            to = {f"spec:{t}" for t in ids(text)} & self.g.nodes.keys()
            to |= {f"file:{f}" for t in TICK.findall(text) if ("/" in t or "." in t) and (f := self.g.file_of(t))}
            if to:
                self.g.node(f"q:{number}", "q", re.sub(r"[*`|]", "", text.removeprefix("- ")).strip()[:120], path, line=number)
            for t in sorted(to):
                self.g.edge(f"q:{number}", "asks-about", t, f"{path}:{number}")

    def finish(self):
        """What needs every node, and the old names of renamed files."""
        for did, named, where in self.binds:
            for t in named:
                if to := self.g.ref(t):
                    self.g.edge(did, "binds", to, where)
                elif "/" in t or "." in t:
                    self.g.issues.append(("warn", f"binds a missing file: {where} `{t}`"))
        for mid, seeds, where in self.modules:
            for seed in seeds:
                if set(seed) & set("*?["):
                    of = seed if seed.startswith("spec:") else f"file:{seed}"
                    hits = [n for n in self.g.nodes if fnmatch.fnmatchcase(n, of)]
                else:
                    hits = [h for h in [self.g.ref(seed)] if h and h != mid]
                for h in hits:
                    self.g.edge(h, "part-of", mid, where, "!")
                if not hits:
                    self.g.issues.append(("red", f"module seed names nothing: {where} `{seed}`"))
        for src, kind, token, where, strict in self.by_hand:
            to = self.g.ref(token)
            if to and kind == "not":
                self.g.nodes[src].setdefault("not", []).append(to)
            elif to:
                self.g.edge(src, kind, to, where, "!")
            elif strict or not PROSE.fullmatch(token):  # a built spec's links rot; in open work it is a fault
                self.g.issues.append(("warn" if "/done/" in where else "red", f"dangling: {where} {kind} `{token}` names nothing"))
        for src, kind, to, where in self.later:
            self.g.edge(src, kind, to, where)


def job(graph, name, texts, docs="docs/"):
    """A job of `.work/<name>/` ({file: text}) as a node of its own, or as more about the spec of that name -> its id."""
    nid = graph.ref(name) if (graph.ref(name) or "").startswith(("spec:", "job:")) else f"job:{name}"
    first = next(iter(texts.values()), "")
    graph.node(nid, "job", next((x.lstrip("# ").strip() for x in first.splitlines() if x.strip()), name))
    graph.nodes[nid].setdefault("reads", []).extend(f".work/{name}/{f}" for f in texts)
    reader = Docs(graph, (), None, docs)
    for file, text in texts.items():
        reader.mentions(nid, [(i, x, True) for i, x in enumerate(text.splitlines(), 1)], f".work/{name}/{file}")
    return nid
