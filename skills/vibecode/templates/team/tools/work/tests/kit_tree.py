"""`WORK`: the folder of the team tools under test, with always's tools beside them as a deployed project has them.

In a project it is `tools/work`, this folder's parent. In the kit's template tree (`templates/team/tools/work`) the team
tools load always's siblings by their own folder (`HERE / "cause.py"`; `sys.path` under `-I`), so there `WORK` is
a copy in `deploy.py`'s layout: always, then team (the first group's file wins), `dot-<x>` as `.<x>`. Only the layout
matches a deploy: the text stays the unfilled templates (`roles.json`'s model placeholders, a raw `ci.json`). It is built
once per run in the temp folder and removed at exit; a killed run's copy (no `atexit` on a kill) is swept by the next
build once it is older than `STALE_S`. The age is the copy's root folder's mtime, set at its build: a run still alive
`STALE_S` after its build (a hibernated machine, a paused debugger) loses its copy to the next run's sweep."""
import atexit
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

PLACE = Path(__file__).resolve().parents[1]  # tools/work
TEMPLATES = PLACE.parent.parent.parent  # templates/, when PLACE is templates/team/tools/work
IN_PLACE = PLACE.parent.parent.name == "team" and TEMPLATES.name == "templates" and (TEMPLATES / "always").is_dir()
PREFIX = "kit-team-"
NAME = re.compile(re.escape(PREFIX) + r"[a-z0-9_]{8}")  # `mkdtemp`'s shape: 8 of `[a-z0-9_]` after the prefix
STALE_S = 6 * 3600  # `tools/ci/gate.py`'s `SLOT_STALE_S`: no run lives longer, so an older copy is a killed run's


def deployed(rel: Path) -> Path:
    """`kit_upgrade.deployed`'s mapping: `dot-<x>/` is `.<x>/`, gitignore and gitattributes are the dotfiles."""
    parts = list(rel.parts)
    if parts[-1] in ("gitignore", "gitattributes"):
        parts[-1] = "." + parts[-1]
    if parts[0].startswith("dot-"):
        parts[0] = "." + parts[0][4:]
    return Path(*parts)


def linked(d: Path) -> bool:
    """A symlink or another reparse point (a junction): `rmtree` refuses it, so `sweep` neither removes nor lists it."""
    return d.is_symlink() or bool(getattr(os.lstat(d), "st_reparse_tag", 0))


def sweep(now: float | None = None) -> list[Path]:
    """Remove the folders right in the temp folder named as `mkdtemp(prefix=PREFIX)` names them and older than
    `STALE_S`: nothing else, nowhere else."""
    now = time.time() if now is None else now
    gone = []
    for d in sorted(Path(tempfile.gettempdir()).glob(PREFIX + "*")):
        try:
            dead = NAME.fullmatch(d.name) is not None and d.is_dir() and not linked(d) \
                and now - d.stat().st_mtime > STALE_S
        except OSError:  # another run's sweep took it first
            continue
        if dead:
            shutil.rmtree(d, ignore_errors=True)
            gone.append(d)
    return gone


def overlay() -> Path:
    sweep()
    root = Path(tempfile.mkdtemp(prefix=PREFIX))
    atexit.register(shutil.rmtree, root, True)
    for group in ("always", "team"):
        for f in sorted((TEMPLATES / group).rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                to = root / deployed(f.relative_to(TEMPLATES / group))
                if not to.exists():
                    to.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(f, to)
    return root / "tools" / "work"


WORK = overlay() if IN_PLACE else PLACE
