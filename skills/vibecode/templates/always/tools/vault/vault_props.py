"""A batch note's cheap properties (`merge-cause`), from the docs and git alone: its cause (`from`, its MERGES entry's
**From:**), the code areas, docs and files its land on main touched, the land's base, and the other batches its
commits or MERGES text name (`related`), its report part (`report`). The land comes from `vault_source.lands`; a
build from `--src` has none.
Stdlib only."""
import functools, re

# A cause's ref (as tools/work/cause.py): a backticked docs path or batch id, or a person's dated word (`Owner
# 2026-11-24: "<quote>"`, `Owner, 2026-11-24 19:4x: ..`; any capitalized name).
REF = re.compile(r'`(docs/[\w./-]+?\.md(?:#\d+)?)`|`([A-Za-z0-9][A-Za-z0-9-]*)`|\b([A-Z][\w-]*),? (\d{4}-\d\d-\d\d)'
                 r'(?: \d\d:\d[\dx])?:')
TICKED = re.compile(r"`([a-z0-9][a-z0-9-]+)`")
MAP_COLS = ("File", "File or folder", "Where", "Path")     # a code map's column of files and folders
FILES_KEPT = 40                    # a note lists this many changed paths at most; `files_n` counts them all
BAD_HEAD = re.compile(r"[|#^\[\]:%]")  # a heading a wikilink cannot point into: the link names the doc alone


def area_map(texts: dict) -> list:
    """The code maps' rows -> [(path or folder as written, area, is a folder)], longest first. `docs/ARCHITECTURE.md`:
    the area is the path itself; `docs/architecture/<area>.md`: the area's note, its paths relative to the area's own
    root, so a changed path matches by its end. The column is the one headed File, File or folder, Where or Path."""
    out = []
    for doc, text in texts.items():
        if doc != "docs/ARCHITECTURE.md" and not doc.startswith("docs/architecture/"):
            continue
        col = None
        for line in text.splitlines():
            c = [x.strip() for x in line.split("|")[1:-1]] if line.startswith("| ") else []
            if c and c[0] != "---" and not c[0].startswith("`") and any(x in MAP_COLS for x in c):
                col = next(n for n, x in enumerate(c) if x in MAP_COLS)
                continue
            if col is None or len(c) <= col:
                continue
            for p in re.findall(r"`([\w./-]+)`", c[col]):
                if p.endswith("/") or re.search(r"\.\w+$", p):
                    area = p if doc == "docs/ARCHITECTURE.md" else f"[[{doc[:-3]}]]"
                    out.append((p.strip("/"), area, p.endswith("/")))
    return sorted(set(out), key=lambda e: -len(e[0]))


def areas_of(files, amap) -> list:
    """The areas whose code map names one of `files`: the longest match per file wins (all of a tie)."""
    out = []
    for f in files:
        f = "/" + f
        best = [(len(p), a) for p, a, folder in amap if (f"/{p}/" in f if folder else f.endswith("/" + p))]
        top = max((n for n, _ in best), default=0)
        out += [a for n, a in best if n == top and a not in out]
    return sorted(out)


def cause_refs(text) -> list:
    """A `From:` text's refs, each once: a docs path or an id as backticked, a person's word as `<Name> <day>`;
    `unknown` when it says so (the docs it searched stay in the note's body only)."""
    if (text or "").strip().lower().startswith("unknown"):
        return ["unknown"]
    out = []
    for m in REF.finditer(text or ""):
        ref = f"`{m.group(1) or m.group(2)}`" if not m.group(4) else f"{m.group(3)} {m.group(4)}"
        if ref not in out:
            out.append(ref)
    return out


def related(bid, texts, known, skip) -> list:
    """Other known batch ids the land's commits or its MERGES text name backticked."""
    out = []
    for t in texts:
        for i in TICKED.findall(t or ""):
            if i != bid and i in known and i not in skip and i not in out:
                out.append(i)
    return out


@functools.lru_cache(maxsize=1024)
def report_heads(text):
    """A report's `## ` headings, read once per text: every batch note asks every report."""
    return tuple(re.findall(r"^## (.+?)\s*$", text, re.M))


def report_head(bid, texts):
    """The first report part (a `## ` heading of `docs/reports/*.md` but the archive, newest file name first) whose
    heading starts with the id: (doc, heading), else None. `integrate.py` appends each report so."""
    pat = re.compile(rf"^`?{re.escape(bid)}`?(?![\w-])")
    for doc in sorted((d for d in texts if d.startswith("docs/reports/") and "/archive/" not in d), reverse=True):
        for h in report_heads(texts[doc]):
            if pat.match(h):
                return doc, h
    return None


def linker(known, out):
    """A backticked ref -> its note's link when the vault has it (a batch, a mirrored doc), else as written."""
    def link(ref):
        name = ref.strip("`")
        if name in known:
            return f"[[batches/{name}]]"
        doc = name.split("#", 1)[0]
        return f"[[{doc[:-3]}]]" if doc.endswith(".md") and doc in out else ref
    return link


def cheap(bid, entry, land, known, out, amap, reports=None):
    """(properties, body lines) of a batch note. `entry`: its MERGES entry's fields (`From`, `text`); `land`: its
    `lands` record (`files`, `base`, `ids`) or {}; `known`: every batch id; `out`: the build's notes so far;
    `reports`: {`docs/reports/*.md`: its text}."""
    link = linker(known, out)
    cause = cause_refs(entry.get("From"))
    files = sorted(land.get("files", []))
    rel = related(bid, [entry.get("text", "")] + [f"`{i}`" for i in land.get("ids", [])], known,
                  {c.strip("`") for c in cause})
    props = {"from": [link(c) for c in cause] or None, "areas": areas_of(files, amap) or None,
             "docs": [link(f"`{f}`") for f in files if f.endswith(".md") and f in out] or None,
             "files": files[:FILES_KEPT] or None, "files_n": len(files) or None,
             "related": [link(f"`{i}`") for i in rel] or None, "base": land.get("base")}
    head = report_head(bid, reports or {})
    if head:
        doc, h = head
        props["report"] = [f"[[{doc[:-3]}]]" if BAD_HEAD.search(h) else f"[[{doc[:-3]}#{h}]]"]
    lines = ["**From:** " + re.sub(r"`[^`\n]+`", lambda m: link(m.group(0)), entry["From"])] if entry.get("From") else []
    for k, key in (("Areas", "areas"), ("Docs", "docs"), ("Related", "related"), ("Report", "report")):
        lines += [f"**{k}:** " + ", ".join(props[key])] if props.get(key) else []
    return props, lines
