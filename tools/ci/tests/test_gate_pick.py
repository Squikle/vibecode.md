"""`gate_pick.py`: an `auto` gate runs the test files the diff reaches by the project's map; a part it cannot narrow
runs whole, never empty."""
import json
import os
import sys
import unittest

from test_gate import Base, Repo, core, gate, gate_reds
from test_gate_cache import RUN

gate_pick = sys.modules["gate_pick"]


class Choose(unittest.TestCase):
    TESTS = ["tests/test_ui.py", "tests/test_legend.py", "tests/test_core.py", "e2e/legend.spec.ts"]
    TABLE = {"whole": ["src/core/**"], "map": [{"paths": ["src/ui/**"], "tests": ["tests/test_ui*.py"]}]}
    USES = {"tests/test_core.py": {"pkg", "pkg.helper"}}

    def test_choose(self):
        part = {"inputs": ["src/*", "tests/*", "e2e/*"]}
        for name, changed, want in (
                ("a changed test file runs itself", ["tests/test_ui.py"], ["tests/test_ui.py"]),
                ("a map row", ["src/ui/panel.py"], ["tests/test_ui.py"]),
                ("the name rule", ["src/draw/legend.py"], ["e2e/legend.spec.ts", "tests/test_legend.py"]),
                ("an import", ["src/pkg/helper.py"], ["tests/test_core.py"]),
                ("a file outside the inputs", ["docs/x.md", "tests/test_ui.py"], ["tests/test_ui.py"]),
                ("under whole", ["src/core/a.py"], "src/core/a.py is under `whole`"),
                ("no rule takes", ["src/other.py"], "no rule takes src/other.py"),
                ("none picked", ["docs/x.md"], "none picked")):
            with self.subTest(name):
                try:
                    got = gate_pick.choose(changed, self.TESTS, part, self.TABLE, self.USES)
                except SystemExit as e:
                    got = str(e)
                self.assertEqual(got, want)

    def test_names_and_imports(self):
        for test, want in (("tests/test_legend.py", "legend"), ("e2e/Legend.spec.ts", "legend"),
                           ("src/legend_test.go", "legend"), ("web/legend.test.tsx", "legend")):
            with self.subTest(test):
                self.assertEqual(gate_pick.name_of(test), want)
        self.assertEqual(gate_pick.modules("src/pkg/__init__.py"), {"pkg", "src.pkg"})
        lines = ["s:t/test_a.py:1:from pkg.mod import a, b as c", "s:t/test_a.py:2:import x.y as z, w",
                 "s:t/test_b.py:1:  from . import q"]
        self.assertEqual(gate_pick.imported(lines), {"t/test_a.py": {"pkg.mod", "pkg.mod.a", "pkg.mod.b", "x.y", "w"}})


class Plan(Base):
    """The plan names the picked files; the run runs only them and stores nothing for reuse."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main)
        table = {"map": [{"paths": ["src/ui.py"], "tests": ["tests/t_ui.py"]}]}
        self.repo.commit("root", {"run.py": RUN, "pick.json": json.dumps(table), "src/ui.py": "1", "src/db.py": "1",
                                  "tests/t_ui.py": "ok", "tests/t_db.py": "ok"})
        self.repo.git("checkout", "-q", "-b", "lane")
        run = f'"{sys.executable}" -I run.py "{self.main}"'
        self.part = {"name": "unit", "cmd": run, "files_cmd": run + " {files}", "match": ["tests/t_*.py"],
                     "junit": ".work/junit/u.xml", "paths": ["*"], "inputs": ["src/*", "tests/*"],
                     "pick": "pick.json", "light": True, "timeout": 5}
        self.config = {**self.config, "name": "dev", "parts": [self.part], "remote": None, "stop_reds": 0}
        self.hook, self.here = gate_reds.load_known, os.getcwd()
        gate_reds.load_known = lambda *a: []
        os.chdir(self.main)  # the plan's git runs where `gate.py` runs: the main tree

    def tearDown(self):
        gate_reds.load_known = self.hook
        os.chdir(self.here)
        super().tearDown()

    def test_a_pick_runs_its_files_only(self):
        sha = self.repo.commit("ui", {"src/ui.py": "2"})
        plan = gate.build_plan(self.config, sha, "main", None, None)
        self.assertIn("pick=(1 of 2 files: tests/t_ui.py)", gate.describe(plan))
        result = gate.do_run(self.config, plan, False, False, "lane")
        ran = (self.main / "ran.txt").read_text().splitlines()
        self.assertEqual((result["verdict"], ran, result["parts"][0]["picked"]),
                         ("GREEN", ["tests/t_ui.py"], ["tests/t_ui.py"]))
        cache = core.out_dir(self.config) / "cache"
        self.assertEqual(list(cache.glob("*.json")) if cache.is_dir() else [], [])

    def test_what_runs_whole(self):
        sha = self.repo.commit("ui", {"src/ui.py": "2", "src/db.py": "2"})
        for name, part, picked, words in (
                ("no rule takes a file", self.part, None, "pick=(no rule takes src/db.py: runs whole)"),
                ("no map", {**self.part, "pick": "nope.json"}, None,
                 f"pick=(no map: nope.json not at {sha[:8]}: runs whole)"),
                ("--parts", self.part, ["unit"], "")):
            with self.subTest(name):
                plan = gate.build_plan({**self.config, "parts": [part]}, sha, "main", picked, None)
                self.assertEqual(("picked" in plan["parts"][0], "pick=(" in gate.describe(plan)),
                                 (False, bool(words)))
                if words:
                    self.assertIn(words, gate.describe(plan))


if __name__ == "__main__":
    unittest.main()
