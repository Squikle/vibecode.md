"""One build: from `main`'s docs to the vault. And the look at a batch before its merge: do the docs still read well?"""
import contextlib
import hashlib
import json
import tempfile
import time
from pathlib import Path

import common
from branch import state
from vault import history, source, views
from vault.keep import Keep, h12, save, saved
from vault.notes import Build, repeated_parts

HERE = Path(__file__).resolve().parent
RECORD = "vault.json"                        # in `.work/kit/`: how the last build went
WAIT_S = 900                                 # one that must not be lost waits for the one that runs
MAP_S = 180


def place():
    """The vault's folder: the owner's setting, a path from the project or a whole one."""
    return (common.work().parent / Path(str(common.owner("vault"))).expanduser()).resolve()


def record():
    return common.read(common.work() / "kit" / RECORD) or {}


def _docs(top, rev):
    """(the docs' texts, their folder as the project names it, git keeps them)."""
    folder = common.docs(top=top)
    if folder.is_relative_to(common.work()):
        return source.on_disk(folder), folder.relative_to(common.work().parent).as_posix() + "/", False
    name = folder.relative_to(top).as_posix() + "/"
    return source.tree(top, rev, name), name, True


def _more():
    """(the logs git never sees, what a preview runs): files under `.work/`."""
    work, logs = common.work(), []
    for path in sorted([*(work / "log").rglob("*.md"), *work.glob("coordinator-log.md")]):
        logs.append((path.relative_to(work.parent).as_posix(), path.read_bytes().decode("utf-8", "replace")))
    try:
        said = json.loads((work / "preview/state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):  # no preview was ever opened here, or it writes just now
        return logs, {}
    return logs, {job["id"]: job["commit"][:8] for job in said["in"]} if said.get("state") == "on" else {}


def _rev(top, name="main"):
    return common.git("rev-parse", "--short=8", "--verify", f"{name}^{{commit}}", cwd=top)


@contextlib.contextmanager
def _turn(wait):
    """One build at a time, and one that waits: it looks at `main` when its turn comes, so it builds for all that came meanwhile."""
    with contextlib.ExitStack() as turn:
        if wait:
            with common.lock("vault-next", 0):
                turn.enter_context(common.lock("vault", wait))
        else:
            turn.enter_context(common.lock("vault", 0))
        yield


class _NoDocs(common.Refused):
    """A project that has no docs yet, and never had notes: nothing broke, so the record says nothing."""


def build(if_changed=False, wait=0):
    """Brings the vault up to `main`: the record of it. None: nothing changed since the last one."""
    top, vault = common.home(), place()
    with _turn(wait):
        began, rev, (logs, preview) = time.monotonic(), _rev(top), _more()
        tool = h12(b"".join(p.read_bytes() for p in sorted(HERE.glob("*.py"))))
        folder = common.docs(top=top)
        loose = sorted(source.on_disk(folder).items()) if folder.is_relative_to(common.work()) else []
        key = hashlib.sha256(repr((rev, _rev(common.project()), tool, str(vault), logs, preview, loose, saved(vault))).encode()).hexdigest()[:16]
        last = record()
        if if_changed and last.get("key") == key and (vault / ".vaultify/manifest.json").is_file():
            if last.get("settings_wait") and not views.settings(vault):
                common.write(common.work() / "kit" / RECORD, {**last, "settings_wait": False})
            return None
        said = {"rev": rev, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "vault": str(vault), "key": None}
        try:
            said.update(_write(top, vault, rev, logs, preview, key))
        except _NoDocs:
            raise
        except Exception as e:             # nobody sees a build that runs by itself: only the record can say it
            common.write(common.work() / "kit" / RECORD, {**said, "error": f"{type(e).__name__}: {e}"[:400]})
            raise
        said["seconds"] = round(time.monotonic() - began, 1)
        common.write(common.work() / "kit" / RECORD, said)
        return said


def _write(top, vault, rev, logs, preview, key):
    first = not (vault / ".vaultify").is_dir()
    around = next((x for x in (top, common.project()) if vault.is_relative_to(x)), None)
    if first and around and source.git(around, "check-ignore", "-q", vault).returncode == 1:
        common.refuse(f"git would store every note of {vault}", 'ask the owner for a folder that git ignores, such as .work/vault: kit owner set vault "<the folder>" --words "<their words>"')
    texts, folder, tracked = _docs(top, rev)
    if not any(p.startswith("docs/") for p in texts):    # else an empty answer would clear the vault
        raise (_NoDocs if first else common.Refused)(f"no docs in {folder} on main", "whoever wrote the docs commits them; if they lie in another folder, name it as `docs_folder` in .kit/kit.json, by `kit own`")
    vault.mkdir(parents=True, exist_ok=True)
    git_said = []
    fresh = not first and not (vault / ".vaultify/kit").is_file()
    keep = Keep(vault, lambda: git_said.append(history.edits(vault)), fresh, history.untouched(vault) if fresh else {})
    style = views.style(vault, common.settings()["name"], keep.old)
    names = common.settings().get("owner_names") or []
    b = Build(texts, rev, _history(top, rev, folder) if tracked else {}, time.strftime("%Y-%m-%d %H:%M"), preview, logs, folder,
              style["tag"], [names] if isinstance(names, str) else names)
    lost = b.run(lambda b: views.build(b, style))
    maps = _map(b)
    for rel in [r for r in b.out if r != style["hub"]]:
        keep.put(rel, b.out[rel])
    keep.sweep(b.out, () if maps else ("mesh/",))
    keep.put(style["hub"], views.warned(b.out[style["hub"]], [*keep.conflicts, *saved(vault)], b.miss))     # last: it says what the others need
    keep.close()
    waits = views.settings(vault)
    save(vault / ".vaultify/kit", b"the kit builds this vault\n")
    if git_said:
        git_said.append(history.keep(vault, f"build {rev}"))
    return {"key": None if keep.held else key, "hub": style["hub"], "notes": len(b.out), "written": keep.written, "merged": keep.merged,
            "deleted": keep.deleted, "conflicts": sorted(keep.conflicts), "clashes": keep.clashes, "held": keep.held, "long": keep.long,
            "gone": [r for r in keep.conflicts if not (vault / ".vaultify/conflicts" / r).is_file()], "misses": b.miss,
            "dangling": lost, "log_misses": len(b.log_miss), "settings_wait": waits, "history": git_said}


def _history(top, rev, folder):
    """With the jobs of a project beside the docs: its commits name no job, `merged.json` says which is whose."""
    out, project = source.history(top, rev, folder), common.project()
    if project != top:
        merge = source.lands(project, "main")[0]
        for path in common.work().glob("*/merged.json"):
            rec = common.read(path) or {}
            if (sha := str(rec.get("merge"))[:8]) in merge:
                out["merge"][sha], out["landed"][path.parent.name], out["subject"][path.parent.name] = {**merge[sha], "beside": True}, sha, str(rec.get("at"))[:16]
    return out


def _map(b):
    """`kit relate export` writes what belongs to what into a folder of its own; from there it takes the same way into the
    vault as every note, so an edit there is kept as well. False: there is no such part, or it failed."""
    if not (HERE.parent / "relate/cli.py").is_file():
        return False
    with tempfile.TemporaryDirectory() as folder:
        done = common.run([*common.kit_cmd(), "relate", "export", folder], MAP_S, cwd=common.home())
        notes = sorted((Path(folder) / "mesh").rglob("*.md"))
        for path in notes if done.returncode == 0 else ():
            b.put(path.relative_to(folder).as_posix(), path.read_bytes())
    return done.returncode == 0 and bool(notes)


def later():
    """After a merge: a build of its own, so nobody waits for it. It waits for one that runs, then looks what is new."""
    return common.detach([*common.kit_cmd(), "vault", "build", "--if-changed", "--wait"], cwd=common.home())


def check(name):
    """(what no longer reads after the merge of `name`, [docs in conflict, judged as `main` has them]). Only what the batch
    brings: a fault that `main` has already is not its."""
    top, batch = common.home(), common.read(common.work() / name / "batch.json")
    folder = common.docs(top=top)
    if batch and (folder.is_relative_to(common.work()) or top != common.project() and not batch.get("of")):
        return [], []                        # no commit of the job holds them
    commit = state.head(batch) if batch else source.git(top, "rev-parse", "-q", "--verify", f"refs/heads/{name}").stdout.decode().strip()
    if not commit:
        common.refuse(f"no folder of the job {name}" if batch else f"no job and no branch {name}", "name a job at work, or a branch that holds docs", 2)
    if folder.is_relative_to(common.work()):
        return [], []
    prefix = folder.relative_to(top).as_posix() + "/"
    changed = common.git("diff", "--name-only", f"main...{commit}", "--", prefix, "AGENTS.md", cwd=top).splitlines()
    if not changed:
        return [], []
    done = source.git(top, "merge-tree", "--write-tree", "--name-only", "--no-messages", "main", commit)
    if done.returncode not in (0, 1):
        common.refuse(f"git cannot try the merge: {done.stderr.decode('utf-8', 'replace').strip()}", "see git's message", 2)
    tree, *torn = done.stdout.decode("utf-8", "replace").split("\n")
    texts, before = source.tree(top, tree, prefix), source.tree(top, "main", prefix)
    names = {"docs/" + x[len(prefix):] if x.startswith(prefix) else x: x for x in {*torn, *changed} if x.endswith(".md")}
    torn = [n for n, real in names.items() if real in torn]
    for n in torn:
        texts.pop(n, None)
        texts.update({n: before[n]} if n in before else {})
    found = _faults(texts, prefix, names)
    old = found and _faults(before, prefix, names)
    return [x for x in dict.fromkeys(found) if x not in old], sorted(names[n] for n in torn)


def _faults(texts, folder, names):
    b = Build(texts, "check", folder=folder)
    b.run()
    twice = [f"{names[n]}: the heading `## {head}` stands there twice, two notes would have one name"
             for n in names if n in texts for head, _ in repeated_parts(n, texts[n])]
    return twice + b.miss
