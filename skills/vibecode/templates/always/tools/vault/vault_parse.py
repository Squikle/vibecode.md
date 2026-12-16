"""Parsers of the vault script: BACKLOG rows, ROADMAP plain view and theme rows, MERGES entries and tables, status labels.
Each returns plain dicts and reports a row of an unknown shape through `miss(text)`."""
import re

from vault_text import STATE, cells, clip, ids, one_line, sections

PLAIN_HEAD = ["#", "Feature", "Batches", "Left", "State", "Lands"]
PLAIN = "The plain view"                         # ROADMAP's features table sits under this heading, when it has one
SEPARATOR = set("|-: ")
# BACKLOG's columns past `#` and `Batch` -> the row's key: this kit's `What`, `Waits on`; an older `Area`, `Waits for`
BACKLOG_COLS = {"Area": "area", "What": "what", "Status": "status_text", "Waits on": "waits_text",
                "Waits for": "waits_text", "Same files as": "same", "Spec": "spec"}
THEMES = "docs/roadmap-themes.md"                 # ROADMAP's theme tables, when a project moves them out of ROADMAP
PARKED = ("held", "postponed", "optional", "nice to have")
REJECTED = "Rejected, do not try again"          # DECISIONS' table of options not numbered
# A lane's decision before its merge: `DNEW-<branch>`, `-2` for its second, as its number and in its
# citations; `tools/coordinate/integrate.py` gives each `main`'s next number. Its row is read past, never a miss.
DNEW = re.compile(r"\bDNEW-\w(?:[\w.-]*\w)?")
GATE = re.compile(r"\b(?:ready (?:after|once)|not started before|waits? (?:for|with))\s+([^;(]+)", re.I)
PROSE = re.compile(r"^\*\*(?:On the board|Nothing visible|Under the hood)[^*]*:\*\* `([\w-]+)`(?: \([^)]*\))?: (.+)")
# An old-shape merge's cause, after its table or line: `- **From** `<id>`: <refs>`
OLD_FROM = re.compile(r"^- \*\*From\*\* `([\w-]+)`: (.+)$", re.M)
ENTRY = re.compile(r"^### (\d{4}-\d\d-\d\d) (\d\d:\d\d) · ([\w-]+) · (\w+)\n\n?((?:- .*\n?)*)", re.M)


# A spec's Try: ONE line `**Try:** <one clause>` (`docs/PLANNING.md` section 4); `-` or a dash is none
SPEC_TRY = re.compile(r"^\*\*Try:\*\*[ \t]*(.*?)[ \t\r]*$", re.M)      # a CRLF file leaves a `\r` before the `$`
NO_TRY = ("", "-", "–", "—")
OWNER = "the owner's word"                       # what a row waiting for the owner waits for


def spec_tries(text):
    """The text after each `**Try:**` line start of a spec."""
    return SPEC_TRY.findall(text)


def spec_try(text):
    """A spec's Try, or "" when it has none, a dash or two lines (one batch, one Try)."""
    got = spec_tries(text)
    return one_line(got[0]) if len(got) == 1 and got[0] not in NO_TRY else ""


def table_rows(text):
    """Each table row but separators: (its header's cells or None, its cells, the line, its 0-based line number); a
    header is the row a `|---|` line follows."""
    lines, head = text.splitlines(), None
    for n, l in enumerate(lines):
        if not l.startswith("|"):
            head = None
            continue
        if set(l) <= SEPARATOR:
            continue
        if n + 1 < len(lines) and lines[n + 1].startswith("|") and set(lines[n + 1]) <= SEPARATOR:
            head = cells(l)
            continue
        yield head, cells(l), l, n


def backlog(text, miss):
    """BACKLOG's rows by its header (`BACKLOG_COLS`): `#` and `Batch` first, the rest by name, so this kit's 7 columns
    and an older 6 read alike. A row off its header (cells, number or `id`) is a miss."""
    rows = {}
    for head, c, l, _ in table_rows(text):
        r = dict(zip(head, c)) if head and head[:2] == ["#", "Batch"] and len(c) == len(head) else {}
        m = re.match(r"`([\w-]+)`\s*(.*)", r["Batch"]) if r and c[0].isdigit() else None
        if not m:
            miss(f"BACKLOG row: {l[:70]}")
            continue
        got = dict.fromkeys(BACKLOG_COLS.values(), "")
        got.update({k: r[col] for col, k in BACKLOG_COLS.items() if col in r})
        rows[m.group(1)] = {"order": int(c[0]), "title": m.group(2), **got, "src": l}
    return rows


BATCH_TICK = re.compile(r"`([\w-]+)`")  # a backticked batch id as BACKLOG writes it, either case


def themes(text, miss, known=()):
    """ROADMAP's `## N. Theme` tables: `| mark | ids | what | try |`; a row of two ids marks both. `known`: the batch
    ids of BACKLOG and the specs; an id outside `ids()` (uppercase: `B04-pivot-and-fonts`) is read only when known,
    so a backticked word (`QA`) is never a batch."""
    rows = {}
    for head, _, body in sections(text):
        if not (head and head[0].isdigit()):
            continue
        for l in body.splitlines():
            c = cells(l) if l.startswith("| ") else []
            if not c or c[1:2] == ["Batch"] or set(l) <= set("|- "):
                continue
            found = ids(c[1]) if len(c) == 4 else []  # a row of another cell count is a miss
            found += [i for i in BATCH_TICK.findall(c[1]) if i in known and i not in found] if len(c) == 4 else []
            if not found:
                miss(f"ROADMAP row: {l[:70]}")
            for i in found:
                mark = next((v for e, v in STATE.items() if c[0].startswith(e)), "")
                rows[i] = {"theme": head, "mark": mark, "mark_text": c[0], "what": c[2], "try": c[3], "src": l}
    return rows


def all_themes(text, miss, known=()):
    """The theme rows of ROADMAP and of `THEMES`, each with the doc it was read from (`path`); `text(doc)` is "" for a
    doc the tree lacks, so a tree with no `THEMES` reads ROADMAP's tables alone."""
    out = {}
    for doc in ("docs/ROADMAP.md", THEMES):
        out.update({i: {**r, "path": doc} for i, r in themes(text(doc), miss, known).items()})
    return out


def decisions(text, miss):
    """DECISIONS' numbered rows, each with its section and its 1-based line: `| n | text | binds |`, or by a header
    `| # | Decision | ... |` its other columns (this kit's `Why`, `Where`) as `more` [(column, cell)]; another row (not
    a header, not the rejected table, not a lane's `DNEW-` or `NEW`: its merge numbers it) or one with more cells than
    its header is a miss; one short only of trailing cells reads them empty (an older project's rows with no `Binds`
    cell, as its own builder reads them)."""
    out = []
    for area, start, body in sections(text):
        for head, c, l, k in table_rows(body):
            named = head is not None and head[:2] == ["#", "Decision"]
            if c[0] == "#" or area == REJECTED:
                continue
            if named and len(c) > len(head):
                miss(f"docs/DECISIONS.md:{start + k + 1}: {len(c)} cells, the header has {len(head)}")
                continue
            if DNEW.fullmatch(c[0]) or c[0] == "NEW":
                continue
            if len(c) < 2 or not c[0].isdigit():
                miss(f"DECISIONS row: {l[:70]}")
                continue
            r = dict(zip(head, c + [""] * (len(head) - len(c)))) if named else {"Binds": c[2] if len(c) > 2 else ""}
            more = [(h, v) for h, v in r.items() if h not in ("#", "Decision", "Binds")]
            out.append({"n": int(c[0]), "area": area, "text": c[1], "binds": r.get("Binds", ""), "more": more,
                        "line": start + k + 1, "src": l})
    return out


# QUESTIONS' sections, by the start of their heading -> the entry kind: this kit's two tables, an older doc's three
QUESTION_SHAPES = ({"Open questions": "choice", "Known red and flaky tests": "red"},
                   {"Known red tests": "red", "Follow-ups": "follow-up", "Small questions and the choices taken": "choice"})
QUESTION_KINDS = {k: v for shape in QUESTION_SHAPES for k, v in shape.items()}


def questions(text, miss):
    """QUESTIONS' entries by section: a bullet with its indented lines, a table row (`by`: its `Asked by` cell) or a
    red's bold line. The shape is the one whose sections the doc holds (this kit's when it holds none); a missing
    section of it is a miss."""
    secs, out = {h: (h, b) for h, _, b in sections(text) if h}, []
    find = lambda start: next((v for h, v in secs.items() if h.startswith(start)), None)
    shape = next((s for s in QUESTION_SHAPES if any(find(k) for k in s)), None)
    if shape is None:
        miss("QUESTIONS: no section " + " or ".join(f"'{k}'" for s in QUESTION_SHAPES for k in s))
        return out
    for start, kind in shape.items():
        if find(start) is None:
            miss(f"QUESTIONS: no section '{start}'")
            continue
        head, body = find(start)
        area, ent, rows = None, [], {n: (h, c) for h, c, _, n in table_rows(body)}
        for n, l in enumerate(body.splitlines()):
            h, c = rows.get(n, (None, []))
            if l.startswith("### "):
                area = l[4:].strip()
            elif l.startswith("- ") or c or (kind == "red" and l.startswith("**")):
                by = dict(zip(h, c)).get("Asked by", "") if h and len(h) == len(c) else ""
                ent.append({"kind": kind, "area": area, "head": head, "text": " · ".join(c) if c else l, "raw": l,
                            "row": c, "by": by})
            elif ent and l.startswith((" ", "\t")) and l.strip():
                ent[-1]["raw"] += "\n" + l
        out += [{**e, "source": f"docs/QUESTIONS.md#{e['area'] or head}"} for e in ent]
    return out


def old_shape(need, text, orders, miss, specs=()):
    """The old tables' dicts, as `vault_items.read` gives them from the item files; `need(doc)` reads a doc that must
    be there, `orders` are the merge log's id orders (a plain view's range), `specs` the spec ids."""
    rows = backlog(need("docs/BACKLOG.md"), miss)
    return {"rows": rows, "themes": all_themes(lambda d: text.get(d, "") if d == THEMES else need(d), miss,
                                               set(rows) | set(specs)),
            "feats": [{**f, "source": "docs/ROADMAP.md#The plain view"}
                      for f in plain_view(text.get("docs/ROADMAP.md", ""), [list(rows)] + orders, miss)],
            "decisions": [{**d, "source": f"docs/DECISIONS.md#{d['area']}"} for d in decisions(need("docs/DECISIONS.md"), miss)],
            "questions": questions(text["docs/QUESTIONS.md"], miss) if "docs/QUESTIONS.md" in text else []}


def span(a, b, orders):
    """The ids from a to b in the first order that holds both (the backlog, then the merge log's tables)."""
    for order in orders:
        if a in order and b in order and order.index(a) <= order.index(b):
            return order[order.index(a):order.index(b) + 1]
    return None


def feature_open(left):
    """A feature of ROADMAP's plain view is open while its `Left` cell is not `0`, `none` or a dash: the plan's word,
    not the merge log's. The vault's `open` and the app's MINOR (`tools/coordinate/version.py`) read it here."""
    return not re.match("0\\b|none\\b|—", left.strip().lower())


def batch_cell(cell, orders):
    """`a`, `b` · `a` to `b` · `x-1`, `-2` · `...`, but `c`: the ids in order, or None for a cell of another shape."""
    main, _, but = re.sub(r",?\s+but\s+", " but ", cell, count=1).partition(" but ")
    out = []
    for item in [x.strip() for x in main.split(",") if x.strip()]:
        rng = re.fullmatch(r"`([\w-]+)` to `([\w-]+)`", item)
        one = re.fullmatch(r"`(-?[\w-]+)`", item)
        if rng:
            got = span(rng.group(1), rng.group(2), orders)
            if got is None:
                return None
            out += got
        elif one:
            out += ids((f"`{out[-1]}` " if out else "") + item)[1 if out else 0:]
        else:
            return None
    drop = set(ids(but))
    return [i for i in out if i not in drop] or None


def plain_view(text, orders, miss):
    """ROADMAP's first table `| # | Feature | Batches | Left | State | Lands |`: one feature per row."""
    lines, feats = text.splitlines(), []
    at = next((n for n, l in enumerate(lines) if l.startswith("| ") and cells(l) == PLAIN_HEAD), None)
    if at is None:                               # a ROADMAP of themes alone (this kit's) has no features
        if any(h == PLAIN for h, _, _ in sections(text)):
            miss("ROADMAP: no plain view table")
        return feats
    for l in lines[at + 2:]:
        if not l.startswith("|"):
            break
        c = cells(l)
        got = batch_cell(c[2], orders) if len(c) == 6 and c[0].isdigit() else None
        if got is None:
            miss(f"ROADMAP plain row: {l[:70]}")
            continue
        feats.append({"no": int(c[0]), "name": c[1], "batches": got, "left": c[3], "state": c[4], "lands": c[5], "src": l})
    return feats


def _add(merged, bid, **kv):
    r = merged.setdefault(bid, {"what": [], "try": [], "date": None, "theme": None, "sha": None, "from": None, "version": None})
    for k in ("what", "try"):
        v = one_line(kv.pop(k, "")).removeprefix("try: ")
        if v and v not in ("—", "-") and v not in r[k]:
            r[k].append(v)
    for k, v in kv.items():
        r[k] = r[k] or v


def merges(text, miss):
    """MERGES: the new `### date time · id · sha` entries, the old `### Since` tables of what merged, the `Built` tables.
    Returns (entries, merged id -> {what, try, date, theme, sha, from}, the Built tables' id orders)."""
    entries, merged, orders, text = [], {}, [], text.replace("\r\n", "\n")     # a file written with CRLF reads alike
    for m in ENTRY.finditer(text):
        date, tm, bid, sha, body = m.groups()
        f = dict(re.findall(r"- \*\*(\w+):\*\* (.*)", body))
        entries.append({"date": date, "time": tm, "batch": bid, "sha": sha, "f": f, "src": m.group(0)})
        _add(merged, bid, what=f.get("What", ""), date=f"{date}T{tm}", sha=sha, version=f.get("Version"), **{"try": f.get("Try", ""), "from": f.get("From")})
    for m in re.finditer(r"^### \d{4}-\d\d-\d\d .*$", text, re.M):
        if not re.match(r"### \S+ \d\d:\d\d · [\w-]+ · \w+$", m.group(0)):
            miss(f"docs/MERGES.md:{text.count(chr(10), 0, m.start()) + 1}: not `### date time · id · sha`: {m.group(0)[:70]}")
    top = head = kind = None
    table, lines = [], text.splitlines()
    for n, l in enumerate(lines):
        if l.startswith("## "):
            top, head, kind = l[3:], None, None
        elif l.startswith("### "):
            head, kind = l[4:], None
        elif l.startswith("| ") and n + 1 < len(lines) and lines[n + 1].startswith("|---"):
            hc, kind, table = cells(l), None, []
            if top and top.startswith("Built") and hc == ["", "Batch", "What you get", "Try"]:
                kind = "built"; orders.append(table)
            elif head and head.startswith("Since") and hc[:2] in (["Batch", "What you get"], ["Batch", "What changed"]):
                kind = hc[1]
        elif kind and l.startswith("| "):
            _row(merged, kind, head, cells(l), table)
        elif head and head.startswith("Since") and PROSE.match(l):
            m, dates = PROSE.match(l), re.findall(r"\d{4}-\d\d-\d\d", head)
            _add(merged, m.group(1), what=clip(m.group(2), 200), date=dates[-1] if dates else None)
    for bid, refs in OLD_FROM.findall(text):
        _add(merged, bid, **{"from": refs.strip()})
    return entries, merged, orders


def _row(merged, kind, head, c, table):
    if kind == "built":
        if len(c) == 4 and c[0].startswith("✅"):
            for i in ids(c[1]):
                table.append(i)
                _add(merged, i, what=c[2], theme=re.sub(r"^\d+\.\s*", "", head or "") or None, **{"try": c[3]})
        return
    if len(c) not in (2, 3):
        return
    dates, extra = re.findall(r"\d{4}-\d\d-\d\d", head), (c[2] if len(c) == 3 else "")
    if c[0].startswith("all"):                       # `| all | try: ... |`: the try of every batch above in this table
        for i in table:
            _add(merged, i, **{"try": c[1]})
        return
    if kind == "What changed" and not c[1].startswith("merged"):
        return                                       # a plan note (`reproduced`, `still held`), not a merge
    for i in ids(c[0]):
        if i not in table:
            table.append(i)
        tr = c[1].startswith("try: ")
        _add(merged, i, what="" if tr else c[1].removeprefix("merged: "), date=dates[-1] if dates else None,
             **{"try": c[1] if tr else extra})


def waits(row, open_ids):
    """What a ready row waits for: its open `Waits for` ids, the owner's word, and the gates its status names."""
    st, wt, out = row.get("status_text", ""), row.get("waits_text", ""), []
    for i in ids(wt):
        if i in open_ids and i not in out:
            out.append(i)
    if re.search(r"owner's word|your word", wt, re.I) and OWNER not in out:
        out.append(OWNER)
    for m in GATE.finditer(st):
        found, gate = ids(m.group(1)), clip(m.group(1).strip(" ,"), 50)
        if found:
            out += [i for i in found if i in open_ids and i not in out]
        elif not (gate.lower().startswith(("the owner", "owner")) and OWNER in out):
            out.append(gate)
    return out


def label(bid, row, theme, done, open_ids):
    """(label, waits) of a batch; label None when nothing maps it (a miss)."""
    row, theme = row or {}, theme or {}
    low, mark, mtext = row.get("status_text", "").lower(), theme.get("mark", ""), theme.get("mark_text", "").lower()
    if bid in done or low.startswith("merged") or mark == "done":
        return "Merged", []
    if mark in ("building", "review"):
        return ("4 Building" if mark == "building" else "5 In review"), []
    if any(k in low or k in mtext for k in PARKED):
        return "Parked", []
    if "needs grooming" in low or low.startswith("research") or (not row and mark == "grooming"):
        return "1 Needs planning", []
    if low.startswith(("ready", "starts with")) or (not row and mark in ("ready", "owner")):  # a spec's "starts with a spike"
        w = waits(row, open_ids) if row else ([clip(re.sub(r"^\W+", "", theme["mark_text"]) or OWNER, 50)] if mark == "owner" else [])
        return ("2 Planned, waits" if w else "3 Planned, can start"), w
    return None, []


LABELLED = ("a status starting `merged`, `ready`, `starts with` or `research`, or holding `needs grooming`, "
            + ", ".join(f"`{p}`" for p in PARKED) + "; or a ROADMAP mark")


def unlabelled(bid, row, theme):
    """The miss of a batch `label` maps to nothing: its row, its status and what `label` takes."""
    where = f"docs/BACKLOG.md #{row['order']}" if row and "order" in row else "docs/ROADMAP.md"
    said = clip(one_line((row or {}).get("status_text") or (theme or {}).get("mark_text", "")), 60)
    return f"status of `{bid}` ({where}): {said}; a label takes {LABELLED}"
