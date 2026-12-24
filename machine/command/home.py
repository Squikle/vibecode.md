"""Where this copy of the kit is. TOP: its own folder, known by MARK, not by counting folders up: the clone, or the
installed skill (`skills/vibecode` in OpenCode's config folder), which holds machine/ and MARK as the clone does.
OLD: the older kit's folder (its templates, `deploy.py`); None once that is gone."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import importlib.util, os, pathlib

MARK = "bin/start.py"
HERE = pathlib.Path(__file__).resolve().parent
TOP = next((p for p in HERE.parents if (p / MARK).is_file()), HERE.parents[1])
OLD = next((p for p in (TOP / "skills/vibecode", TOP) if (p / "templates").is_dir()), None)
NO_OLD = "this copy of vibecode holds no older kit any more"


def load(path):
    """A module by its path (isolated mode, `-I`, puts no folder on sys.path); a bare name: one beside this file."""
    path = HERE / f"{path}.py" if isinstance(path, str) else path
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def start():
    """bin/start.py: what is whole, and a pull that was cut off."""
    return load(TOP / MARK)


def config() -> pathlib.Path:
    """OpenCode's config folder."""
    return pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "opencode"
