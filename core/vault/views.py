"""What stands above the notes: the tables (`*.base`, Obsidian 1.9 and newer), the hub, the list of docs, the key of the graph;
and the few settings of Obsidian that make them readable, each written once and only while the vault is closed there."""
import json

from vault import app
from vault.keep import save
from vault.notes import DATE_KEYS
from vault.text import safe

MERGED = "Merged + preview"                 # what is on `main` and what a preview runs, the preview first
SHOWN = 5
GRAPH = (                                   # the graph's colours, the first that fits wins: (query, colour, what it shows)
    ('["status":"3 Planned, can start"]', "green", "a batch that can start now"),
    ('["status":"2 Planned, waits"] OR ["status":"1 Needs planning"] OR ["status":Parked]', "grey", "a batch that waits, needs planning or is parked"),
    ("path:features", "gold", "an open feature"),
    ("path:batches", "blue", "any other open batch"),
    ('path:docs/architecture OR path:"docs/ARCHITECTURE.md"', "purple", "a code area"),
    ('path:docs/DESIGN OR path:"docs/DECISIONS"', "teal", "a design part or an area of decisions"),
)
SEARCH = ('(path:features OR path:batches OR path:docs/architecture OR path:"docs/ARCHITECTURE.md"'
          ' OR path:docs/DESIGN OR path:"docs/DECISIONS") -["status":Merged] -["open":false]')
WIDE = """/* Notes 30% wider than Obsidian's 700px, tables as wide as the note. Change the number and save: it holds at once.
   "Readable line length" must stay on (Settings -> Editor). */
body { --file-line-width: 910px; }
.markdown-rendered table, .markdown-source-view.mod-cm6 .cm-table-widget table { width: 100%; }

/* The hub: wider, "Next up" beside what is merged; under 1000px one below the other. */
.vault-hub { --file-line-width: 1500px; }
.vault-hub .callout[data-callout="vault-cols"] { background: none; border: none; padding: 0; box-shadow: none; }
.vault-hub .callout[data-callout="vault-cols"] > .callout-title { display: none; }
.vault-hub .callout[data-callout="vault-cols"] > .callout-content {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(480px, 1fr)); gap: 1em; align-items: start;
}
.vault-hub .callout[data-callout="vault-cols"] > .callout-content > .callout { margin: 0; min-width: 0; overflow-x: auto; }
"""


def table(where, *views):
    return f"filters:\n  {where[0]}:\n" + "".join(f"    - {x}\n" for x in where[1:]) + "views:\n" + "".join(views)


def view(name, columns, group=None, sort=(), only=(), any_of=False, way="ASC", kind="table"):
    """columns: names of properties, or `file.name`; sort: (property, direction), the strongest first."""
    def col(c):
        return c if "." in c else f"note.{c}"
    out = f"  - type: {kind}\n    name: {name}\n"
    if group:
        out += f"    groupBy:\n      property: {col(group)}\n      direction: {way}\n"
    if only:
        out += f"    filters:\n      {'or' if any_of else 'and'}:\n" + "".join(f"        - '{x}'\n" for x in only)
    out += "    order:\n" + "".join(f"      - {col(c)}\n" for c in columns.split(", "))
    if sort:
        out += "    sort:\n" + "".join(f"      - property: {col(p)}\n        direction: {d}\n" for p, d in sort)
    return out


def build(b, style):
    """The tables, `Docs`, `Graph` and the hub of Build `b`, at the places that `style` names."""
    folder, name = style["views"], style["hub"]

    def has(*kinds):
        return ("and" if len(kinds) == 1 else "or", *(f'file.hasTag("{b.tag}{k}")' for k in kinds))
    left = ['note.status != "Merged"', f'file.hasTag("{b.tag}batch")']
    tables = {
        # the board groups by a formula: Obsidian then lets nobody drag a card, which would write a status that the docs do not have
        "Batches": "formulas:\n  label: status\n" + table(has("batch", "preview"),
            view("Board", "file.name, title, feature, waits_on, lands", "formula.label", only=left, kind="kanban"),
            view("Next up", "order, file.name, title, status, feature, lands, waits_on, try", sort=[("order", "ASC")], only=left),
            view("By landing day", "lands, file.name, title, status, waits_on", "lands", [("order", "ASC")], left),
            view("By status", "file.name, title, waits_on, merged", "status"),
            view(MERGED, "where, merged, version, name, what, try, theme, sha", sort=[("where", "DESC"), ("merged", "DESC")],
                 only=['note.status == "Merged"', "note.preview == true"], any_of=True),
            view("By feature", "feature_no, file.name, title, status, lands, waits_on", "feature", [("order", "ASC")], left + ["note.feature_no > 0"])),
        "Features": table(has("feature"),
            view("Next up", "no, name, left, state, lands, try", sort=[("no", "ASC")], only=["note.open == true"]),
            view("All", "no, name, batches, left, state, lands", sort=[("no", "ASC")])),
        "Decisions": table(has("decision"),
            view("By area", "number, short, reading, replaced_by, binds, why, where", "area"),
            view("Not confirmed", "number, short, area, binds", only=["note.reading == true"])),
        "Questions": table(has("question"),
            view("By kind", "file.name, who, by, batch, area, date", "kind"),
            view("For the owner", "file.name, kind, by, batch, date", only=["note.for_owner == true"]),
            view("Newest", "date, kind, file.name, by, batch", sort=[("date", "DESC")])),
        "Merges": table(has("merge"), view("Newest", "date, batch, sha, up", sort=[("date", "DESC")]))}
    if b.log_count:
        event, new = 'file.folder != "log"', [("date", "DESC")]
        tables["Logs"] = table(("and", 'file.inFolder("log")'),
            view("Newest", "date, type, log, file.name", sort=new, only=[event]), view("By type", "date, log, file.name", "type", new, [event]),
            view("By day", "date, type, log, file.name", "day", new, [event], way="DESC"),
            *(view(f"{title} by test", "date, part, machine, sha", "test", new, [event, f'note.type == "{kind}"'])
              for title, kind in (("Reds", "red"), ("Flaky", "flaky"))))
    for title, text in tables.items():
        b.put(f"{folder}{title}.base", text)
    b.note(f"{folder}Docs.md", {"tags": [b.tag + "docs"]}, "\n".join(["# Docs", ""] + [f"- [[{d[:-3]}]]" for d in b.docs]), "docs/", repr(b.docs))
    b.note(f"{folder}Graph.md", {"tags": [b.tag + "graph"]}, _graph(), "docs/", SEARCH + repr(GRAPH))
    count = " · ".join(f"{sum(r.startswith(k + '/') for r in b.out)} {k}" for k in ("batches", "features", "decisions", "questions", "merges"))
    cols = b.tag.rstrip("/")
    body = [f"# {name[:-3]}", "", f"> [!info] rev {b.rev} · built {b.built} · made from the project's docs · {count}", "",
            "Every view: " + " · ".join(f"[[{t}.base]]" for t in tables) + " · [[Docs]] · [[Graph]]", "", "![[Now]]", "",
            f"> [!{cols}-cols] Next up, merged and on a preview", "> > [!tip] Next up: the open batches, in build order", "> > ![[Batches.base#Next up]]", ">",
            f"> > [!success] {MERGED}, a preview first, then the newest", f"> > ![[Batches.base#{MERGED}]]"]
    if b.log_count:
        body += ["", f"## Logs ({len(b.log_count)})", "", *(f"- [[log/{k}]] ({n} events)" for k, n in b.log_count.items())]
    b.note(name, {"tags": [b.tag + "hub"], "cssclasses": [f"{cols}-hub"]}, "\n".join(body), "docs/", repr(b.log_count))


def warned(hub, conflicts, misses):
    """The hub with a line on top when a note or a row of the docs needs somebody."""
    said = []
    if conflicts:
        names = ", ".join(f"[[{r.removesuffix('.md')}]]" for r in sorted(conflicts)[:SHOWN]) + (" and more" if len(conflicts) > SHOWN else "")
        what = "1 note with words of yours waits" if len(conflicts) == 1 else f"{len(conflicts)} notes with words of yours wait"
        said.append(f"{what} for you: {names}. "
                    "`kit vault status` says what to do")
    if misses:
        said.append(f"{len(misses)} row{'s' * (len(misses) > 1)} of the docs cannot be read: `kit vault status` names them")
    return hub.replace(b"> [!info] rev ", "".join(f"> [!warning] {x}\n\n" for x in said).encode("utf-8") + b"> [!info] rev ", 1)


def _graph():
    return "\n".join([
        "# Graph", "", "Open it with **Ctrl+G** (Cmd+G on macOS). Show the main things only: open features and batches, the code areas, the design "
        "and the areas of decisions. Done batches, merges, questions, single decisions and reports grow with every merge: they are rows of the tables.", "",
        f"**Filter** (the graph's search box): `{SEARCH}`", "", "## Colours", "",
        "Settings → Graph → Groups, in this order: the first that fits wins.", "", "| # | Colour | Shows | Query |", "|---|---|---|---|",
        *(f"| {i} | {colour} | {what} | `{query}` |" for i, (query, colour, what) in enumerate(GRAPH, 1)), "",
        "## Take back what Obsidian wrote over a build", "",
        "1. The vault has a history of its own: each build keeps `edits <time>` (what you and Obsidian changed) and then `build <rev>`.",
        "2. Restore a file: `git -C <vault> restore <file>`, or the Source Control view of the plugin Obsidian Git.",
        "3. Then **Ctrl+P → Reload app without saving**: the app still holds the old copy and writes it back when it closes."])


def style(vault, name, old):
    """Where hub and tables stand and how the tags begin. A vault that an earlier tool built keeps its places and its tags:
    the owner's own tables ask for them. `old`: its notes, from the list of the last build."""
    hub = safe(name)
    out = {"tag": "vault", "views": "views/", "hub": hub + " hub" * (hub.lower() == "agents") + ".md"}    # `AGENTS.md` is a note already
    for rel in old:
        if rel.endswith("Batches.base"):
            out["views"] = rel[:-len("Batches.base")]
        elif "/" not in rel and rel.endswith(".md"):
            for at in (vault / ".vaultify/base" / rel, vault / rel):
                text = at.read_text(encoding="utf-8", errors="replace")[:600] if at.is_file() else ""
                if '/hub"' in text:
                    out.update({"hub": rel} if rel.lower() != "agents.md" else {}, tag=text.split('/hub"')[0].rsplit('"', 1)[1])
                    break
    return out


def settings(vault):
    """The date properties as dates and the wide notes, once each; what the owner turns off stays off. Obsidian keeps its
    settings in memory and writes them back when it closes, so while it has the vault open this waits. True: it waits."""
    done_at, obs = vault / ".vaultify/types-done.json", vault / ".obsidian"
    done = _json(done_at, [])
    keys, css = [k for k in DATE_KEYS if k not in done], obs / "snippets/wide-notes.css"
    if not keys and css.is_file():
        return False
    if app.is_open(vault):
        return True
    types = _json(obs / "types.json", {})
    if keys and isinstance(types, dict) and isinstance(types.setdefault("types", {}), dict):
        types["types"].update({k: "datetime" for k in keys if types["types"].get(k) in (None, "date")})
        _put(obs / "types.json", types)
        _put(done_at, done + keys)
    look = _json(obs / "appearance.json", {})
    if not css.is_file() and isinstance(look, dict) and isinstance(look.setdefault("enabledCssSnippets", []), list):
        save(css, WIDE.encode("utf-8"))
        look["enabledCssSnippets"].append("wide-notes")
        _put(obs / "appearance.json", look)
    return False


def _json(path, none):
    """None: a file that is there and cannot be read is not ours to repair."""
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else none
    except ValueError:
        return None if none == {} else none


def _put(path, what):
    save(path, (json.dumps(what, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
