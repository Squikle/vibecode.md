"""`kit level`: one table of changes, the level each gets, and the raise and the lower."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CORE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CORE))
import common  # noqa: E402
from guard import cli, level  # noqa: E402

JS = "test('adds', () => {\n  expect(1)\n})\nit(\n  \"it's \\\"so\\\"\", f)\nif (/ab/.test('x')) y()\ntest.each([[1], [2]])('row %i', f)\n"
BASE = {".gitignore": ".work/\n", "src/a.py": "a = 1\n", "docs/a.md": "a\n", "README.md": "a\n", "api/tests/test_a.py":
        "def test_one():\n    pass\n\n\nclass T:\n    async def test_two(self):\n        pass\n", "web/a.spec.ts": JS,
        "tests/test_none.py": "import x\n", "tools/kit/a.py": "a\n", "tools/kit/guard/tests/test_k.py": "def test_k(): pass\n",
        ".fake/plugins/a.js": "a\n", ".fake/agents/a.md": "a\n", "core/roles/models.json": "{}\n", "core/guard/level.py": "a\n",
        "core/roles/roles.json": "{}\n", "db/schema.sql": "a\n", ".kit/kit.json": json.dumps({"engine": "fake", "fixed": ["db/*.sql"]})}
PY = BASE["api/tests/test_a.py"]
SYNC = "KIT 3 in sync"
# name, {file: its new text, None: deleted}, what `kit status` says, (level, fixed), edited tests, tests gone
CASES = [
    ("a doc", {"docs/a.md": "b"}, "", ("read", False), [], []), ("a rule text", {"README.md": "b"}, "", ("read", False), [], []),
    ("a new doc", {"docs/b.md": "b"}, "", ("full", False), [], []), ("a deleted doc", {"docs/a.md": None}, "", ("read", False), [], []),
    ("logic", {"src/a.py": "b"}, "", ("full", False), [], []), ("the highest wins", {"src/a.py": "b", "docs/a.md": "b"}, "", ("full", False), [], []),
    ("models", {"core/roles/models.json": "{ }"}, "", ("quick", False), [], []),
    ("models and a doc", {"core/roles/models.json": "{ }", "docs/a.md": "b"}, "", ("read", False), [], []),
    ("the levels themselves", {"core/guard/level.py": "b"}, "", ("full", True), [], []),
    ("roles", {"core/roles/roles.json": "{ }"}, "", ("full", True), [], []), ("the project's settings", {".kit/ci.json": "{}"}, "", ("full", True), [], []),
    ("the project's hooks", {".kit/profile.py": "a"}, "", ("full", True), [], []), ("the project's own guard", {"db/schema.sql": "b"}, "", ("full", True), [], []),
    ("an engine's plugin", {".fake/plugins/b.js": "b"}, "", ("full", True), [], []),
    ("the same folder for Windows", {".Fake/Plugins/c.js": "b"}, "", ("full", True), [], []),
    ("another spelling of a guard's name", {"core/branch/Merge.PY": "b"}, "", ("full", True), [], []),
    ("an agent file by hand", {".fake/agents/a.md": "b"}, "", ("full", True), [], []),
    *[(f"kit copy: {said or 'nothing'}", {"tools/kit/a.py": "b"}, said, want, [], []) for said, want in (
        (SYNC, ("quick", False)), ("KIT 3 behind 4", ("quick", False)), ("KIT 3 behind 3-abcdef0", ("quick", False)),
        ("KIT 3 not proven: the kit's folder is not known here", ("full", True)), ("KIT edited: a.py", ("full", True)),
        ("KIT 3 in sync!1", ("full", True)), ("not built", ("full", True)), ("", ("full", True)))],
    ("a kit test gone, proven", {"tools/kit/guard/tests/test_k.py": None}, SYNC, ("quick", False), [], []),
    ("a kit test gone, not proven", {"tools/kit/guard/tests/test_k.py": None}, "", ("full", True), ["tools/kit/guard/tests/test_k.py"], ["test_k"]),
    ("proven kit, and logic", {"tools/kit/a.py": "b", "src/a.py": "b"}, SYNC, ("full", False), [], []),
    # tests
    ("a new test", {"tests/test_b.py": "def test_b(): pass"}, "", ("full", False), [], []),
    ("an edited test", {"api/tests/test_a.py": PY + "x = 1\n"}, "", ("full", False), ["api/tests/test_a.py"], []),
    ("a test gone", {"api/tests/test_a.py": PY.replace("test_two", "helper")}, "", ("full", True), ["api/tests/test_a.py"], ["test_two"]),
    ("a renamed test", {"api/tests/test_a.py": PY.replace("test_two", "test_too")}, "", ("full", True), ["api/tests/test_a.py"], ["test_two"]),
    ("a test in a comment", {"api/tests/test_a.py": PY.replace("def test_one", "# def test_one")}, "", ("full", True), ["api/tests/test_a.py"], ["test_one"]),
    ("a moved test", {"api/tests/test_a.py": None, "api/tests/test_z.py": PY}, "", ("full", False), ["api/tests/test_a.py"], []),
    ("two of one name, one gone", {"api/tests/test_a.py": PY.replace("test_two", "test_one"), "tests/test_c.py": "def test_two(): pass"}, "",
     ("full", False), ["api/tests/test_a.py"], []),
    ("a file gone", {"api/tests/test_a.py": None}, "", ("full", True), ["api/tests/test_a.py"], ["test_one", "test_two"]),
    ("a file with no name gone", {"tests/test_none.py": None}, "", ("full", True), ["tests/test_none.py"], ["tests/test_none.py"]),
    ("a js check edited", {"web/a.spec.ts": JS.replace("/ab/.test('x')", "z")}, "", ("full", False), ["web/a.spec.ts"], []),
    ("js titles gone", {"web/a.spec.ts": "test('adds', f)\n// it('row %i', f)\n"}, "", ("full", True), ["web/a.spec.ts"],
     ["it's \\\"so\\\"", "row %i"]),
    ("a js file gone", {"web/a.spec.ts": None}, "", ("full", True), ["web/a.spec.ts"], ["adds", "it's \\\"so\\\"", "row %i"]),
]


class Level(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.main, self.lane = Path(tmp.name).resolve() / "pro ject", Path(tmp.name).resolve() / "la ne"
        self.main.mkdir()
        self.git(self.main, "init", "-q", "-b", "main")
        self.base = self.commit(BASE, self.main)
        self.git(self.main, "worktree", "add", "-q", "-b", "x", str(self.lane))
        os.chdir(self.main)
        status = Path(tmp.name) / "status.py"  # stands in for `kit.py`: its answer and its exit code from two files
        status.write_text("import pathlib, sys\nt = pathlib.Path(__file__).with_name('said').read_text()\n"
                          "assert sys.argv[1] == 'status', sys.argv\nprint(t.split('!')[0]); sys.exit(int((t + '!0').split('!')[1]))")
        self.said = status.with_name("said")
        patch = mock.patch.object(common, "kit_cmd", lambda: [sys.executable, "-I", str(status)])
        patch.start()
        self.addCleanup(patch.stop)

    def git(self, at, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false", *args], cwd=at,
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files, at=None):
        at = at or self.lane
        for name, text in files.items():
            if text is None:
                (at / name).unlink()
            else:
                (at / name).parent.mkdir(parents=True, exist_ok=True)
                (at / name).write_bytes(text.encode())
        self.git(at, "add", "-A")
        self.git(at, "commit", "-q", "-m", "x")
        return self.git(at, "rev-parse", "HEAD")

    def test_table(self):
        for name, files, said, want, edited, gone in CASES:
            with self.subTest(name):
                self.git(self.lane, "reset", "-q", "--hard", self.base)
                self.said.write_text(said)
                got = level.of(self.lane, self.base, head := self.commit(files))
                self.assertEqual([(got["level"], got["fixed"]), got["tests_edited"], got["tests_gone"], got["head"]],
                                 [want, edited, gone, head], got["why"])
        self.said.write_text(SYNC)
        self.git(self.lane, "reset", "-q", "--hard", self.base)
        head = self.commit({"tools/kit/a.py": "c"})
        (self.lane / "tools/kit/new.py").write_text("x")
        self.assertTrue(level.of(self.lane, self.base, head)["fixed"], "`kit status` read other files than the head's")
        (self.lane / "tools/kit/new.py").unlink()
        self.assertFalse(level.of(self.lane, self.base, head)["fixed"])
        self.commit({"docs/a.md": "c"})
        self.assertTrue(level.of(self.lane, self.base, head)["fixed"], "`kit status` read another commit")

    def test_each_file_of_the_guard_is_named(self):
        fixed = json.loads((CORE / "guard" / "levels.json").read_text(encoding="utf-8"))["fixed"]
        have = {f"core/guard/{p.name}" for p in (CORE / "guard").iterdir() if p.is_file() and p.suffix != ".md"}
        self.assertEqual(have, {x for x in fixed if x.startswith("core/guard/")})

    def kit(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                self.assertEqual(cli.main(["level", *args]), 0)
            except common.Refused as e:
                return str(e)
        return out.getvalue()

    def test_command(self):
        file = common.work() / "x" / "level.json"
        self.assertIn("no open batch x", self.kit("x"))
        common.write(file.with_name("batch.json"), {"id": "x", "kind": "build", "plan": None, "title": "t", "branch": "x", "base": self.base,
                                                    "tree": self.lane.as_posix(), "touch": [], "at": "2026-12-22T10:00:00"})
        self.assertIn("no commit of its own", self.kit("x"))
        head = self.commit({"api/tests/test_a.py": PY + "x = 1\n"})
        self.assertEqual(self.kit("x"), f"LEVEL x full fixed=no head={head[:12]}\n  test edited: api/tests/test_a.py\n")
        for args, want in (  # one after the other
                (["--lower", "read"], "needs its reason"), (["--lower", "read", "--why", "a word"], "LEVEL x read fixed=no"),
                ([], "LEVEL x read"), (["--lower", "quick", "--why", "b"], "LEVEL x quick"),
                (["--raise", "read"], "LEVEL x full"), (["--lower", "quick", "--why", "b"], "LEVEL x quick")):
            self.assertIn(want, self.kit("x", *args), args)
        self.assertEqual(common.read(file)["lowered"]["why"], "b")
        self.commit({"src/a.py": "c"})
        self.assertIn("LEVEL x full", self.kit("x"), "a lower is gone with the next commit")
        self.assertIsNone(common.read(file)["lowered"])
        self.git(self.lane, "reset", "-q", "--hard", self.base)
        self.commit({"core/roles/models.json": "{ }"})
        self.assertIn("LEVEL x read", self.kit("x"), "the raise to read stays")
        self.assertIn("is not lower", self.kit("x", "--lower", "read", "--why", "a"))
        head = self.commit({"api/tests/test_a.py": None})
        self.assertEqual(self.kit("x"), f"LEVEL x full fixed=yes head={head[:12]}\n  test edited: api/tests/test_a.py\n"
                                        "  test gone: test_one\n  test gone: test_two\n")
        self.assertIn("nobody lowers x: a test is gone", self.kit("x", "--lower", "read", "--why", "a"))


if __name__ == "__main__":
    unittest.main()
