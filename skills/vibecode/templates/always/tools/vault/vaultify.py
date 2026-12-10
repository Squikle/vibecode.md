#!/usr/bin/env python3
"""The docs of a git revision -> an Obsidian vault (any version; plain Markdown and frontmatter). Zero LLM, stdlib only.

python3 -I -X utf8 tools/vault/vaultify.py [--rev main] [--vault <dir>] [--repo <dir>] [--if-changed] [--src <dir>]
python3 -I -X utf8 tools/vault/vaultify.py [--vault <dir>] --resolve <path>   (a conflict you merged by hand, taken back)

Reads only git (`git archive <rev> docs AGENTS.md`); `--src <dir>` reads a plain folder instead (tests). Writes only under
the vault (default `<main tree>/.work/vault`, git-ignored) and `vault-alert.json` next to it. The notes (`vault_build.py`):
`docs/**` mirrored (a doc over 50 KB split by its `## ` headings), one note per batch (`batches/`, its spec in it; its
cause, areas, files and report part: `vault_props.py`), feature (`features/`), decision (`decisions/`), question and
known red (`questions/`) and merge (`merges/`). The views (`vault_views.py`): the bases (`Batches.base`, `Features.base`,
`Decisions.base`, `Questions.base`, `Merges.base`, `Logs.base`), the hub `index.md`, `Docs.md` and `Graph.md`. Then
`live/Now.md` once as a stub (`vault_now.py` writes it; never in the manifest, never deleted), the `.obsidian` settings
once (`vault_app.settings`: the date keys' types, the width snippet; then it reloads an Obsidian open on the vault
without saving), and `.vaultify/manifest.json` (path -> hash of what it last wrote or merged), `base/` and `conflicts/`
(vault_merge.py) and `build.json` (the rev and the hash of this folder's scripts: `--if-changed` exits at once when both
match). A file is rewritten only when its bytes change (the `rev:` line and the hub's build time aside); one you edited
since gets the new docs by a 3-way merge, or is a conflict: left as it is, parked, counted, shown at the hub's top and
in the alert. Parsed shapes (`vault_parse.py`, read by their table headers): this kit's tables of BACKLOG, DECISIONS and
QUESTIONS and an older project's (BACKLOG of 6 columns, DECISIONS `Binds`, QUESTIONS in three sections, ROADMAP's plain
view), MERGES' `### date time · batch · sha` entries, and `docs/specs/**/<id>.md`. A row of a parsed doc that fits no
shape is a miss (`miss:` lines on stderr): the librarian fixes the row or this script. A wikilink that names nothing is
`dangling` (`vault_links.py`; `dangling:` lines, never the exit code). Prints one JSON line (`written`, `merged`,
`conflicts`, `deleted`, `misses`, `dangling`, ...); exit 1 when misses or conflicts > 0, 2 on bad arguments.
`tools/ci/gate.py ship` and `tools/vault/hook.py` run it. A project's `vault_items.py` (docs as item files) and
`vault_preview.py` (`--preview`: what a preview env runs) are used when they sit next to it; this kit ships neither.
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
import vault_views  # noqa: E402
from vault_build import Build  # noqa: E402
from vault_logs import LOCAL_LOGS, LOG_KEEP, log_files, notes as log_notes, parse_log, slug  # noqa: E402,F401
from vault_merge import NO_WINDOW, Sync, alert, alert_path, callout, h12, resolve as take_back, stable   # noqa: E402,F401
from vault_source import default_rev, git, history, main_tree, source_tree  # noqa: E402,F401
try:                                           # a project's preview env (what it runs, by branch): not in this kit
    import vault_preview  # noqa: E402
except ImportError:
    vault_preview = None

APP_OPEN = None    # a test hook: (vault) -> bool, in place of vault_app.open_here
HUB, NOW = vault_views.HUB, "live/Now.md"     # live/: rewritten every few minutes, git-ignored
NOW_STUB = ('---\ntags:\n  - "vault/now"\n---\n# Now\n\nThe coordinator\'s jobs show here once '
            '`tools/vault/vault_now.py` has run (`tools/vault/README.md`).\n')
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
    ap.add_argument("--preview", help="a preview env's state.json (needs tools/vault/vault_preview.py; default: the main "
                    "tree's .work/preview/state.json; none with --src)")
    ap.add_argument("--resolve", metavar="PATH", help="a conflict merged by hand: take the file back (`.vaultify/conflicts/`)")
    ap.add_argument("--git", choices=("auto", "on", "off"), default="auto",
                    help="commits in the vault's own repo, vault_git.py (auto: on, off with --src)")
    ap.add_argument("--mesh", choices=("auto", "on", "off"), default="auto",
                    help="the knowledge map's notes in <vault>/mesh/, `kmap.py export --rev` (auto: on, off with --src)")
    a = ap.parse_args(argv)  # an unknown argument exits 2
    for p in a.logs or ():
        if not Path(p).exists():
            ap.error(f"--logs {p}: no such file or folder")
    if a.preview and vault_preview is None:
        ap.error("--preview needs tools/vault/vault_preview.py next to this script: copy it from the project that has one")
    t0 = time.perf_counter()
    tool = tool_hash()
    if a.resolve:
        code, res = take_back(vault_dir(a), a.resolve)
        print(json.dumps(res))
        return code
    rev, vault = short_rev(a), vault_dir(a)
    home = Path(a.src) if a.src else main_tree(a.repo)
    local = [Path(p) for p in a.logs] if a.logs else [] if a.src else [home / p for p in LOCAL_LOGS if (home / p).exists()]
    files = [p for g in local for _, p in log_files(g)]
    logs = h12(b"".join(p.as_posix().encode("utf-8") + b"\0" + p.read_bytes() for p in files)) if files else ""
    at = a.preview or (None if a.src or vault_preview is None else vault_preview.state_path(home / ".work"))
    pv = vault_preview.read(at) if at else {}
    pkey = vault_preview.key(pv) if pv else None
    state = vault / ".vaultify" / "build.json"
    if a.if_changed and not a.src and state.is_file():
        last = json.loads(state.read_text(encoding="utf-8"))
        if (last.get("rev"), last.get("tool"), last.get("logs", ""), last.get("preview")) == (rev, tool, logs, pkey):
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
        b = Build(root, rev, {} if a.src else history(a.repo, rev), time.strftime("%Y-%m-%d %H:%M"), pv, local, home)
        lost = b.run(vault_views.build_views)
    sync, tidied, added, owed = write(vault, b, a.src)
    if not (vault / NOW).exists():
        (vault / NOW).parent.mkdir(parents=True, exist_ok=True)
        (vault / NOW).write_text(NOW_STUB, encoding="utf-8")
    state.write_text(json.dumps({"rev": rev, "tool": tool, "logs": logs, **({"preview": pkey} if pkey else {})}) + "\n",
                     encoding="utf-8")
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
                      "settings_added": len(added), "reload": owed, "batches": len(b.batches),
                      "dates_timed": b.timed, "dates_day_only": b.day_only, "preview": len(pv),
                      "log_events": sum(b.log_count.values()), "log_misses": len(b.log_miss),
                      **({"git": snaps} if use_git else {}), **({"mesh": meshed} if meshed else {})}))
    return 1 if b.miss or sync.conflicts else 0

def short_rev(a) -> str:
    if a.src:
        return "src"
    r = git(a.repo, "rev-parse", "--short=8", "--verify", (a.rev or default_rev(a.repo)) + "^{commit}")
    if r.returncode:
        raise SystemExit("git rev-parse failed: " + r.stderr.decode("utf-8", "replace").strip())
    return r.stdout.decode().strip()


def write(vault, b, src):
    """The built notes into the vault (`Sync`), the `.obsidian` settings first: the hub, written last, carries the
    warning of this build's conflicts and misses and of a reload owed. Returns (sync, tidied, settings added, owed)."""
    sync = Sync(vault)
    tidied = tidy(vault)
    added = vault_app.settings(vault)
    vault_app.changed(vault, [f".obsidian/{x}" for x in added])
    owed = vault_app.plan(vault, APP_OPEN or ((lambda v: False) if src else None))
    for rel, data in b.out.items():
        if rel != HUB:
            sync.put(rel, data)
    warn = callout(sorted({*sync.conflicts, *sync.vanished(b.out)}), b.miss, vault).encode("utf-8")
    warn += vault_app.note(vault).encode("utf-8") if owed.startswith("manual") else b""
    sync.put(HUB, b.out[HUB].replace(b"\n\n", b"\n\n" + warn + b"\n", 1) if warn else b.out[HUB])
    sync.finish(b.out)                                      # names this build's
    return sync, tidied, added, owed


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
