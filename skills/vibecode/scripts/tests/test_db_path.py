"""Every template that finds OpenCode's database from `XDG_DATA_HOME` takes the same rule: a relative value is invalid
(XDG spec), so `~/.local/share`; a rooted one is used, a driveless `/data/user` too: Node (and so OpenCode) calls it
absolute on every OS, while `Path.is_absolute()` wants a drive where paths have one and fell back to the default."""
import importlib.util
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

T = Path(__file__).resolve().parents[2] / "templates"
DB = Path("opencode") / "opencode.db"
# (template, the db path once loaded): a function reads the variable at each call, a module line at its import
COPIES = {
    "always/tools/work/friction.py": lambda m: m.default_db(),
    "always/tools/work/role_data.py": lambda m: m.default_db(),
    "always/tools/work/session-audit.py": lambda m: m.DB,
    "opencode-global/scripts/metrics/metrics.py": lambda m: m.XDG / DB,
    "team/tools/work/coord-audit.py": lambda m: m.DB,
    "team/tools/work/coord-beat.py": lambda m: m.opencode_db(),
    "team/tools/work/mine.py": lambda m: m.opencode_db(),
}


def load(rel: str):
    path = T / rel
    spec = importlib.util.spec_from_file_location("db_path_" + path.stem.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    # a deployed project's tools/work holds both layers: team's tools import always's (`role_ctx`)
    with mock.patch.object(sys, "path", [str(path.parent), str(T / "always" / "tools" / "work"), *sys.path]):
        spec.loader.exec_module(mod)
    return mod


class DbPath(unittest.TestCase):
    def test_each_copy_takes_a_rooted_xdg_data_home_and_drops_a_relative_one(self):
        cases = [("rel/share", Path.home() / ".local" / "share"), (str(T), T), ("/data/user", Path("/data/user"))]
        for rel, db in COPIES.items():
            for value, share in cases:
                with self.subTest(copy=rel, value=value), mock.patch.dict(os.environ, {"XDG_DATA_HOME": value}):
                    self.assertEqual(db(load(rel)), share / DB)

    def test_the_list_holds_every_copy(self):
        """A new template with the rule joins `COPIES`, so the case above covers it."""
        found = sorted(p.relative_to(T).as_posix() for p in T.rglob("*.py") if "tests" not in p.parts
                       and 'environ.get("XDG_DATA_HOME")' in p.read_text(encoding="utf-8", errors="replace"))
        self.assertEqual(found, sorted(COPIES))


if __name__ == "__main__":
    unittest.main()
