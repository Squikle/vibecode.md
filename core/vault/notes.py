"""The notes, built in memory from the docs' texts: the docs mirrored (one over `SPLIT_KB` split by its `## ` headings), one
note for each batch (its row, theme, merge and spec), feature, decision, question and merge, and the lines of the logs."""
import json
import re
from pathlib import Path

from vault import logs, parse, props as cheap_props
from vault.text import BAD_HEAD, clip, dangling, first_sentence, first_words, h12, history_key, ids, one_line, safe, sections

SPLIT_KB = 50                      # a mirrored doc over this becomes an index note plus one note per `## `
WHO = {"red": "a fix row; known red", "follow-up": "the product lead grooms it into a row",
       "choice": "taken by the building lane; the owner may overrule"}
FOR_OWNER = re.compile(r"for the (?:architect|owner)|\(reading\)", re.I)
OWNER_SECTION = "Open questions"    # QUESTIONS' section of the owner's questions (this kit's)
YAML11_BOOL = {"y", "n", "yes", "no", "on", "off", "true", "false"}
SPECS = "docs/specs"               # a spec is its batch's note, not a mirrored doc
DATE_KEYS = ("merged", "created", "updated", "date")      # local `YYYY-MM-DDTHH:MM`, or the day alone when the source has no time
WHERE_MAIN, WHERE_PREVIEW = "main", "preview"            # a batch's `where`: merged, or on the preview env only
PREVIEW_SRC = ".work/preview/state.json"
PREVIEW_ONLY = "on the preview env; no BACKLOG row, spec or merge names this branch"
UNSAFE = re.compile(r"[^a-z0-9._-]+")                     # what a branch may not bring into a note's file name
KEPT = {"tags", "number", "short"}           # a decision's own keys: no column of the table takes them
CALLOUT = {"Merged": "success", "3 Planned, can start": "tip", "2 Planned, waits": "warning", "1 Needs planning": "warning",
           "Parked": "quote", "4 Building": "example", "5 In review": "example"}


def part_name(doc, head):
    """The note a `## ` heading of a split doc becomes (`Build.mirror`): `<stem> - <heading>`, by `safe`."""
    return safe(f"{Path(doc).stem} - {head}")


def repeated_parts(doc, text):
    """[(heading, note)] for each `## ` heading (`sections`, a fenced one too) whose note an earlier heading of `doc`
    already names, without case as `Build.put` compares: split, the doc gives a second note of one name, a miss. Any
    size counts: a report grows by appends."""
    seen, out = set(), []
    for head, _, _ in sections(text):
        if head is not None:
            name = part_name(doc, head)
            out += [(head, name)] if name.lower() in seen else []
            seen.add(name.lower())
    return out


def note_bytes(meta: dict, body: str) -> bytes:
    """Frontmatter of one JSON value per line (a JSON scalar or list is valid YAML), `rev:` bare; a key YAML 1.1
    reads as a boolean (`no:`) quoted; an empty value left out."""
    lines = ["---"]
    for k, v in meta.items():
        if v is None or v == "":
            continue
        key = json.dumps(k) if k.lower() in YAML11_BOOL else k
        lines.append(f"rev: {v}" if k == "rev" else f"{key}: {json.dumps(v, ensure_ascii=False)}")
    return ("\n".join(lines + ["---", ""]) + body.rstrip() + "\n").encode("utf-8")


class Build:
    def __init__(s, texts, rev, hist=None, built="", preview=None, local=(), folder="docs/", tag="vault", names=()):
        """texts: {path: text}, the docs' folder as `docs/`; hist: `source.history`, {} without git; preview: branch -> sha8
        of what runs unmerged; local: [(name shown, text)] of the logs git never sees; folder: where the docs really are;
        names: how the docs call the owner (`owner_names` in .kit/kit.json)."""
        hist = hist or {}
        s.rev, s.built, s.preview, s.local, s.folder, s.tag = rev, built, dict(preview or {}), list(local), folder, tag + "/"
        s.done_at, s.subject_at, s.file_at, s.line_at = (hist.get(k, {}) for k in ("done", "subject", "file", "line"))
        s.merge_at, s.landed = hist.get("merge", {}), hist.get("landed", {})   # main's merges by sha8; id -> its merge
        s.out, s.miss, s.low, s.status, s.tried = {}, [], set(), {}, {}
        names = [n for n in ([names] if isinstance(names, str) else names) if n]     # one name without its list
        s.owner = re.compile("|".join([FOR_OWNER.pattern, *(rf"\b{re.escape(n)}\b" for n in names)]), re.I)
        s.log_miss, s.log_count = [], {}                 # a local log's bad lines; events per log
        s.specs = {Path(p).stem: p for p in sorted(texts) if p.startswith(SPECS + "/") and not Path(p).name.startswith("_")}
        skip = set(s.specs.values())
        s.docs = sorted((p for p in texts if p not in skip), key=lambda p: (p != "AGENTS.md", p.count("/") > 1, p))
        s.all, s.text = texts, {d: texts[d] for d in s.docs}
        add = s.miss.append
        s.entries, s.merged, orders = parse.merges(s.text.get("docs/MERGES.md", ""), add)
        got = parse.tables(lambda d: s.text.get(d, ""), s.text, orders, add, s.specs)
        s.heads = {d: [h for h, _, _ in sections(t) if h] for d, t in s.text.items()}
        s.big = {d: len(t.encode("utf-8")) > SPLIT_KB * 1024 for d, t in s.text.items()}
        s.rows, s.themes, s.feats, s.decs, s.qs = (got[k] for k in ("rows", "themes", "feats", "decisions", "questions"))
        s.done = {i for i, p in s.specs.items() if p.startswith(SPECS + "/done/")} | set(s.merged) | {
            i for i, r in s.rows.items() if r["status_text"].lower().startswith("merged")}
        for i in dict.fromkeys([*s.themes, *(i for f in s.feats for i in f["batches"])]):
            if i not in s.rows and i not in s.specs and i not in s.merged:
                add(f"ROADMAP names `{i}`: no BACKLOG row, no spec, no merge")
        s.bids = sorted(set(s.rows) | set(s.specs) | set(s.merged))
        s.batches, s.open = set(s.bids), {i for i in s.bids if i not in s.done}
        s.fnote = {f["no"]: safe(f"F{f['no']:02} {first_words(f['name'], 7)}") for f in s.feats}
        s.feat_of = {}
        for f in s.feats:
            for i in f["batches"]:
                s.feat_of.setdefault(i, f)
        s.entry_text = {e["batch"]: e["src"] for e in s.entries}
        s.amap = cheap_props.area_map(s.text)
        s.reports = {d: s.text[d] for d in s.docs if d.startswith("docs/reports/")}

    def real(s, path):
        """A path of the notes, as the project has it."""
        return s.folder + path[5:] if path.startswith("docs/") else path

    def bl(s, bid):
        return f"[[batches/{bid}]]"

    def linkify(s, text):
        """Backticked doc paths and known batch ids become wikilinks; every other byte stays as written."""
        def path(m):
            rel, part = m.group(1), m.group(2)
            if rel.startswith(SPECS + "/"):
                i = Path(rel).stem
                return s.bl(i) if i in s.specs else m.group(0)
            if rel not in s.text:
                return m.group(0)
            h = next((h for h in s.heads[rel] if part and h.startswith(part[1:] + ".")), None)
            if not part:
                return f"[[{rel[:-3]}]]"
            if h is None or BAD_HEAD.search(h):
                return f"[[{rel[:-3]}]] {part}"
            return f"[[{part_name(rel, h)}]]" if s.big[rel] else f"[[{rel[:-3]}#{h}]]"
        if s.folder != "docs/":
            text = text.replace("`" + s.folder, "`docs/")
        text = re.sub(r"`((?:docs/|AGENTS)[\w/.-]*?\.md)(#\d+)?`", path, text)
        return re.sub(r"`([a-z0-9][a-z0-9-]+)`", lambda m: s.bl(m.group(1)) if m.group(1) in s.batches else m.group(0), text)

    def put(s, rel, data):
        if rel in s.out or rel.lower() in s.low or rel.startswith(("/", "..")) or "/../" in rel:
            s.miss.append(f"clash or bad path: {rel}")
            return
        s.out[rel] = data if isinstance(data, bytes) else data.encode("utf-8")
        s.low.add(rel.lower())

    def add(s, rel, meta, body):
        """A note with no source text: a line of a log."""
        s.put(rel, note_bytes({**meta, "rev": s.rev}, body))

    def note(s, rel, props, body, source, text):
        s.put(rel, note_bytes({**props, "source": s.real(source), "source_hash": h12(text), "rev": s.rev}, body))

    def when(s, path):
        """A source file's first add and last change in git (its history followed across renames)."""
        c, u = s.file_at.get(history_key(path), (None, None))
        return {"created": c, "updated": u}

    def mirror(s, doc):
        text, kb, when = s.text[doc], len(s.text[doc].encode("utf-8")) / 1024, s.when(doc)
        if not s.big[doc]:
            return s.note(doc, {"tags": [s.tag + "doc"], **when}, s.linkify(text), doc, text)
        moc = [f"# {Path(doc).stem}", "", f"> [!info] Split from `{doc}` ({kb:.0f} KB) into {len(s.heads[doc])} parts", ""]
        for head, _, body in sections(text):
            if head is None:
                moc.append(s.linkify(body.split("\n", 1)[-1]))
                continue
            name = part_name(doc, head)
            moc.append(f"- [[{name}]]")
            s.note(f"{doc[:-3]}/{name}.md", {"tags": [s.tag + "doc-part"], "up": f"[[{doc[:-3]}]]"},
                   f"# {head}\n\n" + s.linkify(body), f"{doc}#{head}", body)
        s.note(doc, {"tags": [s.tag + "doc"], **when}, "\n".join(moc), doc, text)

    def name_of(s, bid, spec_text, title, what):
        """3+ words: the spec's H1, else the backlog title, else the first clause of what you get; never the bare id."""
        h1 = re.match(r"# (.+)", spec_text)
        h1 = re.sub(r"\s*\(`[\w-]+`\)\s*$", "", h1.group(1)) if h1 else ""
        cand = [one_line(re.sub(r"[`*]", "", c)) for c in (h1, title, clip(what.split(";")[0], 90))]
        cand = list(dict.fromkeys(c for c in cand if c and c != bid))
        name = next((c for c in cand if len(c.split()) >= 3), ": ".join(cand))
        return name if len(name.split()) >= 3 else f"The {bid} batch" + (f": {name}" if name else "")

    def overview(s, bid, sp, spec_text):
        """A spec no row, theme, feature or merge names: its note says it is not built from."""
        pv, rel = s.where(bid, None), sp
        s.note(f"batches/{bid}.md", {"tags": [s.tag + "overview"] + ([s.tag + "preview"] if pv else []), "batch": bid,
                                     "name": bid if pv else None, **pv, "spec": s.real(rel), **s.when(rel)},
               f"# {bid}\n\n> [!info] overview: not built from, no row\n\n---\n\n" + s.linkify(spec_text), rel, spec_text)

    def batch(s, bid):
        r, th, m, sp = s.rows.get(bid, {}), s.themes.get(bid, {}), s.merged.get(bid), s.specs.get(bid)
        spec_text = s.all[sp] if sp else ""
        if bid not in s.rows and bid not in s.themes and bid not in s.feat_of and not m and bid in s.open:
            return s.overview(bid, sp, spec_text)
        status, w = parse.label(bid, r, th, s.done, s.open)
        s.status[bid] = status
        if status is None:
            s.miss.append(parse.unlabelled(bid, r, th))
        road = "" if th.get("try") in (None, "—", "-") else th["try"]
        what, tr = ("; ".join(m["what"]), "; ".join(m["try"])) if status == "Merged" and m else (
            th.get("what") or r.get("what", ""), "")
        # a merged batch: its MERGES Try, else its spec's; an open one: its spec's; either: else the ROADMAP theme's
        tr = s.tried[bid] = (tr if status == "Merged" else "") or parse.spec_try(spec_text) or road
        f, spec = s.feat_of.get(bid), sp
        props = {"tags": [s.tag + "batch"], "batch": bid, "title": one_line(r.get("title", "")) or None,
                 "name": s.name_of(bid, spec_text, r.get("title", ""), what), "status": status,
                 "status_text": one_line(r.get("status_text", "")), "waits_on": ", ".join(w), "what": one_line(what),
                 "try": one_line(tr), "feature": f"[[{s.fnote[f['no']]}]]" if f else None, "feature_no": f["no"] if f else None,
                 "lands": f["lands"] if f else None, "order": r.get("order"), "area": r.get("area"),
                 "theme": th.get("theme") or (m or {}).get("theme"), "mark": th.get("mark"),
                 "merged": s.merged_date(bid, r, m) if status == "Merged" else None, "sha": (m or {}).get("sha"),
                 "spec": spec and s.real(spec), **s.where(bid, status), **(s.when(spec) if sp else {}), "version": (m or {}).get("version")}
        cheap, lines = s.cheap(bid, m)
        props.update(cheap)
        body = [f"# {bid}", "", f"> [!{CALLOUT.get(status, 'info')}] {status}" + (f" · {r['area']}" if r.get("area") else ""),
                f"> {s.linkify(props['name'] or props['title'] or '')}", ""]
        for k, v in (("What you get", what), ("Try", tr), ("Waits for", ", ".join(s.bl(x) if x in s.open else x for x in w)),
                     ("Feature", f and f"{props['feature']} · lands {f['lands']}"), ("Backlog", r.get("status_text"))):
            body += [f"**{k}:** " + s.linkify(v), ""] if v else []
        body += [x for line in lines for x in (line, "")]
        read = [d for d, on in (("docs/BACKLOG.md", r), (th.get("path", "docs/ROADMAP.md"), th), ("docs/MERGES.md", m)) if on and d in s.text]
        if read and not sp:     # the docs it is read from, linked: a note links something though its cause has no doc
            props["read_from"] = [s.linkify(f"`{d}`") for d in read]
            body += ["**Read from:** " + ", ".join(props["read_from"]), ""]
        if sp:                  # the batch note holds the spec: one name per batch
            body += ["---", "", s.linkify(spec_text)]
        src = spec or ("docs/BACKLOG.md" if r else th.get("path", "docs/ROADMAP.md") if th else "docs/MERGES.md")
        s.note(f"batches/{bid}.md", props, "\n".join(body), src, r.get("src", "") + th.get("src", "") + spec_text + repr(m) + repr(f))

    def where(s, bid, status):
        """Where the batch runs: `main` once merged; `preview` (with `preview: true` and the env's sha) while the
        preview env holds it and main does not; else nothing."""
        if status == "Merged":
            return {"where": WHERE_MAIN}
        if bid in s.preview:
            return {"where": WHERE_PREVIEW, "preview": True, "sha": s.preview[bid]}
        return {}

    def previews(s):
        """A preview branch with no batch note: a minimal note (`preview/<branch>.md`) the merged view lists."""
        seen = {Path(r).stem.lower() for r in s.out}                     # a note's name, once: no link turns ambiguous
        for b, sha in s.preview.items():
            if b in s.batches:
                continue
            stem = UNSAFE.sub("-", b.lower()).strip("-.") or "branch"       # `tmp/x` -> `tmp-x`; the name keeps the branch
            stem = stem if stem not in seen else f"{stem}-preview"
            if stem in seen:
                continue
            seen.add(stem)
            s.note(f"preview/{stem}.md", {"tags": [s.tag + "preview"], "batch": b, "name": b, "where": WHERE_PREVIEW,
                                          "preview": True, "sha": sha, "what": PREVIEW_ONLY},
                   f"# {b}\n\n> [!example] on the preview env · {sha}\n> {PREVIEW_ONLY}", PREVIEW_SRC, f"{b}@{sha}")

    def land_of(s, bid, m):
        """Its land on main: the MERGES entry's sha, else the newest first-parent commit whose subject names it."""
        sha = (m or {}).get("sha") or s.landed.get(bid)
        return s.merge_at.get(sha[:8]) or next((v for k, v in s.merge_at.items() if k.startswith(sha)), None) if sha else None

    def cheap(s, bid, m):
        """`vault_props.cheap`: its cause, the areas, docs and files its land touched, the batches it names, its
        report part; a report split into parts (`mirror`) is linked at its part."""
        entry = {"From": (m or {}).get("from"), "text": s.entry_text.get(bid, "")}
        small = {d: t for d, t in s.reports.items() if not s.big[d]}
        props, lines = cheap_props.cheap(bid, entry, s.land_of(bid, m) or {}, s.batches, s.out, s.amap, small)
        head = None if props.get("report") else cheap_props.report_head(bid, {d: t for d, t in s.reports.items() if s.big[d]})
        if head:
            props["report"] = [f"[[{part_name(*head)}]]"]
            lines.append(f"**Report:** {props['report'][0]}")
        return props, lines

    def merged_date(s, bid, r, m):
        """The first with a time of: git's move of its spec into done, the MERGES stamp, a merge subject naming it; else
        the day of the old MERGES tables or of its backlog status."""
        st = re.search(r"\d{4}-\d\d-\d\d", r.get("status_text", "")) if r else None
        got = [d for d in (s.done_at.get(bid), (m or {}).get("date"), s.subject_at.get(bid), st and st.group(0)) if d]
        return next((d for d in got if "T" in d), got[0] if got else None)

    def features(s):
        for f in s.feats:
            rows = [(i, {**(s.themes.get(i) or s.merged_row(i)), **({"try": s.tried[i]} if s.tried.get(i) else {})})
                    for i in f["batches"] if i in s.batches]
            tries = [t["try"] for _, t in rows if t.get("try") not in (None, "", "—", "-")]
            props = {"tags": [s.tag + "feature"], "no": f["no"], "name": f["name"], "batches": [s.bl(i) for i, _ in rows],
                     "left": f["left"], "state": f["state"], "lands": f["lands"],
                     "try": one_line("; ".join(dict.fromkeys(tries))), "open": parse.feature_open(f["left"])}
            body = [f"# F{f['no']:02} {f['name']}", "", f"> [!tip] lands {f['lands']} · {f['left']} left",
                    f"> {s.linkify(f['state'])}", "", "| Batch | Status | What you get | Try |", "|---|---|---|---|"]
            body += [f"| {s.bl(i)} | {s.status.get(i) or ''} | {t.get('what', '')} | {t.get('try', '')} |" for i, t in rows]
            s.note(f"features/{s.fnote[f['no']]}.md", props, "\n".join(body), f["source"], f["src"])

    def merged_row(s, bid):
        m = s.merged.get(bid) or {}
        return {"what": "; ".join(m.get("what", [])), "try": "; ".join(m.get("try", []))}

    def decisions(s):
        """One note per numbered row: its other columns (this kit's `Why`, `Where`) as properties and body lines."""
        for d in s.decs:
            n, txt, binds, head = d["n"], d["text"], d["binds"], d["area"]
            to, lead = re.match(r"→\s*(\d+)", txt), re.match(r"\*\*(.+?)\*\*", txt)
            short = clip(re.sub(r"[`*]", "", lead.group(1) if lead else first_sentence(txt)), 90)
            reading = "(reading)" in txt
            more = [(k, v) for k, v in d.get("more", []) if v]
            props = {"tags": [s.tag + "decision"], "number": n, "area": head, "short": short, "reading": reading,
                     "replaced_by": f"[[D{int(to.group(1)):03}]]" if to else None,
                     "binds": [s.bl(b) for b in ids(binds) if b in s.batches],
                     **{k.lower(): one_line(v) for k, v in more if k.lower() not in KEPT}}
            body = [f"# D{n:03}", "", f"> [!{'warning' if reading else 'note'}] {head}", f"> {short}", "", s.linkify(txt)]
            body += [x for k, v in more + ([("Binds", binds)] if binds else []) for x in ("", f"**{k}:** {s.linkify(v)}")]
            s.note(f"decisions/D{n:03}.md", props, "\n".join(body), d["source"], d["src"])

    def question(s, e):
        kind, area, head, text, raw, row = (e[k] for k in ("kind", "area", "head", "text", "raw", "row"))
        lead = re.match(r"-?\s*\*\*(.+?)\*\*\s*(\((?:[^()]|\([^()]*\))*\))?", raw)
        title = first_words(lead.group(1) if lead else row[0] if row else text.removeprefix("- "), 9)
        by = e.get("by") or ""
        if not by:
            by = lead.group(2)[1:-1] if lead and lead.group(2) else (row[0].split(":")[0] if row and ":" in row[0] else "")
            if not (re.search(r"20\d\d-\d\d-\d\d|machine|lane|review|nit \d|owner|architect", by, re.I)
                    or any(b in s.batches for b in ids(by))):
                by = ""                               # a path or an aside in parentheses, not who raised it
        date = re.search(r"20\d\d-\d\d-\d\d", raw)
        at = s.line_at.get(raw.split("\n", 1)[0], "")       # the commit that wrote the line: its time, when the day agrees
        date = (at if date and at[:10] == date.group(0) else date.group(0)) if date else None
        named = [b for b in ids(raw) if b in s.batches]
        props = {"tags": [s.tag + "question"], "kind": kind, "who": WHO[kind], "by": clip(re.sub(r"[`*]", "", by), 90) or None,
                 "batch": next((s.bl(b) for b in named if b in s.open), None),
                 "for_owner": bool(s.owner.search(raw)) or (head or "").startswith(OWNER_SECTION), "area": area or head,
                 "date": date, "batches": sorted({s.bl(b) for b in named})}
        s.note(f"questions/{kind}/{safe(title)} {h12(raw)[:4]}.md", props,
               f"# {title}\n\n" + s.linkify(raw.removeprefix("- ") if not row else text), e["source"], raw)

    def questions(s):
        for e in s.qs:
            s.question(e)

    def merges(s):
        for e in s.entries:
            date, tm, bid, f = e["date"], e["time"], e["batch"], e["f"]
            s.note(f"merges/{date} {tm.replace(':', '')} {bid}.md",
                   {"tags": [s.tag + "merge"], "date": f"{date}T{tm}", "batch": s.bl(bid) if bid in s.batches else bid,
                    "sha": e["sha"], "up": f.get("Up")},
                   f"# {bid} merged {date} {tm}\n\n**What:** {f.get('What', '')}\n\n**Try:** {f.get('Try', '')}",
                   "docs/MERGES.md", e["src"])

    def run(s, views=None):
        """Every note, then `views(s)` (the tables and the hub); returns the links that name nothing."""
        for d in s.docs:
            s.mirror(d)
        for bid in s.bids:
            s.batch(bid)
        for kind in (s.previews, s.features, s.decisions, s.questions, s.merges):
            kind()
        logs.notes(s)
        if views:
            views(s)
        return dangling(s.out)
