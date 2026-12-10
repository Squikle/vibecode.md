"""Obsidian open on the vault while a build changes `.obsidian/*`: the app keeps its settings in memory and writes them
back when a tab closes or it quits, over the new file. So the build reloads it without saving (`app:reload`, "Reload app
without saving"), through the Obsidian CLI (1.12.7+ installer; on once in Settings -> General -> Command line interface,
then register: https://obsidian.md/help/cli), or the hub says to. UNVERIFIED: that `app:reload` is that command's ID (a
third-party list only; the official page names a plain `reload`, "Reload the app window", and doesn't say if it saves),
so `plan` asks `commands filter=app:reload` for it first: not listed -> the hub's line, as with the CLI off.
Stdlib only.

    python3 -I -X utf8 tools/vault/vault_app.py check [--vault DIR]   # "open" (exit 1) or "closed" (exit 0), the CLI

`settings(vault)`: the `.obsidian/*` files the build writes, once: the date keys as datetime properties in `types.json`
(`vault_views.types`), the width snippet `snippets/wide-notes.css` with the hub's columns (`vault-hub.css` beside an older
one without them), enabled in `appearance.json` in the run that creates it (one you turn off stays off; a snippet there
is never rewritten).
`changed(vault, rels)`: a writer records the `.obsidian/*` files it wrote in `.vaultify/reload.json`. A build: `plan`
before the hub (nothing recorded -> nothing; Obsidian not open on this vault -> the record goes, it reads the files when
it opens; open and the CLI answers -> `reload` after the last write: save the active note, reload, the record goes);
else the record stays and `note()` is the hub's line, until a build finds the app closed or the CLI on.
A no-save reload drops typing not yet autosaved (~2 s): `editor:save-file` first covers the active note only.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse, json, os, re, shutil, subprocess, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))                           # `python3 -I` leaves the script's folder off sys.path
from vault_merge import NO_WINDOW                           # noqa: E402
from vault_source import main_tree                          # noqa: E402

RECORD = Path(".vaultify") / "reload.json"
OFF = "not enabled"                  # the CLI's answer while its setting is off (Obsidian 1.15.1)
RELOAD = "app:reload"                # the command palette's "Reload app without saving"
SNIPPET = """/* The vault's width. Obsidian's default note width is 700px; 910px = +30%.
   To change it: edit the number below and save; Obsidian applies it at once.
   "Readable line length" must stay on (Settings -> Editor). */
body {
  --file-line-width: 910px;
}

/* Tables and embedded bases use the full note width. */
.markdown-rendered table,
.markdown-source-view.mod-cm6 .cm-table-widget table {
  width: 100%;
}
"""
HUB_CSS = """
/* The hub (index.md, cssclass vault-hub): wider, and "Next up" beside the merged batches.
   The two sit in one `[!vault-cols]` callout; under 1000px they stack. */
.vault-hub {
  --file-line-width: 1500px;
}
.vault-hub .callout[data-callout="vault-cols"] {
  background: none; border: none; padding: 0; box-shadow: none;
}
.vault-hub .callout[data-callout="vault-cols"] > .callout-title {
  display: none;
}
.vault-hub .callout[data-callout="vault-cols"] > .callout-content {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(480px, 1fr)); gap: 1em; align-items: start;
}
.vault-hub .callout[data-callout="vault-cols"] > .callout-content > .callout {
  margin: 0; min-width: 0; overflow-x: auto;
}
"""


def config() -> Path:
    """Obsidian's own list of vaults, per OS."""
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "obsidian" / "obsidian.json"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "obsidian" / "obsidian.json"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "obsidian" / "obsidian.json"


def running() -> bool:
    """An Obsidian process runs (no process tool, as in a CI container: no)."""
    try:
        if sys.platform == "win32":
            out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Obsidian.exe", "/NH"], capture_output=True,
                                 text=True, timeout=20, creationflags=NO_WINDOW).stdout
            return "obsidian.exe" in out.lower()
        return subprocess.run(["pgrep", "-xi", "obsidian"], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def open_vaults(path: Path = None):
    """The vault folders Obsidian marks open, or None when its config can't be read."""
    try:
        d = json.loads((path or config()).read_text(encoding="utf-8"))
        return [v["path"] for v in d["vaults"].values() if isinstance(v, dict) and v.get("open") and v.get("path")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def same(a, b) -> bool:
    n = lambda p: os.path.normcase(os.path.normpath(os.path.abspath(str(p))))  # noqa: E731
    return n(a) == n(b)


def open_here(vault) -> bool:
    """Obsidian runs and has this vault open (a config it can't read counts as open)."""
    if not running():
        return False
    paths = open_vaults()
    return paths is None or any(same(vault, p) for p in paths)


def cli():
    """The CLI: `obsidian` on PATH, else the installer's own (`Obsidian.com` beside Obsidian.exe on Windows, the app's
    `obsidian-cli` on macOS: there even when the CLI was never registered on PATH). None when there is none."""
    hit = shutil.which("obsidian")
    if hit:
        return hit
    if sys.platform == "win32":
        dirs = [os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "") + "/Programs"]
        cands = [Path(d) / "Obsidian" / "Obsidian.com" for d in dirs if d.strip("/")]
    else:
        cands = [Path("/Applications/Obsidian.app/Contents/MacOS/obsidian-cli")]
    return next((str(p) for p in cands if p.is_file()), None)


def ask(vault, *args, exe=None, timeout=20):
    """(ok, text) of one CLI call run in the vault (the CLI acts on the vault its folder is). ok: exit 0, and not the
    'not enabled' answer."""
    exe = exe or cli()
    if not exe:
        return False, "no Obsidian CLI"
    try:
        r = subprocess.run([exe, *args], cwd=str(vault), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"{type(e).__name__}: {e}"
    text = (r.stdout + r.stderr).strip()
    return r.returncode == 0 and OFF not in text.lower(), text


def settings(vault) -> list:
    """`types.json` (`vault_views.types`), then the snippets (`snippets`). Returns what it added."""
    from vault_views import types                          # here: vault_views reads the build's date keys
    vault = Path(vault)
    return (["types.json"] if types(vault) else []) + snippets(vault)


def snippets(vault) -> list:
    """Create `.obsidian/snippets/wide-notes.css` and enable it, only when missing; never rewrite what is there. An
    existing snippet without the hub's columns gets them as a second snippet, `vault-hub.css`. A snippet is enabled
    only in the run that creates it, so one you turn off stays off."""
    obs, added, want = vault / ".obsidian", [], []
    snip, extra = obs / "snippets" / "wide-notes.css", obs / "snippets" / "vault-hub.css"
    if not snip.is_file():
        snip.parent.mkdir(parents=True, exist_ok=True)
        snip.write_bytes((SNIPPET + HUB_CSS).encode("utf-8"))
        added.append("snippets/wide-notes.css"); want.append("wide-notes")
    elif ".vault-hub" not in snip.read_bytes().decode("utf-8", "replace") and not extra.is_file():
        extra.write_bytes(HUB_CSS.lstrip().encode("utf-8"))
        added.append("snippets/vault-hub.css"); want.append("vault-hub")
    if not want:
        return added
    ap = obs / "appearance.json"
    try:
        cur = json.loads(ap.read_bytes().decode("utf-8")) if ap.is_file() else {}
    except ValueError:
        return added                                        # not ours to repair
    on = cur.get("enabledCssSnippets", []) if isinstance(cur, dict) else None
    if not isinstance(on, list) or all(w in on for w in want):
        return added
    cur["enabledCssSnippets"] = on + [w for w in want if w not in on]
    ap.write_bytes((json.dumps(cur, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return added + ["appearance.json"]


def pending(vault) -> dict:
    """{"since": time, "files": [rel, ...]} or {} (nothing to load)."""
    try:
        d = json.loads((Path(vault) / RECORD).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("files"), list) and d["files"] else {}
    except (OSError, ValueError):
        return {}


def changed(vault, rels) -> None:
    """A writer wrote these `.obsidian/*` files: kept until the app has them."""
    rels = [r for r in rels if r.startswith(".obsidian/")]
    if not rels:
        return
    p, cur = Path(vault) / RECORD, pending(vault)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"since": cur.get("since") or time.strftime("%Y-%m-%d %H:%M"),
                             "files": sorted({*cur.get("files", []), *rels})}) + "\n", encoding="utf-8")


def clear(vault) -> None:
    (Path(vault) / RECORD).unlink(missing_ok=True)      # our own record, never your file


def plan(vault, is_open=None, call=None) -> str:
    """Before the hub is written: 'none' (nothing recorded), 'closed' (the app is not open here: the record goes),
    'cli' (open, the CLI answers: `reload` after the last write) or 'manual: <why>' (the hub says Ctrl+P).
    `is_open`/`call` are test hooks."""
    if not pending(vault):
        return "none"
    if not (is_open or open_here)(vault):
        clear(vault)
        return "closed"
    call = call or ask
    ok, why = call(vault, "version")
    if not ok:
        return f"manual: {why[:120]}"
    ok, ids = call(vault, "commands", f"filter={RELOAD}")      # its exit code on an unknown ID isn't documented
    if not ok or not re.search(rf"(?m)^\s*{re.escape(RELOAD)}(\s|$)", ids):
        return f"manual: no command {RELOAD} listed ({ids[:80]})"
    return "cli"


def reload(vault, call=None) -> str:
    """'reloaded' (the record goes) or 'manual: <why>' (it stays: the next build's hub says Ctrl+P)."""
    call = call or ask
    call(vault, "command", "id=editor:save-file")       # the active note's typing first; failing is fine
    ok, why = call(vault, "command", f"id={RELOAD}")
    if not ok:
        return f"manual: {why[:120]}"
    clear(vault)
    return "reloaded"


def settle(vault, is_open=None, call=None) -> str:
    """`plan`, then `reload` when the CLI answers."""
    p = plan(vault, is_open, call)
    return reload(vault, call) if p == "cli" else p


def note(vault) -> str:
    """The hub's line while a reload is owed ('' when none)."""
    p = pending(vault)
    if not p:
        return ""
    names = ", ".join(f"`{f.split('/', 1)[1]}`" for f in p["files"][:4]) + (" ..." if len(p["files"]) > 4 else "")
    return (f"> [!warning] Obsidian settings changed while it was open ({p['since']}: {names})\n"
            "> Press **Ctrl+P -> Reload app without saving** (Cmd+P on a Mac), or it writes its old copy over them when "
            "it closes. Builds do it for you once Settings -> General -> **Command line interface** is on (UNVERIFIED: "
            "the CLI's reload ID). This line goes at the first build after Obsidian was closed.\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("action", choices=("check",))
    ap.add_argument("--vault", help="the vault folder (default: <main tree>/.work/vault)")
    a = ap.parse_args(argv)
    vault = a.vault or str(main_tree(HERE.parents[1]) / ".work" / "vault")
    o = open_here(vault)
    ok, why = ask(vault, "version") if o else (False, "not asked: Obsidian is not open here")
    print(json.dumps({"open": o, "cli": cli(), "cli_on": ok, "answer": why[:200], "pending": pending(vault)}))
    return 1 if o else 0


if __name__ == "__main__":
    sys.exit(main())
