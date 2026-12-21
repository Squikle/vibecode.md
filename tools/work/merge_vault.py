"""The merge's vault check, shared by `ready_check.py` (its `vault` row) and a watch's refusal (`watch_refusal`):
extracts `docs`, `AGENTS.md` and `tools/vault` of a git tree (`docs_of`), settles the merge's shared doc conflicts as
`integrate.py` settles them (`merged_tree`), and runs `vaultify.py --src` plus `vault_build.repeated_parts` on the
changed docs (`misses`), less the misses main's own docs make (`only_new`).
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

import merge_text

PATHS = ("docs", "AGENTS.md", "tools/vault", "tools/work/cause.py")  # cause.py: the spec reader vault_parse imports
MERGED = ("docs/HANDOVER.md", "docs/BACKLOG.md", "docs/reports/")  # ready-check's stand-in for
# integrate.py's `SHARED`: the merge's day report is named only at the merge
VAULT_CACHE = Path("watch") / "vault-miss.json"  # {"<head>:<main:docs>": [miss, ...]}, at most one build a watch run


def docs_of(root, tree: str, src) -> None:
    """Extracts `docs`, `AGENTS.md` and `tools/vault` of git `tree` in `root` into `src`."""
    ls = subprocess.run(["git", "-C", str(root), "ls-tree", "--name-only", "-z", tree, *PATHS],
                        capture_output=True, text=True, encoding="utf-8", check=True, timeout=60)
    have = [f for f in ls.stdout.split("\0") if f]
    if not have:
        return
    tar = subprocess.run(["git", "-C", str(root), "archive", "--format=tar", tree, *have],
                         capture_output=True, check=True, timeout=60)
    with tarfile.open(fileobj=io.BytesIO(tar.stdout)) as tf:
        tf.extractall(src, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))


def merged_tree(root, main_ref: str, head: str, src, shared=MERGED) -> bool:
    """`docs`, `AGENTS.md` and `tools/vault` of `git merge-tree <main_ref> <head>` under `src`, with `shared` conflicts
    keeping `main_ref`'s side and a file `merge_text.SETTLED` names settled by it; False on an unsettled conflict."""
    done = subprocess.run(["git", "-C", str(root), "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z",
                           main_ref, head], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=60)
    if done.returncode not in (0, 1):
        return False
    parts = done.stdout.split("\0")
    tree, torn = parts[0].strip(), set(parts[1:]) - {""}
    settled = {}
    if torn & merge_text.SETTLED.keys():
        fork = subprocess.run(["git", "-C", str(root), "merge-base", main_ref, head], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=30).stdout.strip()
        for f in torn & merge_text.SETTLED.keys() if fork else ():
            if (got := merge_text.SETTLED[f](str(root), main_ref, fork, head)) is not None:
                settled[f] = got
        torn -= settled.keys()
    if not tree or any(not any(f.startswith(s) if s.endswith("/") else f == s for s in shared) for f in torn):
        return False
    docs_of(root, tree, src)
    for f in torn:
        if f == "AGENTS.md" or f.startswith(("docs/", "tools/vault/")):
            got = subprocess.run(["git", "-C", str(root), "show", f"{main_ref}:{f}"], capture_output=True, timeout=60)
            dest = os.path.join(str(src), f)
            if got.returncode == 0:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                Path(dest).write_bytes(got.stdout)
            elif os.path.isfile(dest):
                os.remove(dest)
    for f, text in settled.items():
        dest = os.path.join(str(src), f)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8", newline="") as out:
            out.write(text)
    return True


def misses(src, here, changed_docs, say=None) -> list[str] | None:
    """Runs `vaultify.py --src` on `src` and checks `repeated_parts` on `changed_docs`; `None` with no `vaultify.py`."""
    src, here = str(src), str(here)
    vault = next((d for d in (os.path.join(src, "tools", "vault"), os.path.join(here, "..", "vault"))
                  if os.path.isfile(os.path.join(d, "vaultify.py"))), None)
    if vault is None:
        return None
    with tempfile.TemporaryDirectory() as out:
        t0 = time.time()
        got = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", os.path.join(vault, "vaultify.py"),
                              "--src", src, "--vault", os.path.join(out, "vault")],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        if say:
            say(f"vault check: built in {time.time() - t0:.1f}s")
    found = [ln[len("miss: "):] for ln in got.stderr.splitlines() if ln.startswith("miss: ")]
    try:  # vaultify prints its first 8 misses only; its JSON line holds them all
        more = json.loads(got.stdout.strip().splitlines()[-1]).get("misses", 0) - len(found)
    except (ValueError, IndexError, AttributeError):
        more = 0
    if more > 0:
        found.append(f"and {more} more of that kind (vaultify prints its first 8)")
    if got.returncode and not found:
        found = ["the vault build failed: " + got.stderr.strip()[-300:]]
    sys.dont_write_bytecode = True
    sys.path.insert(0, vault)
    try:
        from vault_build import repeated_parts
    except ImportError:
        repeated_parts = lambda doc, text: []  # an older vault: no such check
    finally:
        if vault in sys.path:
            sys.path.remove(vault)
    for f in sorted({f for f in changed_docs if f.endswith(".md")}):
        p = os.path.join(src, f)
        if os.path.isfile(p):
            text = Path(p).read_text(encoding="utf-8")
            found += [f"REPEATED HEADING in {f}: '## {h}' a second time (the note '{n}')"
                      for h, n in repeated_parts(f, text)]
    return found


def only_new(root, rev: str, found: list[str] | None, here, changed_docs, say=None) -> list[str] | None:
    """`found` less the misses `rev`'s own docs already make, each of those said as main's: a merge stops only on a
    miss it brings (before: one miss on main stopped every merge until main was fixed)."""
    if not found:
        return found
    with tempfile.TemporaryDirectory() as tmp:
        docs_of(root, rev, tmp)
        had = set(misses(tmp, here, changed_docs) or [])
    for m in (m for m in found if m in had):
        (say or print)(f"vault check: on main already, not this merge's: {m}")
    return [m for m in found if m not in had]


def changed_vault(root, head: str, main_ref: str = "main") -> list[str] | None:
    """Paths under `docs`, `AGENTS.md` or `tools/vault` changed in `<main_ref>...<head>`; `None` if git fails."""
    done = subprocess.run(["git", "-C", str(root), "diff", "--name-only", "-z", f"{main_ref}...{head}", "--", *PATHS],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    return None if done.returncode else [f for f in done.stdout.split("\0") if f]


def branch_misses(root, head: str, main_ref: str = "main", here=None) -> list[str] | None:
    """`misses` on `<main_ref>` merged with `head`, run only when `<main_ref>...<head>` touches a vault input."""
    files = changed_vault(root, head, main_ref)
    if files is None:
        return None
    if not files:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "tree")
        os.makedirs(src)
        if not merged_tree(root, main_ref, head, src):
            return None
        docs = [f for f in files if f.startswith("docs/") and f.endswith(".md")]
        here = here or os.path.join(str(root), "tools", "work")
        return only_new(root, main_ref, misses(src, here, docs), here, docs, say=lambda line: None)


def alert_misses(work: Path) -> set[str]:
    """The miss texts `<main tree>/.work/vault-alert.json` holds (`vault_merge.alert`), or empty."""
    try:
        got = json.loads((Path(work) / "vault-alert.json").read_text(encoding="utf-8")).get("misses", [])
    except (OSError, ValueError, AttributeError):
        return set()
    return {str(m) for m in got} if isinstance(got, list) else set()


def format_misses(missed: list[str], work: Path) -> str:
    """integrate.py's `VAULT MISS: <m>` text, marking any miss `<work>/vault-alert.json` already holds as `main`'s."""
    alert = alert_misses(work)
    return "; ".join(f"VAULT MISS: {m}" + (" (on main: .work/vault-alert.json)" if m in alert else "") for m in missed)


def watch_refusal(work: Path, rev: str, git, state: dict) -> str:
    """`ready.refused`'s VAULT MISS on `main` merged with `rev`, at most one build a watch run, cached in `VAULT_CACHE`."""
    if not changed_vault(work.parent, rev):
        return ""
    sha = git("rev-parse", "-q", "--verify", f"{rev}^{{commit}}").stdout.strip()
    if not sha:
        return ""
    if state["docs"] is None:
        state["docs"] = (git("rev-parse", "-q", "--verify", "main:docs").stdout.strip()
                         or git("rev-parse", "-q", "--verify", "main^{tree}").stdout.strip())
    if state["cache"] is None:
        try:
            was = json.loads((work / VAULT_CACHE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            was = {}
        state["cache"] = was if isinstance(was, dict) else {}
    key = f"{sha}:{state['docs']}"
    if isinstance(state["cache"].get(key), list):
        missed = state["cache"][key]
    elif state["built"] >= 1:
        return ""
    else:
        try:
            missed = branch_misses(work.parent, sha, "main")
        except (OSError, subprocess.SubprocessError):  # never the watch's crash
            state["built"] += 1  # its build spent this run's; tried again next run, nothing cached
            return ""
        if missed is None:
            return ""
        state["built"], state["dirty"] = state["built"] + 1, True
        state["cache"][key] = missed
        state["cache"] = dict(list(state["cache"].items())[-64:])
    return format_misses(missed, work) if missed else ""


def save_watch(work: Path, state: dict) -> None:
    """Persists `state['cache']` to `<work>/watch/vault-miss.json` when `watch_refusal` built a new head."""
    if state["dirty"]:
        try:
            (work / VAULT_CACHE).parent.mkdir(parents=True, exist_ok=True)
            (work / VAULT_CACHE).write_text(json.dumps(state["cache"]), encoding="utf-8")
        except OSError:
            pass
