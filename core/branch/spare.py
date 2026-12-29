"""What git ignores in a lane, before the lane goes. A file that somebody may have written, such as a `.env`, moves to
`.work/<id>/kept/` under its own name. What a tool makes again goes with the lane, or each drop would pile it up:

- a file in a folder with a name of `MADE`, or with the mark of a cache (`CACHE`), unless the project itself has files in
  that folder;
- a file in a virtual environment whose folder says so by its name too (`ENVS`). In one of any other name his own files may
  lie, also in its `lib` or `scripts`: there `site-packages` goes, by its own name, and the rest is kept;
- a file with a tool's name (`NAMES`), or that ends as a tool's do (`ENDS`).

A name of everyday use, such as `logs`, `tmp`, `build`, `vendor` or `obj`, is on no list.

Also one that the main checkout or the main tree holds byte for byte. What is not known as a tool's is kept; a folder with
more than `MANY` such files goes there whole, by one rename."""
import filecmp
import itertools
import os
import shutil
from pathlib import Path, PurePosixPath

import common
from branch import half, shared

MANY = 200
MADE = set("""node_modules bower_components jspm_packages site-packages .venv venv .tox .nox .eggs __pycache__
    .pytest_cache .mypy_cache .ruff_cache .hypothesis .ipynb_checkpoints htmlcov .nyc_output test-results
    playwright-report dist _build deriveddata .next .nuxt .output .svelte-kit .turbo .vite .angular
    .parcel-cache .docusaurus storybook-static .gradle .dart_tool .terraform .cache""".split())
CACHE, ENV = "CACHEDIR.TAG", "pyvenv.cfg"
ENVS = {"env", ".env", "virtualenv"}  # with that file in it; `venv` and `.venv` are in `MADE`
NAMES = {".eslintcache", ".stylelintcache", ".coverage", *shared.LITTER}
ENDS = (".pyc", ".pyo", ".o", ".ilk", ".class", ".tsbuildinfo")
KEEPERS = {".gitkeep", ".gitignore", ".gitattributes", ".keep"}  # the project has the folder, not what is in it


class Unmoved(str):
    """Why something could not be moved: the lane has to stay with it."""


def keep(batch: str, tree: Path, commit: str | None) -> str:
    """Why the lane has to stay, or "". By a move: a program that has the file open goes on writing into it. A whole folder
    is renamed or stays: to copy it to another disk may take longer than a drop has, and a killed copy is a half one."""
    files = wanted(tree, commit, shared.folder(batch).glob("kept*")) if commit else []
    places = (shared.folder(batch) / f"kept{n}" for n in itertools.chain([""], itertools.count(2)))
    to = next(p for p in places if not any(os.path.lexists(half.long(p / x)) for x in files))
    for name in sorted(files, key=lambda x: PurePosixPath(x).name == ENV):  # last: without it the rest may look like a cache
        old, new = half.long(tree / name), half.long(to / name)
        try:
            new.parent.mkdir(parents=True, exist_ok=True)
            if _rules(name):  # without it what goes with the lane is ignored no more, and git does not remove that
                shutil.copy2(old, new, follow_symlinks=False)
            else:
                os.rename(old, new) if old.is_dir() else shutil.move(old, new)
        except OSError as e:
            return Unmoved(f"{name} cannot be moved to {to.as_posix()} ({e.strerror})")
    return ""


def wanted(tree: Path, commit: str, before=()) -> list[str]:
    """The ignored files and folders in `tree` that somebody may miss. `before`: where an earlier try put some."""
    tops = {common.main_checkout(), common.main_tree()}
    again = {*tops, *before}  # a `.gitignore` stays in the lane: an earlier try has its copy
    return _wanted(*shared.ignored(tree, commit), lambda x: _elsewhere(tree, x, again if _rules(x) else tops))


def kept(batch: str) -> str:
    """What of that batch is still there, in a sentence for the owner; or ""."""
    tops = sorted(shared.folder(batch).glob("kept*"))
    found = {top.as_posix(): some for top in tops if (some := _named(half.long(top), half.long(top)))}
    where = " and ".join(f"{top} ({shared.names(some)})" if len(found) > 1 else top for top, some in found.items())
    every = shared.names(x for some in found.values() for x in some)
    return f"git ignores {every}, so main has none of it. It is kept in {where}: only the owner deletes it" if found else ""


def _named(top: Path, at: Path) -> list[str]:
    """Each file. A folder with more than `MANY` is one name, but for one that holds little beside a smaller folder: that
    one is named. Nothing is counted to its end."""
    rows, out = sorted(at.iterdir()) if at.is_dir() else [], []
    for x in rows:
        if shared.is_link(x) or not x.is_dir():
            out.append(x.relative_to(top).as_posix())
            continue
        files = list(itertools.islice((Path(up, f) for up, _, some in os.walk(x) for f in some), MANY + 1))
        if len(files) <= MANY:
            out += [f.relative_to(top).as_posix() for f in sorted(files)]
        elif len(list(itertools.islice(x.iterdir(), shared.SHOWN + 1))) <= shared.SHOWN:
            out += _named(top, x)
        else:
            out.append(f"{x.relative_to(top).as_posix()}/ (more than {MANY} files)")
    return out


def _wanted(files: list[str], project: list[str], elsewhere) -> list[str]:
    """The files to be moved, and the folders to be moved whole."""
    own = {up for x in project if PurePosixPath(x).name not in KEEPERS for up in PurePosixPath(x).parents}
    envs, caches = ({path.parent for path in map(PurePosixPath, files) if path.name == mark} for mark in (ENV, CACHE))
    groups = {}

    def made(path, above):
        name = path.name.casefold()
        return name in NAMES or name.endswith(ENDS) or any(
            up.name.casefold() in (MADE | ENVS if up in envs else MADE) or up in caches - envs for up in above)

    for x in files:
        path = PurePosixPath(x)
        above = [up for up in reversed(path.parents) if up not in own and up.name]
        if not made(path, above) and not elsewhere(x):
            groups.setdefault(above[0] if above else None, []).append(x)
    out = []
    for up, group in groups.items():
        whole = up and len(group) > MANY and not any(x.startswith(f"{up}/") for x in project)  # else the lane lacks a file
        out += [str(up)] if whole else group
    return out


def _rules(name: str) -> bool:
    return PurePosixPath(name).name == ".gitignore"


def _elsewhere(tree: Path, name: str, tops) -> bool:
    for top in tops:
        try:
            if filecmp.cmp(half.long(tree / name), half.long(top / name), shallow=False):
                return True
        except OSError:  # not there, or not to be read: then it is not known to be the same
            continue
    return False
