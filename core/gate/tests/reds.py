"""The project of the tests on red parts (`test_red*.py`): made once for a file and copied for each test."""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import mock

from test_gate import Base, Repo, core, gate, gate_reds, gate_ship

RUN = """import sys
from pathlib import Path
files = sys.argv[2:] or sorted(f.as_posix() for f in Path("tests").glob("t_*.py"))
log = Path(sys.argv[1]) / "ran.txt"  # the test's main folder: one line a run, the files it ran
log.write_text((log.read_text() if log.exists() else "") + " ".join(files) + "\\n")
out = Path(".work/junit/u.xml")
out.parent.mkdir(parents=True, exist_ok=True)
bad = [f for f in files if "bad" in Path(f).read_text()]
out.write_text("<testsuite>" + "".join(f'<testcase classname="t" name="{f}" file="{f}">'
               + ("<failure>boom</failure>" if f in bad else "") + "</testcase>" for f in files) + "</testsuite>")
sys.exit(1 if bad else 0)
"""


class Reds(Base):
    """`red.txt`, or a `lib/b.py` that says BAD, makes `t_b.py` of `unit` red."""

    @classmethod
    def setUpClass(cls):
        cls.ready = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.ready, True)
        repo = Repo(cls.ready)
        text = RUN.replace('if "bad" in Path(f).read_text()', 'if "t_b" in f and ("BAD" in Path("lib/b.py").read_text() '
                           'or (Path(sys.argv[1]) / "red.txt").exists())').replace("<failure>boom", "<failure>tests/t_b.py:1 boom")
        repo.commit("root", {"run.py": text, "src/a.py": "1", "lib/b.py": "1", "tests/t_a.py": "", "tests/t_b.py": "",
                             "map.json": '{"map": [{"paths": ["src/*"], "tests": ["tests/t_a.py"]}]}'})
        repo.git("checkout", "-q", "-b", "lane")

    def setUp(self):
        super().setUp()
        shutil.copytree(self.ready, self.main, dirs_exist_ok=True)
        self.repo, self.red, self.out = Repo(self.main, new=False), self.main / "red.txt", core.out_dir(self.config)
        run = f'"{sys.executable}" -I run.py "{self.main}"'
        self.unit = {"name": "unit", "cmd": run, "files_cmd": run + " {files}", "match": ["tests/t_*.py"], "pick": "map.json",
                     "junit": ".work/junit/u.xml", "paths": ["src/*"], "light": True, "timeout": 5}
        lint = {"name": "lint", "cmd": f'"{sys.executable}" -c ""', "paths": ["lib/*"], "light": True, "timeout": 5}
        self.config = {**self.config, "name": "dev", "parts": [self.unit, lint], "remote": None, "stop_reds": 0}
        self.here = os.getcwd()
        for at, name, says in ((gate_reds, "load_known", []), (gate.skips, "listed", set())):  # the kit's own project's
            hook = mock.patch.object(at, name, lambda says=says: says)
            hook.start(), self.addCleanup(hook.stop)
        os.chdir(self.main)

    def tearDown(self):
        os.chdir(self.here)
        super().tearDown()

    def gate(self, sha: str, base: str = "main", parts=None, only=None) -> str:
        return gate.do_run(self.config, gate.build_plan(self.config, sha, base, parts, only), False)["verdict"]

    def passes(self, sha: str) -> bool:
        """What the merge asks; `status`, which asks as `ship` does, must say the same."""
        path = self.out / f"{sha[:8]}.json"
        result = json.loads(path.read_text(encoding="utf-8"))
        merge = result["verdict"] in core.SHIPPABLE and core.ended(self.out / sha[:8], path)
        self.assertEqual(merge, gate_ship.status(self.config, sha)[1] == 0 and result["verdict"] in core.SHIPPABLE)
        return merge

    def ran(self) -> list[str]:
        return (self.main / "ran.txt").read_text().splitlines()

    def whole(self) -> bool:
        return self.ran()[-1] == "tests/t_a.py tests/t_b.py"
