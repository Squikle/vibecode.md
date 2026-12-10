"""`WORK`: the folder of the team tools under test, with always's tools beside them as a deployed project has them.

In a project it is `tools/work`, this folder's parent. In the kit's template tree (`templates/team/tools/work`) the team
tools load always's siblings by their own folder (`HERE / "cause.py"`; `sys.path` under `python -I`), so there `WORK` is
a copy laid out as `deploy.py` lays it: always, then team (the first group's file wins), `dot-<x>` as `.<x>`. It is built
once per run in the temp folder and removed at exit."""
import atexit
import shutil
import tempfile
from pathlib import Path

PLACE = Path(__file__).resolve().parents[1]  # tools/work
TEMPLATES = PLACE.parent.parent.parent  # templates/, when PLACE is templates/team/tools/work
IN_PLACE = PLACE.parent.parent.name == "team" and TEMPLATES.name == "templates" and (TEMPLATES / "always").is_dir()


def deployed(rel: Path) -> Path:
    """`kit_upgrade.deployed`'s mapping: `dot-<x>/` is `.<x>/`, gitignore and gitattributes are the dotfiles."""
    parts = list(rel.parts)
    if parts[-1] in ("gitignore", "gitattributes"):
        parts[-1] = "." + parts[-1]
    if parts[0].startswith("dot-"):
        parts[0] = "." + parts[0][4:]
    return Path(*parts)


def overlay() -> Path:
    root = Path(tempfile.mkdtemp(prefix="kit-team-"))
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
