#!/usr/bin/env python3
"""The docs of a git revision -> an Obsidian vault (any version; plain Markdown and frontmatter). Zero LLM, stdlib only.

python3 -I -X utf8 tools/vault/vaultify.py [--rev main] [--vault <dir>] [--repo <dir>] [--if-changed] [--src <dir>]
python3 -I -X utf8 tools/vault/vaultify.py [--vault <dir>] --resolve <path>   (a conflict you merged by hand, taken back)

Reads only git (`git archive <rev> docs AGENTS.md`); `--src <dir>` reads a plain folder instead (tests). Writes only under
the vault (default `<main tree>/.work/vault`, git-ignored) and `vault-alert.json` next to it: `docs/**` mirrored, one note
per batch (`batches/`; its cause, areas, files and report part: `vault_props.py`), decision (`decisions/`), open
question and known red (`questions/`) and merge (`merges/`), the hub `index.md`, `live/Now.md` once as a stub
(`vault_now.py` writes it; never in the manifest, never deleted), `.obsidian/snippets/wide-notes.css` once
(`vault_app.py`, which then reloads an Obsidian open on the vault without saving), and `.vaultify/manifest.json` (path
-> hash of what it last wrote or merged), `base/` and `conflicts/` (vault_merge.py) and `build.json` (the rev and the hash of this folder's scripts: `--if-changed` exits at once when both match). A file is
rewritten only when its bytes change (the `rev:` line and the hub's build time aside); one you edited since gets the new
docs by a 3-way merge, or is a conflict: left as it is, parked, counted, shown at the hub's top and in the alert.
Parsed shapes are the template's: the tables of BACKLOG, DECISIONS and QUESTIONS, MERGES' `### date · batch · sha`
entries, and `docs/specs/**/<id>.md`. A row of a parsed doc that fits no shape is a miss (`miss:` lines on stderr):
the librarian fixes the row or this script. A wikilink that names nothing is `dangling` (`vault_links.py`; `dangling:`
lines, never the exit code). Prints one JSON line (`written`, `merged`, `conflicts`, `deleted`, `misses`, `dangling`,
...); exit 1 when misses or conflicts > 0, 2 on bad arguments. `tools/ci/gate.py ship` and `tools/vault/hook.py` run it.
Logs (`--logs <file or folder>`, repeatable): one line per event, `- YYYY-MM-DD [hh:mm] [TYPE] text key=value`, each a
note under `log/<log>/` with its fields as properties (README "Logs"). The committed ones, `docs/log/**/*.md`, are read
from git like every doc (a bad line is a miss); the local ones default to the main tree's `.work/coordinator-log.md` and
`.work/log/` (not with `--src`; a bad line there is a `log_misses` count, never the exit code).
Then `mesh/`, the knowledge map of the same rev (`mesh`: `tools/kmap/kmap.py export --rev`, every note regenerated;
`--mesh`; the JSON line's `mesh` says what it wrote and its seconds, or one word on an error).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))              # `python3 -I` leaves the script's folder off sys.path
import vault_git  # noqa: E402
import vault_app  # noqa: E402
import vault_links  # noqa: E402
import vault_props as vq  # noqa: E402
from vault_logs import LOCAL_LOGS, LOG_KEEP, log_files, notes as log_notes, parse_log, slug  # noqa: E402,F401
from vault_merge import NO_WINDOW, Sync, alert, alert_path, callout, h12, resolve as take_back, stable   # noqa: E402,F401
from vault_source import default_rev, git, lands, main_tree, source_tree  # noqa: E402,F401

APP_OPEN = None    # a test hook: (vault) -> bool, in place of vault_app.open_here
HUB, NOW = "index.md", "live/Now.md"     # live/: rewritten every few minutes, git-ignored
NOW_STUB = ('---\ntags:\n  - "vault/now"\n---\n# Now\n\nThe coordinator\'s jobs show here once '
            '`tools/vault/vault_now.py` has run (`tools/vault/README.md`).\n')
TABLES = {  # doc -> (the header's first cells, the note folder) for each table it holds
    "docs/BACKLOG.md": [(("#", "Batch"), "batches")],
    "docs/DECISIONS.md": [(("#", "Decision"), "decisions")],
    "docs/QUESTIONS.md": [(("Question",), "questions"), (("Test",), "questions")],
}
MERGE = re.compile(r"^### (\d{4}-\d\d-\d\d(?:[ T]\d\d:\d\d)?) \S (.+?) \S ([0-9a-f]{7,40})\s*$")
ID = re.compile(r"`([\w.-]+)`")
VIEWS = {  # Bases (Obsidian 1.9+, a core plugin): file -> (folder, [(name, columns, group, sort, filters)])
    "Batches.base": ("batches", [
        ("Open", "file.name, note.title, note.status, note.waits_on", None, None, ['note.status != "merged"']),
        ("By status", "file.name, note.title, note.waits_on, note.merged", "note.status", None, []),
        ("Merged", "note.merged, file.name, note.title, note.sha", None, "note.merged", ['note.status == "merged"'])]),
    "Merges.base": ("merges", [("Newest", "note.date, file.name, note.sha", None, "note.date", [])]),
    "Decisions.base": ("decisions", [("All", "note.number, file.name", None, None, [])]),
    "Questions.base": ("questions", [("By kind", "file.name, note.source", "note.kind", None, [])]),
    "Logs.base": ("log", [  # the events; a log's index note (`log/<name>.md`) sits one folder up
        ("Newest", "note.date, note.type, note.log, file.name", None, "note.date", ['file.folder != "log"']),
        ("By type", "note.date, note.log, file.name", "note.type", "note.date", ['file.folder != "log"']),
        ("By day", "note.date, note.type, note.log, file.name", "note.day DESC", "note.date", ['file.folder != "log"']),
        ("Reds by test", "note.date, note.part, note.machine, note.sha", "note.test", "note.date",
         ['file.folder != "log"', 'note.type == "red"']),
        ("Flaky by test", "note.date, note.part, note.machine, note.sha", "note.test", "note.date",
         ['file.folder != "log"', 'note.type == "flaky"'])]),
}


KMAP = HERE.parent / "kmap" / "kmap.py"
MESH_TIMEOUT = 30   # `kmap export --rev` took 2.4-2.9 s cold, the slowest cold map build seen 7 s


def mesh(repo, rev, vault):
    """`tools/kmap/kmap.py export --rev` into <vault>/mesh/: the knowledge map of the same rev, every note regenerated,
    one whose node is gone deleted. The `GIT_*` variables a hook sets are dropped; "no kmap" with no `tools/kmap/`."""
    if not KMAP.is_file():
        return "no kmap"
    t0 = time.perf_counter()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_") or k.upper() == "GIT_CEILING_DIRECTORIES"}
    try:
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(KMAP), "--root", str(repo), "export", "--vault",
                            str(vault), "--rev", rev], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=env, timeout=MESH_TIMEOUT, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as e:
        return f"error: {type(e).__name__}"
    got = re.search(r"export: (\d+) notes written, (\d+) unchanged, (\d+) deleted", r.stdout)
    if r.returncode or not got:
        return "error: " + ((r.stderr.strip().splitlines() or [f"exit {r.returncode}"])[-1])[:160]
    return {"written": int(got[1]), "same": int(got[2]), "deleted": int(got[3]),
            "seconds": round(time.perf_counter() - t0, 2)}


def tool_hash() -> str:
    return h12(b"".join(p.name.encode() + p.read_bytes() for p in sorted(HERE.glob("*.py"))))


def note(meta: dict, body: str) -> bytes:
    lines = ["---"] + [f"{k}: {json.dumps(v, ensure_ascii=False)}" if not isinstance(v, str) or k != "rev" else f"rev: {v}"
                       for k, v in meta.items() if v not in (None, "")] + ["---", ""]
    return ("\n".join(lines) + body.rstrip() + "\n").encode("utf-8")


def cells(line: str) -> list:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def tables(text: str):
    """Each Markdown table: (header cells, [(line number, row cells)])."""
    lines, i = text.splitlines(), 0
    while i < len(lines) - 1:
        if lines[i].lstrip().startswith("|") and re.fullmatch(r"\s*\|[\s:|-]+\|\s*", lines[i + 1]):
            head, rows, i = cells(lines[i]), [], i + 2
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append((i + 1, cells(lines[i])))
                i += 1
            yield head, rows
        else:
            i += 1


def base_file(folder: str, views) -> bytes:
    out = [f'filters:\n  and:\n    - file.inFolder("{folder}")\nviews:']
    for name, order, group, sort, flt in views:
        out.append(f"  - type: table\n    name: {name}")
        if group:
            prop, _, way = group.partition(" ")
            out.append(f"    groupBy:\n      property: {prop}\n      direction: {way or 'ASC'}")
        if flt:
            out.append("    filters:\n      and:\n" + "\n".join(f"        - '{f}'" for f in flt))
        out.append("    order:\n" + "\n".join(f"      - {c}" for c in order.split(", ")))
        if sort:
            out.append(f"    sort:\n      - property: {sort}\n        direction: DESC")
    return ("\n".join(out) + "\n").encode("utf-8")


class Build:
    def __init__(self, root: Path, rev: str, local=(), home=None, land=({}, {})):
        self.root, self.rev, self.out, self.miss, self.batches = root, rev, {}, [], {}
        self.land_at, self.landed, self.entries = *land, {}       # vault_source.lands; MERGES fields per id
        self.local, self.home, self.log_miss, self.log_count = list(local), home, [], {}

    def add(self, rel: str, meta: dict, body: str):
        self.out[rel] = note({**meta, "rev": self.rev}, body)

    def mirror(self):
        for p in sorted(self.root.rglob("*.md")):
            rel = p.relative_to(self.root).as_posix()
            text = p.read_text(encoding="utf-8", errors="replace")
            self.add(rel, {"source": rel, "source_hash": h12(text.encode("utf-8"))}, text)

    def batch(self, bid: str, **meta):
        self.batches.setdefault(bid, {"id": bid}).update({k: v for k, v in meta.items() if v})

    def rows(self):
        for doc, shapes in TABLES.items():
            p = self.root / doc
            if not p.is_file():
                continue
            for head, rows in tables(p.read_text(encoding="utf-8", errors="replace")):
                shape = next((f for first, f in shapes if tuple(head[:len(first)]) == first), None)
                if shape is None:
                    continue
                for n, row in rows:
                    where = f"{doc}:{n}"
                    if len(row) != len(head):
                        self.miss.append(f"{where}: {len(row)} cells, the header has {len(head)}")
                        continue
                    r = dict(zip(head, row))
                    if shape == "batches":
                        m = ID.search(r["Batch"])
                        if not m:
                            self.miss.append(f"{where}: no `id` in the Batch cell")
                            continue
                        self.batch(m[1], status=r.get("Status", "open"), title=ID.sub("", r["Batch"]).strip(),
                                   what=r.get("What"), waits_on=r.get("Waits on"), row=where)
                    elif shape == "decisions":
                        if not re.fullmatch(r"\d+|NEW", r["#"]):
                            self.miss.append(f"{where}: decision number {r['#']!r}")
                            continue
                        self.add(f"decisions/D{r['#']}.md", {"source": where, "number": r["#"]},
                                 f"# D{r['#']}: {r['Decision']}\n\n**Why:** {r.get('Why', '')}\n\n**Where:** {r.get('Where', '')}")
                    else:
                        key = head[0]
                        self.add(f"questions/{slug(r[key])}.md", {"source": where, "kind": key.lower()},
                                 f"# {r[key]}\n\n" + "\n".join(f"- **{k}:** {v}" for k, v in r.items() if k != key))

    def specs(self):
        for p in sorted((self.root / "docs/specs").rglob("*.md")) if (self.root / "docs/specs").is_dir() else []:
            if p.name.startswith("_"):
                continue
            rel = p.relative_to(self.root).as_posix()
            self.batch(p.stem, spec=rel[:-3], status="merged" if "/done/" in rel else None)

    def merges(self):
        p = self.root / "docs/MERGES.md"
        if not p.is_file():
            return
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        for i, ln in enumerate(lines):
            if not ln.startswith("### "):
                continue
            m = MERGE.match(ln)
            if not m:
                self.miss.append(f"docs/MERGES.md:{i + 1}: not `### date time · batch · sha`")
                continue
            when, batch, sha = m.groups()
            body = []
            for nxt in lines[i + 1:]:
                if nxt.startswith("#"):
                    break
                body.append(nxt)
            fields = dict(re.findall(r"^- \*\*(\w+):\*\* (.*)$", "\n".join(body), re.M))
            self.add(f"merges/{when[:10]}-{sha[:8]}.md", {"source": f"docs/MERGES.md:{i + 1}", "date": when, "sha": sha},
                     f"# {batch} ({sha[:8]})\n\n" + "\n".join(f"- **{k}:** {v}" for k, v in fields.items()))
            for bid in ID.findall(batch) or re.split(r",? and |, ", batch):
                self.batch(bid.strip(), merged=when, sha=sha[:8], status="merged")
                self.entries.setdefault(bid.strip(), {"From": fields.get("From"), "text": "\n".join(body)})

    def land_of(self, sha):
        """Its land on main: the MERGES entry's sha, else the newest first-parent commit whose subject names it."""
        return (self.land_at.get(sha[:8]) or next((v for k, v in self.land_at.items() if k.startswith(sha)), {})) if sha else {}

    def shown(self, p: Path) -> str:
        try:
            return p.resolve().relative_to(Path(self.home).resolve()).as_posix()
        except (TypeError, ValueError):
            return p.as_posix()

    def run(self):
        self.mirror(); self.rows(); self.specs(); self.merges(); log_notes(self)
        for view, (folder, views) in VIEWS.items():
            self.out[view] = base_file(folder, views)
        amap = vq.area_map({r: (self.root / r).read_text(encoding="utf-8", errors="replace") for r in self.out
                            if r == "docs/ARCHITECTURE.md" or r.startswith("docs/architecture/")})
        reports = {r: (self.root / r).read_text(encoding="utf-8", errors="replace") for r in self.out
                   if r.startswith("docs/reports/") and (self.root / r).is_file()}
        for bid, b in sorted(self.batches.items()):
            props, lines = vq.cheap(bid, self.entries.get(bid, {}), self.land_of(b.get("sha") or self.landed.get(bid)),
                                    set(self.batches), self.out, amap, reports)
            links = [f"- Spec: [[{b['spec']}]]" if b.get("spec") else "", f"- Merged: {b['merged']} ({b['sha']})"
                     if b.get("merged") else ""]
            self.add(f"batches/{bid}.md", {k: v for k, v in b.items() if k != "id"} | {"id": bid} | props,
                     f"# {bid}: {b.get('title', '')}\n\n{b.get('what', '')}\n\n" + "\n".join(x for x in links if x)
                     + "".join("\n\n" + x for x in lines))
        groups = {}
        for rel in self.out:
            if rel.endswith(".md"):
                groups.setdefault(rel.split("/")[0] if "/" in rel else "top", []).append(rel)
        hub = [f"# The docs at {self.rev}", "", f"Built {time.strftime('%Y-%m-%d %H:%M')}; misses {len(self.miss)}.", "",
               "Every view (Bases, Obsidian 1.9+): " + " · ".join(f"[[{v}]]" for v in VIEWS), "", "![[Now]]", ""]
        for g in ("batches", "merges", "decisions", "questions", "log", "docs", "top"):
            if g == "log" and self.log_count:
                hub += [f"## logs ({len(self.log_count)})", ""] + [f"- [[log/{n}]] ({c} events)" for n, c in self.log_count.items()] + [""]
            elif g in groups and g != "log":
                hub += [f"## {g} ({len(groups[g])})", ""] + [f"- [[{r[:-3]}]]" for r in sorted(groups[g])[:200]] + [""]
        self.out[HUB] = ("\n".join(hub) + "\n").encode("utf-8")


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Build the Obsidian vault of the docs (reads git only, writes only the vault).")
    ap.add_argument("--rev", help="git revision to build from (default: local main, else origin/main)")
    ap.add_argument("--vault", help="default: <main tree>/.work/vault")
    ap.add_argument("--repo", default=str(HERE.parents[1]))
    ap.add_argument("--if-changed", action="store_true")
    ap.add_argument("--src", help="test hook: a plain folder instead of git")
    ap.add_argument("--logs", action="append", metavar="PATH",
                    help="a local log file or folder (repeatable; replaces the default .work/coordinator-log.md, .work/log/)")
    ap.add_argument("--resolve", metavar="PATH", help="a conflict merged by hand: take the file back (`.vaultify/conflicts/`)")
    ap.add_argument("--git", choices=("auto", "on", "off"), default="auto",
                    help="commits in the vault's own repo, vault_git.py (auto: on, off with --src)")
    ap.add_argument("--mesh", choices=("auto", "on", "off"), default="auto",
                    help="the knowledge map's notes in <vault>/mesh/, `kmap.py export --rev` (auto: on, off with --src)")
    a = ap.parse_args(argv)  # an unknown argument exits 2
    for p in a.logs or ():
        if not Path(p).exists():
            ap.error(f"--logs {p}: no such file or folder")
    t0 = time.perf_counter()
    tool = tool_hash()
    if a.resolve:
        code, res = take_back(vault_dir(a), a.resolve)
        print(json.dumps(res))
        return code
    if a.src:
        rev = "src"
    else:
        r = git(a.repo, "rev-parse", "--short=8", "--verify", (a.rev or default_rev(a.repo)) + "^{commit}")
        if r.returncode:
            raise SystemExit("git rev-parse failed: " + r.stderr.decode("utf-8", "replace").strip())
        rev = r.stdout.decode().strip()
    vault = vault_dir(a)
    home = Path(a.src) if a.src else main_tree(a.repo)
    local = [Path(p) for p in a.logs] if a.logs else [] if a.src else [home / p for p in LOCAL_LOGS if (home / p).exists()]
    files = [p for g in local for _, p in log_files(g)]
    logs = h12(b"".join(p.as_posix().encode("utf-8") + b"\0" + p.read_bytes() for p in files)) if files else ""
    state = vault / ".vaultify" / "build.json"
    if a.if_changed and not a.src and state.is_file():
        last = json.loads(state.read_text(encoding="utf-8"))
        if last.get("rev") == rev and last.get("tool") == tool and last.get("logs", "") == logs:
            print(json.dumps({"rev": rev, "skipped": True, "written": 0, "misses": 0}))
            return 1 if alert_path(vault).is_file() else 0
    use_git = a.git == "on" or a.git == "auto" and not a.src
    snaps = [vault_git.edits(vault)] if use_git else []     # your edits and the app's flushes, before this build's
    if use_git:
        vault_git.begin(vault)                              # a crash from here on: the next snap says `build-partial`
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(a.src) if a.src else Path(tmp)
        if not a.src:
            source_tree(a.repo, rev, tmp)
        b = Build(root, rev, local, home, ({}, {}) if a.src else lands(a.repo, rev))
        b.run()
    lost = vault_links.dangling(b.out)
    sync = Sync(vault)
    tidied = tidy(vault)
    added = vault_app.settings(vault)                       # the .obsidian writes first: the hub says if a reload is owed
    vault_app.changed(vault, [f".obsidian/{x}" for x in added])
    owed = vault_app.plan(vault, APP_OPEN or ((lambda v: False) if a.src else None))
    for rel, data in b.out.items():
        if rel != HUB:
            sync.put(rel, data)
    warn = callout(sorted({*sync.conflicts, *sync.vanished(b.out)}), b.miss, vault).encode("utf-8")
    warn += vault_app.note(vault).encode("utf-8") if owed.startswith("manual") else b""
    sync.put(HUB, b.out[HUB].replace(b"\n\n", b"\n\n" + warn + b"\n", 1) if warn else b.out[HUB])   # last: its warning
    sync.finish(b.out)                                                                               # names this build's
    if not (vault / NOW).exists():
        (vault / NOW).parent.mkdir(parents=True, exist_ok=True)
        (vault / NOW).write_text(NOW_STUB, encoding="utf-8")
    state.write_text(json.dumps({"rev": rev, "tool": tool, "logs": logs}) + "\n", encoding="utf-8")
    alert(vault, rev, sync.conflicts, b.miss, sync.clashes)
    meshed = mesh(a.repo, rev, vault) if a.mesh == "on" or a.mesh == "auto" and not a.src else None
    if use_git:
        snaps.append(vault_git.done(vault, f"build {rev}"))
    if owed == "cli":                                       # after the last write: the app loads it all
        owed = vault_app.reload(vault)
        if owed != "reloaded":
            state.unlink(missing_ok=True)                   # not skipped next time: that hub says Ctrl+P
    for kind, items in (("miss", b.miss), ("dangling", lost), ("conflict", sync.conflicts), ("log-miss", b.log_miss),
                        ("tidy", tidied)):
        for x in items[:8]:
            print(f"{kind}: {x}", file=sys.stderr)
    print(json.dumps({"rev": rev, "skipped": False, "seconds": round(time.perf_counter() - t0, 2), "files": len(b.out),
                      "written": sync.written, "merged": sync.merged, "conflicts": len(sync.conflicts),
                      "deleted": sync.deleted, "moved": len(tidied), "misses": len(b.miss), "dangling": len(lost),
                      "settings_added": len(added), "reload": owed,
                      "batches": len(b.batches),
                      "log_events": sum(b.log_count.values()), "log_misses": len(b.log_miss),
                      **({"git": snaps} if use_git else {}), **({"mesh": meshed} if meshed else {})}))
    return 1 if b.miss or sync.conflicts else 0



def tidy(vault):
    """An older vault's root `Now.md` moves to `live/` (dropped when vault_now already wrote there and the old one is
    ours). Never touches a file it can't place. Returns what it did."""
    done, old, new = [], vault / "Now.md", vault / NOW
    if old.is_file():
        if not new.exists():
            new.parent.mkdir(parents=True, exist_ok=True)
            old.replace(new)
            done.append(f"Now.md -> {NOW}")
        elif b"vault/now" in old.read_bytes()[:200]:
            old.unlink()
            done.append("Now.md (stale copy) deleted")
    return done


def vault_dir(a) -> Path:
    if a.vault:
        return Path(a.vault).resolve()
    return main_tree(a.repo) / ".work" / "vault"


if __name__ == "__main__":
    sys.exit(main())
