"""The vault's views, at its root: the `*.base` files (Obsidian 1.9+, a core plugin), the hub `index.md`, `Docs.md` (every
mirrored doc) and `Graph.md` (what the graph's colours mean); and the date keys as datetime properties in
`.obsidian/types.json`, each once (`types`, called by `vault_app.settings`)."""
import json

from vault_build import DATE_KEYS, TAG

HUB, DOCS, GRAPH = "index.md", "Docs", "Graph"
MERGED_VIEW = "Merged + preview"     # Batches.base: the merged batches and what a preview env runs, preview first
BASES = ("Batches", "Features", "Decisions", "Questions", "Merges", "Logs")
UNDO = ["## Undo what Obsidian wrote over a build", "",
        "1. The vault is its own git repo (`vault_git.py`): each build commits `edits <time>` (your changes and the "
        "app's, first), then `build <rev>`.",
        "2. A change you didn't make (say `.obsidian/graph.json`): restore it from that repo (`git -C <vault> restore "
        "<file>`, or the Obsidian Git plugin's Source Control view).",
        "3. Then **Ctrl+P → Reload app without saving**: the app still holds the old copy and writes it back when it "
        "closes."]
# The graph's colour groups, the first match wins (Settings → Graph → Groups): (query, colour, what it shows)
GRAPH_KEY = (
    ('["status":"3 Planned, can start"]', "green", "a batch that can start now"),
    ('["status":"2 Planned, waits"] OR ["status":"1 Needs planning"] OR ["status":Parked]', "grey",
     "a batch that waits, needs planning or is parked"),
    ("path:features", "gold", "an open feature"),
    ("path:batches", "blue", "any other open batch (building, in review, an overview)"),
    ('path:docs/architecture OR path:"docs/ARCHITECTURE.md"', "purple", "a code area"),
    ('path:"docs/DECISIONS"', "teal", "the decisions"),
)
# The graph's filter: the main concepts, nothing that grows with every merge
GRAPH_SEARCH = ('(path:features OR path:batches OR path:docs/architecture OR path:"docs/ARCHITECTURE.md")'
                ' -["status":Merged] -["open":false]')
LOG_VIEWS = [  # the events; a log's index note (`log/<name>.md`) sits one folder up: (name, columns, group, sort, filters)
    ("Newest", "note.date, note.type, note.log, file.name", None, "note.date", ['file.folder != "log"']),
    ("By type", "note.date, note.log, file.name", "note.type", "note.date", ['file.folder != "log"']),
    ("By day", "note.date, note.type, note.log, file.name", "note.day DESC", "note.date", ['file.folder != "log"']),
    ("Reds by test", "note.date, note.part, note.machine, note.sha", "note.test", "note.date",
     ['file.folder != "log"', 'note.type == "red"']),
    ("Flaky by test", "note.date, note.part, note.machine, note.sha", "note.test", "note.date",
     ['file.folder != "log"', 'note.type == "flaky"'])]


def base(tags, views):
    """A base over the notes of any of `tags` (`vault/<tag>`)."""
    tags = (tags,) if isinstance(tags, str) else tags
    return (f"filters:\n  {'and' if len(tags) == 1 else 'or'}:\n"
            + "".join(f"    - file.hasTag(\"{TAG}{t}\")\n" for t in tags) + "views:\n" + "".join(views))


def view(name, order, group=None, sort=None, flt=(), any_of=False):
    """order: the columns, `note.` added to a property; sort: (property, direction) or a list, the first the strongest;
    any_of: the filters joined by `or`."""
    col = lambda c: c if "." in c else f"note.{c}"
    v = f"  - type: table\n    name: {name}\n"
    if group:
        v += f"    groupBy:\n      property: {col(group)}\n      direction: ASC\n"
    if flt:
        v += f"    filters:\n      {'or' if any_of else 'and'}:\n" + "".join(
            f"        - '{f}'\n" for f in ([flt] if isinstance(flt, str) else flt))
    v += "    order:\n" + "".join(f"      - {col(c)}\n" for c in order.split(", "))
    if sort:
        v += "    sort:\n" + "".join(f"      - property: {col(p)}\n        direction: {d}\n" for p, d in (
            [sort] if isinstance(sort[0], str) else sort))
    return v


def folder_base(folder, views):
    """A base over one folder's notes (the logs': `vault_logs.py` tags none)."""
    out = [f'filters:\n  and:\n    - file.inFolder("{folder}")\nviews:\n']
    for name, order, group, sort, flt in views:
        g, _, way = (group or "").partition(" ")
        v = view(name, order, g or None, sort and (sort, "DESC"), flt)
        out.append(v.replace("direction: ASC\n", f"direction: {way}\n", 1) if way else v)
    return "".join(out)


def bases(s):
    left = ['note.status != "Merged"', f'file.hasTag("{TAG}batch")']       # a preview-only note is no open batch
    s.put("Batches.base", base(("batch", "preview"), views=(
        view("Next up", "order, file.name, title, status, feature, try, waits_on", sort=("order", "ASC"), flt=left),
        view("By status", "file.name, title, waits_on, merged", "status"),
        view(MERGED_VIEW, "where, merged, version, name, what, try, theme, sha", sort=[("where", "DESC"), ("merged", "DESC")],
             flt=['note.status == "Merged"', "note.preview == true"], any_of=True),
        view("By feature", "feature_no, file.name, title, status, lands, waits_on", "feature", sort=("order", "ASC"),
             flt=left + ["note.feature_no > 0"]))))
    s.put("Features.base", base("feature", (view("Next up", "no, name, left, state, lands, try", sort=("no", "ASC"),
                                                 flt="note.open == true"),
                                            view("All", "no, name, batches, left, state, lands", sort=("no", "ASC")))))
    s.put("Decisions.base", base("decision", (view("By area", "number, short, reading, replaced_by, why, where", "area"),
                                              view("Not confirmed", "number, short, area", flt="note.reading == true"))))
    s.put("Questions.base", base("question", (view("By kind", "file.name, who, by, batch, area, date", "kind"),
                                              view("For the owner", "file.name, kind, by, batch, date",
                                                   flt="note.for_owner == true"),
                                              view("Newest", "date, kind, file.name, by, batch", sort=("date", "DESC")))))
    s.put("Merges.base", base("merge", (view("Newest", "date, batch, sha, up", sort=("date", "DESC")),)))
    s.put("Logs.base", folder_base("log", LOG_VIEWS))


def hub(s):
    """Now on top, then Next up beside the merged batches; every other view one press away, the logs listed."""
    n = {k: sum(1 for r in s.out if r.startswith(k + "/")) for k in ("batches", "features", "decisions", "questions", "merges")}
    body = ["# The docs", "", f"> [!info] rev {s.rev} · built {s.built} · read-only, from the repo's docs · "
            + " · ".join(f"{v} {k}" for k, v in n.items()), "",
            "Every view: " + " · ".join(f"[[{b}.base]]" for b in BASES) + f" · [[{DOCS}]] · [[{GRAPH}]]", "",
            "![[Now]]", "",
            "> [!vault-cols] Next up, merged and on a preview env",
            "> > [!tip] Next up: the open batches, in build order", "> > ![[Batches.base#Next up]]", ">",
            f"> > [!success] {MERGED_VIEW}, a preview env first, then the newest", f"> > ![[Batches.base#{MERGED_VIEW}]]"]
    if s.log_count:
        body += ["", f"## Logs ({len(s.log_count)})", ""] + [f"- [[log/{k}]] ({c} events)" for k, c in s.log_count.items()]
    s.note(HUB, {"tags": [TAG + "hub"], "cssclasses": ["vault-hub"]}, "\n".join(body), "tools/vault/vault_views.py",
           repr(s.log_count))


def docs_note(s):
    s.note(f"{DOCS}.md", {"tags": [TAG + "docs"]}, "\n".join([f"# {DOCS}", ""] + [f"- [[{d[:-3]}]]" for d in s.docs]),
           "tools/vault/vault_views.py", repr(s.docs))


def graph_note(s):
    """`Graph.md`: what the graph should show and its colour groups, to paste into Settings → Graph."""
    rows = [f"| {i} | {c} | {what} | `{q}` |" for i, (q, c, what) in enumerate(GRAPH_KEY, 1)]
    body = [f"# {GRAPH}", "",
            "Open it with **Ctrl+G** (Cmd+G on a Mac). Show the main concepts only: the open features and batches and "
            "the code areas. Done batches, merges, questions, single decisions, reports and the logs grow with every "
            "merge: they are rows of the bases ([[Batches.base]], [[Merges.base]], [[Questions.base]], "
            "[[Decisions.base]], [[Logs.base]]).", "",
            f"**Filter** (the graph's search box): `{GRAPH_SEARCH}`", "",
            "## Colours", "", "Settings → Graph → Groups, in this order: the first match wins, so a batch's state "
            "colours it before its kind.", "",
            "| # | Colour | Shows | Query |", "|---|---|---|---|", *rows, "", *UNDO]
    s.note(f"{GRAPH}.md", {"tags": [TAG + "graph"]}, "\n".join(body), "tools/vault/vault_views.py",
           repr((GRAPH_SEARCH, GRAPH_KEY, UNDO)))


def build_views(s):
    bases(s)
    docs_note(s)
    graph_note(s)
    hub(s)


def types(vault):
    """`.obsidian/types.json`: each date key a `datetime` property once (when missing, or `date` from an older build),
    the keys done kept in `.vaultify/types-done.json`; a type you set later stays yours. True when it wrote."""
    rec, tp = vault / ".vaultify" / "types-done.json", vault / ".obsidian" / "types.json"
    done = json.loads(rec.read_bytes().decode("utf-8")) if rec.is_file() else []
    todo = [k for k in DATE_KEYS if k not in done]
    if not todo:
        return False
    try:
        cur = json.loads(tp.read_bytes().decode("utf-8")) if tp.is_file() else {}
    except ValueError:
        return False                                # not ours to repair
    t = cur.setdefault("types", {}) if isinstance(cur, dict) else None
    if not isinstance(t, dict):
        return False
    up = [k for k in todo if t.get(k) in (None, "date")]
    for k in up:
        t[k] = "datetime"
    if up:
        tp.parent.mkdir(parents=True, exist_ok=True)
        tp.write_bytes((json.dumps(cur, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    rec.parent.mkdir(parents=True, exist_ok=True)
    rec.write_bytes((json.dumps(done + todo) + "\n").encode("utf-8"))
    return bool(up)
