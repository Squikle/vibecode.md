"""No other name and no document ships a red of the range: by the real gate and `ship`, into a real `origin`."""
import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

from reds import Reds
from test_gate import core, gate, gate_ship


class RedShip(Reds):
    def setUp(self):
        super().setUp()
        # each file of the range has a part, else `ship` refuses it for that alone
        self.lint = {**self.config["parts"][1], "paths": ["lib/*", "tests/*", ".kit/*", "run.py"]}
        self.never = {"name": "never", "cmd": f'"{sys.executable}" -c "raise SystemExit(1)"', "paths": ["native/*"], "light": True, "timeout": 5}
        self.plain = {k: v for k, v in self.unit.items() if k not in ("files_cmd", "pick")}

    def ci(self, *parts):
        return {".kit/ci.json": json.dumps({"parts": [*parts, self.lint]})}

    def ships_no_red(self, *rows):
        """A red is noted, the next commit mends it (GREEN), and a later one brings its cause back: by the real gate and `ship`.
        `never`, which cannot pass here and was never touched, stands beside it and holds nothing up."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        origin, machine = tmp / "origin.git", str(tmp / "no machine.json")
        core.git("init", "-q", "--bare", "--template=", "-b", "main", str(origin), cwd=self.main)
        self.repo.git("remote", "add", "origin", str(origin))
        run = (self.main / "run.py").read_text().replace('"t_b" in f and ("BAD" in Path("lib/b.py").read_text() ', '"b" == Path('
                                                         'f).read_text() and ("BAD" in Path("lib/b.py").read_text() + Path("docs/x.md").read_text() ')
        self.assertIn("docs/x.md", run)
        for name, part, cause, mending, how in rows:
            with self.subTest(name):
                shutil.rmtree(self.out, ignore_errors=True)
                self.repo.git("checkout", "-q", "-B", "main")
                start = self.repo.commit(name, {"run.py": run, "docs/x.md": "1", "lib/b.py": "1", "tests/t_a.py": "", "tests/t_b.py": "b",
                                                "src/a.py": name, **self.ci(part, *([] if how == "--all" else [self.never]))})
                if (self.main / "tests/t_c.py").exists():
                    self.repo.git("rm", "-q", "tests/t_c.py")
                    start = self.repo.commit("one b", {})
                self.repo.git("push", "-q", "-f", "origin", "main")

                def gated(sha: str, mode: str = how, ship: bool = False) -> tuple[str, bool]:
                    config = core.of_commit({**core.DEFAULTS, **{k: v for k, v in self.config.items() if k != "parts"}}, sha, machine)
                    parts = {"unit": ["unit"], "--all": [p["name"] for p in config["parts"]]}.get(mode)
                    plan = gate.build_plan(config, sha, "origin/main", parts, None)
                    verdict = gate.do_run(config, {**plan, "mode": "all"} if mode == "--all" else plan, False)["verdict"]
                    if ship:
                        gate_ship.ship(sha, types.SimpleNamespace(dry_run=False, config=machine), {**config, "ship": {}})
                    return verdict, core.git("rev-parse", "refs/heads/main", cwd=origin) == sha

                back = self.repo.commit("breaks it", {cause: "BAD", "src/a.py": "2"} if how != "never mended" else {cause: "BAD"})
                self.assertEqual(gated(back, "unit"), ("NEW-RED", False))
                if how == "never mended":
                    back = self.repo.commit("other parts", mending)
                else:
                    if isinstance(mending, str):
                        self.repo.git("mv", "tests/t_b.py", mending)
                    mended = self.repo.commit("mended", {cause: "good", **(mending if isinstance(mending, dict) else {})})
                    self.assertEqual(gated(mended), ("GREEN", False))
                    back = self.repo.commit("its cause is back", {cause: "BAD"})
                self.assertEqual(gated(back, ship=True), ("NEW-RED", False))
        self.assertEqual(core.git("rev-parse", "refs/heads/main", cwd=origin), start)
        for name, files, runs in (("mended for good", {cause: "good"}, 2), ("the next range", {"docs/y.md": "1"}, 0)):
            sha = self.repo.commit(name, files)
            self.assertEqual(gated(sha, ship=True), ("GREEN", True))
            self.assertEqual(len(json.loads((self.out / f"{sha[:8]}.json").read_text(encoding="utf-8"))["parts"]), runs)

    def test_a_document_or_another_test_file(self):
        by_files, plain = {**self.unit, "pick": None}, self.plain
        self.ships_no_red(
                ("a document is the cause, by files", by_files, "docs/x.md", {}, ""),
                ("a document is the cause, with a `pick`", self.unit, "docs/x.md", {}, ""),
                ("a document is the cause, only whole", plain, "docs/x.md", {}, ""),
                ("the red test file has another name", by_files, "lib/b.py", "tests/t_c.py", ""),
                ("the red test went into another file", by_files, "lib/b.py", {"tests/t_b.py": "", "tests/t_a.py": "b"}, ""))

    def test_a_part_with_another_name_or_split(self):
        never, plain = self.never, self.plain
        unit2 = {**plain, "name": "unit2"}
        halves = {**plain, "cmd": plain["cmd"] + " tests/t_a.py"}, {**never, "name": "half", "paths": ["half/*"], "cmd": (
            f'"{sys.executable}" -c "from pathlib import Path; raise SystemExit(\'BAD\' in Path(\'lib/b.py\').read_text())"')}
        self.ships_no_red(
                ("the red part has another name", plain, "lib/b.py", self.ci(unit2, never), ""),
                ("the same, by --all", plain, "lib/b.py", self.ci(unit2), "--all"),
                ("the red part was split, its cause in no `paths` of the half that has the test", plain, "lib/b.py", self.ci(*halves, never), ""),
                ("the same, never mended", plain, "lib/b.py", self.ci(*halves, never), "never mended"),
                ("another name, never mended", plain, "lib/b.py", self.ci(unit2, never), "never mended"))


if __name__ == "__main__":
    unittest.main()
