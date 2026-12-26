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
        ".fake/commands/a.md": "a\n", ".opencode/commands/a.md": "a\n", "web/opencode.json": "{}\n",
        "core/roles/roles.json": "{}\n", "db/schema.sql": "a\n", ".kit/kit.json": json.dumps({"engine": "fake", "fixed": ["db/*.sql"]})}
PY = BASE["api/tests/test_a.py"]
# name, {file: its new text, None: deleted}, (level, fixed), edited tests, tests gone
CASES = [
    ("a doc", {"docs/a.md": "b"}, ("read", False), [], []), ("a rule text", {"README.md": "b"}, ("read", False), [], []),
    ("a new doc", {"docs/b.md": "b"}, ("full", False), [], []), ("a deleted doc", {"docs/a.md": None}, ("read", False), [], []),
    ("logic", {"src/a.py": "b"}, ("full", False), [], []), ("the highest wins", {"src/a.py": "b", "docs/a.md": "b"}, ("full", False), [], []),
    ("models", {"core/roles/models.json": "{ }"}, ("full", True), [], []),
    ("models and a doc", {"core/roles/models.json": "{ }", "docs/a.md": "b"}, ("full", True), [], []),
    ("the levels themselves", {"core/guard/level.py": "b"}, ("full", True), [], []),
    ("roles", {"core/roles/roles.json": "{ }"}, ("full", True), [], []), ("the project's settings", {".kit/ci.json": "{}"}, ("full", True), [], []),
    ("the project's hooks", {".kit/profile.py": "a"}, ("full", True), [], []), ("the project's own guard", {"db/schema.sql": "b"}, ("full", True), [], []),
    ("an engine's plugin", {".fake/plugins/b.js": "b"}, ("full", True), [], []),
    ("the same folder for Windows", {".Fake/Plugins/c.js": "b"}, ("full", True), [], []),
    ("another spelling of a guard's name", {"core/branch/Merge.PY": "b"}, ("full", True), [], []),
    ("an agent file by hand", {".fake/agents/a.md": "b"}, ("full", True), [], []),
    ("a command", {".fake/commands/a.md": "b"}, ("full", True), [], []),
    ("a kit in the project's own files", {"tools/kit/a.py": "b"}, ("full", True), [], []),
    ("a test of that one gone", {"tools/kit/guard/tests/test_k.py": None}, ("full", True), ["tools/kit/guard/tests/test_k.py"], ["test_k"]),
    # tests
    ("a new test", {"tests/test_b.py": "def test_b(): pass"}, ("full", False), [], []),
    ("an edited test", {"api/tests/test_a.py": PY + "x = 1\n"}, ("full", False), ["api/tests/test_a.py"], []),
    ("a test gone", {"api/tests/test_a.py": PY.replace("test_two", "helper")}, ("full", True), ["api/tests/test_a.py"], ["test_two"]),
    ("a renamed test", {"api/tests/test_a.py": PY.replace("test_two", "test_too")}, ("full", True), ["api/tests/test_a.py"], ["test_two"]),
    ("a test in a comment", {"api/tests/test_a.py": PY.replace("def test_one", "# def test_one")}, ("full", True), ["api/tests/test_a.py"], ["test_one"]),
    ("a moved test", {"api/tests/test_a.py": None, "api/tests/test_z.py": PY}, ("full", False), ["api/tests/test_a.py"], []),
    ("two of one name, one gone", {"api/tests/test_a.py": PY.replace("test_two", "test_one"), "tests/test_c.py": "def test_two(): pass"},
     ("full", False), ["api/tests/test_a.py"], []),
    ("a file gone", {"api/tests/test_a.py": None}, ("full", True), ["api/tests/test_a.py"], ["test_one", "test_two"]),
    ("a file with no name gone", {"tests/test_none.py": None}, ("full", True), ["tests/test_none.py"], ["tests/test_none.py"]),
    ("a js check edited", {"web/a.spec.ts": JS.replace("/ab/.test('x')", "z")}, ("full", False), ["web/a.spec.ts"], []),
    ("js titles gone", {"web/a.spec.ts": "test('adds', f)\n// it('row %i', f)\n"}, ("full", True), ["web/a.spec.ts"],
     ["it's \\\"so\\\"", "row %i"]),
    ("a js file gone", {"web/a.spec.ts": None}, ("full", True), ["web/a.spec.ts"], ["adds", "it's \\\"so\\\"", "row %i"]),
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
        for name, files, want, edited, gone in CASES:
            with self.subTest(name):
                self.git(self.lane, "reset", "-q", "--hard", self.base)
                got = level.of(self.lane, self.base, head := self.commit(files))
                self.assertEqual([(got["level"], got["fixed"]), got["tests_edited"], got["tests_gone"], got["head"]],
                                 [want, edited, gone, head], got["why"])

    def test_what_opencode_loads_by_itself(self):
        """On the engine the projects have. Put into git as they are: the disk of Windows would write another name."""
        from engine import opencode
        with mock.patch.object(common, "engine", lambda: opencode):
            for path, want in (("OPENCO~1/skills/a.md", ("full", True)), ("web/.opencode", ("full", True)), (".opencode/agent/a.md", ("full", True)), (".opencode/Agents/a.md", ("full", True)),
                               (".OpenCode/mode/a.md", ("full", True)), (".opencode/commands/a.md", ("full", True)), ("web/.opencode/skills/x/notes.md", ("full", True)),
                               ("opencode.j\u017fon", ("full", True)), ("OpenCode.JSON", ("full", True)), ("web/opencode.json", ("full", True)),
                               ("docs/opencode.md", ("full", False)), ("docs/a.md", ("read", False))):
                with self.subTest(path):
                    self.git(self.lane, "reset", "-q", "--hard", self.base)
                    self.git(self.lane, "update-index", "--add", "--cacheinfo", f"100644,{self.git(self.lane, 'rev-parse', 'HEAD:src/a.py')},{path}")
                    self.git(self.lane, "commit", "-q", "-m", "x")
                    got = level.of(self.lane, self.base, self.git(self.lane, "rev-parse", "HEAD"))
                    self.assertEqual((got["level"], got["fixed"]), want, got["why"])

    def test_skips(self):
        """`tests_skipped`: (the file before, the file after, what is skipped now, what is gone)."""
        py = "import pytest\nimport unittest\n\n\n@deco\ndef test_a():\n    x()\n\n\nclass T(unittest.TestCase):\n    def setUp(self):\n        pass\n\n    def test_b(self):\n        y()\n\n    async def test_c(self):\n        z()\n"
        js = ("import { test, it } from 'x'\ntest('a', async ({ page }) => {\n  go(')')\n})\ndescribe('g', () => {\n  beforeEach(f)\n  it(\"b\", () => { 1 })\n"
              "  it.each([[1], [2]])('c %i', (n) => {})\n})\n")
        both, every = ["test_b", "test_c"], ["test_a", "test_b", "test_c"]
        rows = [("t/test_x.py", py, py.replace(old, new, 1), want, []) for old, new, want in (
            ("@deco", "@pytest.mark.skip", ["test_a"]), ("@deco", "@pytest.mark.skip(reason='x')", ["test_a"]), ("@deco", "@unittest.skipIf(x, 'y')", ["test_a"]), ("@deco", "@pytest.mark.xfail(strict=False)", ["test_a"]),
            ("@deco", "@pytest.mark.parametrize('n', [1, pytest.param(2, marks=pytest.mark.skip)])", ["test_a"]), ("@deco", "@deco\n@unittest.expectedFailure", ["test_a"]),
            ("    x()", "    pytest.skip('x')\n    x()", ["test_a"]), ("    x()", "    if slow:\n        pytest.skip('x')\n    x()", ["test_a"]), ("    x()", "    raise unittest.SkipTest('x')", ["test_a"]),
            ("        y()", "        self.skipTest('x')", ["test_b"]), ("class T", "@unittest.skip('x')\nclass T", both), ("    def setUp(self):\n        pass", "    def setUp(self):\n        self.skipTest('x')", both),
            ("class T(unittest.TestCase):", "class T(unittest.TestCase):\n    __test__ = False\n", both), ("\n\n@deco", "\npytestmark = pytest.mark.skip\n\n@deco", every), ("\n\n@deco", "\npytest.importorskip('x')\n\n@deco", every),
            # under a name of the file's own
            ("\n\n@deco", "\nWIN = pytest.mark.skipif(nt, reason='x')\n\n@WIN", ["test_a"]), ("\n\n@deco", "\nOFF = pytest.mark.skip\n\n@OFF", ["test_a"]),
             ("\n\n@deco", "\nWIN: object = pytest.mark.skipif(nt, reason='x')\n\n@WIN", ["test_a"]), ("\n\n@deco", "\nif nt:\n    WIN = pytest.mark.skip\nelse:\n    WIN = str\n\n@WIN", ["test_a"]), ("\n\n@deco", "\ntry:\n    import a\nexcept ImportError:\n    OFF = pytest.mark.skip\n\n@OFF", ["test_a"]),
             ("\n\n@deco", "\nWIN = pytest.mark.skipif(nt, reason='x')\nX = WIN\n\n@X", ["test_a"]), ("\n\n@deco", "\ndef needs(x):\n    return pytest.mark.skipif(x, reason='x')\n\n@needs(1)", ["test_a"]), ("\n\n@deco", "\nMARKS = [pytest.mark.skip]\npytestmark = MARKS\n\n@deco", every),
            ("\n\n@deco", "\nWIN = WIN.skipper(WIN)\n\n@WIN", []), ("\n\n@deco", "\nimport pytest as pt\npt.skip('x', allow_module_level=True)\n\n@deco", every),
            ("@deco\ndef test_a():\n    x()\n", "'''\n@deco\ndef test_a():\n    x()\n'''\n", ["test_a"]), ("@deco\ndef test_a():\n    x()\n", "if False:\n    def test_a():\n        x()\n", ["test_a"]),
            ("import pytest\n", "import pytest\nfrom pytest import skip\n", []), ("    x()", "    tokens.skip(1)\n    x()", []), ("@deco", "@deco\n@skipper.one", []), ("    x()", "    # pytest.skip('x')\n    x('@pytest.mark.skip')", []))]
        rows += [("t/a.spec.ts", js, js.replace(old, new, 1), want, []) for old, new, want in (
            ("test('a'", "test.skip('a'", ["a"]), ("test('a'", "test.fixme('a'", ["a"]), ("test('a'", "test.todo('a'", ["a"]), ("test('a',", "test('a', { skip: true },", ["a"]), ("test('a',", "test('a', { skip: ci },", ["a"]),
            ("test('a',", "test('a', { skip: false, tag: 'skip: true' },", []), ("  go(", "  test.skip()\n  go(", ["a"]), ("  go(", "  test.skip(slow, 'it is slow')\n  go(", ["a"]), ("  go(", "  if (ci) this.skip()\n  go(", ["a"]), ("  go(", "  testInfo.skip()\n  go(", ["a"]), ("  go(", "  test.info().skip(ci, 'x')\n  go(", ["a"]),
            ("describe('g'", "describe.skip('g'", ["b", "c %i"]), ("describe('g'", "test.describe.fixme('g'", ["b", "c %i"]), ("describe('g'", "xdescribe('g'", ["b", "c %i"]), ("describe('g'", "describe.skipIf(ci)('g'", ["b", "c %i"]),
            ("  beforeEach(f)", "  test.skip(({ browser }) => browser === 'x', 'why')", ["b", "c %i"]), ("it.each", "it.skip.each", ["c %i"]), ("it(\"b\"", "it.only(\"b\"", ["a", "c %i"]), ("describe('g'", "describe.only('g'", ["a"]),
            ("import", "test.skip(ci, 'x')\nimport", ["a", "b", "c %i"]), ("  it(\"b\", () => { 1 })", "  /*\n  it(\"b\", () => { 1 })\n  */", ["b"]), ("  go(", "  // test.skip()\n  go('test.skip()', /it.skip('/, ", []), ("  go(", "  list.skip()\n  test.step('x', f)\n  go(", []))]
        rows += [("t/test_x.py", py, py.replace("def test_a", "# def test_a"), ["test_a"], ["test_a"]), ("t/a.spec.ts", js, js.replace("  it(\"b\"", "  // it(\"b\""), ["b"], ["b"]),
                 ("t/a.spec.ts", js, js.replace("  it(\"b\"", "  xit(\"b\""), ["b"], ["b"]), ("t/a.spec.ts", js, js.replace("  it(\"b\", () => { 1 })", "  /* it(\"b\", () => { 1 }) */"), ["b"], ["b"]), ("t/test_x.py", py, py.replace("test_a", "other"), [], ["test_a"]),
                 # skipped before too; run again; and a new test that is skipped lost nothing
                 ("t/test_x.py", py.replace("@deco", "@pytest.mark.skip"), py.replace("@deco", "@pytest.mark.skip(reason='why')"), [], []), ("t/test_x.py", py.replace("@deco", "@pytest.mark.skip"), py, [], []),
                 ("t/test_x.py", py.replace("@deco", "@pytest.mark.skipif(a, reason='b')"), py.replace("@deco", "@pytest.mark.skip"), ["test_a"], []), ("t/a.spec.ts", js.replace("test('a'", "test.skip('a'"), js, [], []),
                 ("t/test_x.py", py, py + "\n\n@pytest.mark.skip\ndef test_new():\n    pass\n", [], []), ("t/a.spec.ts", js, js + "it.skip('new', f)\n", [], []),
                 # no Python that this one can read
                 ("t/test_x.py", py + "\nprint 1\n", py.replace("@deco", "@pytest.mark.skip") + "\nprint 1\n", ["test_a"], [])]
        for path, before, after, off, gone in rows:
            with self.subTest(path, after=after):
                self.assertNotEqual(before, after)
                # git's answer by hand, the whole file out and in again: two commits a row took four minutes on Windows
                diff = f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n" + "".join(
                    f"{sign}{x}\n" for sign, text in (("-", before), ("+", after)) for x in text.split("\n"))
                with mock.patch.object(level.common, "git", return_value=diff):
                    got = level._lost(self.lane, "a", "b", {"tests": []}, [])
                self.assertEqual(got, (gone, off))
        # by git: from one file to another, and there it is skipped
        base = self.commit({"t/test_x.py": py})
        got = level.of(self.lane, base, self.commit({"t/test_x.py": None, "t/test_y.py": py.replace("@deco", "@pytest.mark.skip")}))
        self.assertEqual((got["tests_skipped"], got["tests_gone"], got["why"][0], got["level"], got["fixed"]),
                         (["test_a"], [], "a test is skipped", "full", True))

    def test_what_switches_tests_off_from_beside_them(self):
        """(the file, before, after, is it said): a `conftest.py` by its statements, the runner's settings by their part about tests."""
        hook = "def pytest_collection_modifyitems(items):\n    for x in items:\n        x.add_marker(%s)\n"
        for path, before, after, said in [
                ("t/conftest.py", "", "collect_ignore = ['test_a.py']\n", True), ("conftest.py", "collect_ignore = [\n    'a.py',\n]\n", "collect_ignore = [\n    'a.py',\n    'b.py',\n]\n", True),
                ("t/conftest.py", hook % "slow", hook % "pytest.mark.skip", True), ("t/conftest.py", "", "@pytest.fixture\ndef db():\n    pytest.skip('no server')\n", True),
                ("t/conftest.py", hook % "pytest.mark.skip", "A = 1\n\n\n# why\n" + hook % "pytest.mark.skip", False), ("t/conftest.py", "collect_ignore = ['a.py']\n", "", False),
                ("t/conftest.py", "", "# skip\nA = 1\n", False), ("t/conftest.py", "", "collect_ignore = ['a.py'\n", True), ("t/helper.py", "", "collect_ignore = ['a.py']\n", False),
                ("pyproject.toml", "[x]\n", "[x]\naddopts = '--ignore=t'\n", True), ("pyproject.toml", "[x]\n", "[x]\ndeps = ['skip']\n", False),
                ("web/vitest.config.ts", "a\n", "a\nexclude: ['b'],\n", True), ("web/vite.config.ts", "a\n", "a\nexclude: ['b'],\n", False)]:
            with self.subTest(path, after=after):
                self.assertEqual(level.skips.switches(path, lambda: before, lambda: after), said)
        hook = "def pytest_collection_modifyitems(items):\n    %s\n"
        vitest = "export default defineConfig({\n  test: {\n    exclude: [\n      'a.test.ts',\n%s    ],\n  },\n})\n"
        vite = "import { defineConfig } from 'vite';\nconst off = [%s];\nconst port = %s;\nexport default defineConfig({\n  server: { port },%s\n});\n"
        its = " // why\n  test: { exclude: off, environment: 'node' },"
        scripts = '{"scripts": {"test": "vitest run%s", "build": "vite build%s"%s}}'
        for name, path, before, after, said in [
                ("vitest, a line added to a list", "web/vitest.config.ts", vitest % "", vitest % "      'b.test.ts',\n", True),
                ("vitest, a comment and other spaces", "web/vitest.config.ts", vitest % "", "// why\n" + (vitest % "").replace("  ", "    "), False),
                ("Playwright, a line added to a list", "web/playwright.config.ts", "testIgnore: [\n  'a',\n],\n", "testIgnore: [\n  'a',\n  'b',\n],\n", True),
                ("Playwright, a second file of settings", "web/playwright.frames.config.ts", "grep: /a/", "grep: /b/", True),
                ("vitest, fewer by choice", "web/vitest.config.ts", "include: ['**/*.test.ts'],\n", "include: ['src/a.test.ts'],\n", True),
                ("vitest in vite's file", "web/vite.config.ts", "test: { exclude: [] },\n", "test: { exclude: ['b.test.ts'] },\n", True),
                ("there by a name", "web/vite.config.ts", vite % ("", 1, its), vite % ("'b.test.ts'", 1, its), True),
                ("there, what is not about tests", "web/vite.config.ts", vite % ("", 1, its), vite % ("", 2, its), False), ("there, a comment", "web/vite.config.ts", vite % ("", 1, its), vite % ("", 1, its.replace("why", "how")), False),
                ("there, all of it gone", "web/vite.config.ts", vite % ("", 1, its), vite % ("", 1, ""), True), ("vite without tests", "web/vite.config.ts", vite % ("", 1, ""), vite % ("'x'", 2, ""), False),
                ("pytest -m", "pytest.ini", "[pytest]\naddopts = -q\n", "[pytest]\naddopts = -q -m \"not slow\"\n", True),
                ("pytest -k", "pyproject.toml", "addopts = '-q'\n", "addopts = '-q -k \"not login\"'\n", True),
                ("pytest -k in its section", "pyproject.toml", "[tool.pytest.ini_options]\naddopts = '-q'\n", "[tool.pytest.ini_options]\naddopts = '-q -k \"not login\"'\n", True),
                ("another section", "pyproject.toml", "[tool.pytest.ini_options]\nx = 1\n[project]\nversion = '1'\n", "[tool.pytest.ini_options]\nx = 1\n# why\n[project]\nversion = '2'\n", False),
                ("what the tests need", "pyproject.toml", "[tool.poetry.group.test.dependencies]\nx = 1\n", "[tool.poetry.group.test.dependencies]\nx = 2\n", False),
                ("a line added to a value", "pytest.ini", "[pytest]\nnorecursedirs =\n  a\n", "[pytest]\nnorecursedirs =\n  a\n  b\n", True),
                ("a line taken out", "pytest.ini", "[pytest]\ntestpaths =\n  a\n  b\n", "[pytest]\ntestpaths =\n  a\n", True), ("the file gone", "pytest.ini", "[pytest]\npython_files = check_*.py\n", "", True),
                ("a hook that keeps some", "conftest.py", "", hook % "items[:] = [x for x in items if 'login' not in x.name]", True), ("a hook that keeps none", "conftest.py", "", hook % "items.clear()", True),
                ("by a function that the hook calls", "conftest.py", "def f(x):\n    pass\n\n\n" + hook % "f(items)", "def f(x):\n    x.clear()\n\n\n" + hook % "f(items)", True),
                ("a function that no hook calls", "conftest.py", "def f(x):\n    pass\n\n\n" + hook % "g(items)", "def f(x):\n    x.clear()\n\n\n" + hook % "g(items)", False),
                ("a hook from elsewhere", "conftest.py", "", "from hooks import pytest_ignore_collect\n", True), ("one more import", "conftest.py", "import os\n" + hook % "os.x(items)", "import json, os\n" + hook % "os.x(items)", False),
                ("a fixture", "conftest.py", hook % "g(items)", hook % "g(items)" + "@pytest.fixture\ndef db():\n    return 1\n", False), ("the hook gone, all run", "conftest.py", hook % "items.clear()", "", False),
                ("a hook gone that brought tests", "conftest.py", "def pytest_collect_file(parent, file_path):\n    return Y.from_parent(parent, path=file_path)\n", "", True),
                ("jest", "web/package.json", "{}\n", '{"jest": {"testPathIgnorePatterns": ["b"]}}\n', True), ("the command that runs them", "package.json", scripts % ("", "", ""), scripts % (" src/a", "", ""), True),
                ("other commands, and one more", "package.json", scripts % ("", "", ""), scripts % ("", " -x", ', "e2e": "playwright test"'), False), ("a package", "package.json", '{"devDependencies": {"jest": "1"}}', '{"devDependencies": {"jest": "2"}}', False)]:
            with self.subTest(name):
                self.assertEqual(level.skips.switches(path, lambda: before, lambda: after), said)
        base = self.commit({"t/test_x.py": "def test_a(): pass\n"})
        got = level.of(self.lane, base, self.commit({"t/conftest.py": "collect_ignore = ['test_x.py']\n"}))
        self.assertEqual((got["tests_skipped"], got["level"], got["fixed"], got["why"][0]), (["t/conftest.py"], "full", True, "a test is skipped"))
        base = self.commit({"pytest.ini": "[pytest]\npython_files = check_*.py\n"})
        self.assertEqual(level.of(self.lane, base, self.commit({"pytest.ini": None}))["tests_skipped"], ["pytest.ini"])  # its tests have names that nothing else finds

    def test_settings_that_git_does_not_show(self):
        """It fails or runs out of time, on either side: a word, never "nothing is switched off"."""
        base = self.commit({"conftest.py": "collect_ignore = ['a.py']\n"})
        head, run = self.commit({"conftest.py": "collect_ignore = ['a.py', 'b.py']\n"}), common.run
        for commit in base, head:
            def broken(args, *more, **how):
                late = f"{commit}:conftest.py" in args
                return subprocess.CompletedProcess(args, 124, "", "stopped after 60 s") if late else run(args, *more, **how)
            with self.subTest(commit), mock.patch.object(common, "run", broken), self.assertRaisesRegex(common.Refused, "conftest.py: stopped after 60 s"):
                level.of(self.lane, base, head)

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

    def test_code_that_changed_and_no_test_did(self):
        for name, files, want in [
                ("code", {"src/a.py": "b", "web/new.tsx": "b", "docs/a.md": "b"}, ["src/a.py", "web/new.tsx"]), ("with a test", {"src/a.py": "b", "tests/test_b.py": "x"}, []),
                ("with what a test stands on", {"src/a.py": "b", "tests/world.py": "x"}, []), ("a test in another language", {"src/a.go": "b", "src/a_test.go": "b"}, []),
                ("text, settings and hooks", {"docs/a.md": "b", ".kit/profile.py": "a", ".fake/plugins/b.js": "b", "data.json": "{}"}, []),
                ("a word that only looks like one", {"src/latest.py": "b", "src/contest/a.py": "b"}, ["src/contest/a.py", "src/latest.py"]), ("the kit's copy", {"tools/kit/a.py": "b"}, [])]:
            with self.subTest(name):
                self.git(self.lane, "reset", "-q", "--hard", self.base)
                self.assertEqual(level.of(self.lane, self.base, self.commit(files))["no_test"], want)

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
                ([], "LEVEL x read"), (["--raise", "read"], "LEVEL x full"), (["--lower", "read", "--why", "b"], "LEVEL x read")):
            self.assertIn(want, self.kit("x", *args), args)
        self.assertEqual(common.read(file)["lowered"]["why"], "b")
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.kit("x", "--lower", "quick", "--why", "nobody reads that one")
        common.write(file, {**common.read(file), "level": "quick", "lowered": {"level": "quick", "why": "an older kit", "at": "2026-12-22T10:00:00"}})
        self.assertIn("LEVEL x full", self.kit("x"))
        self.commit({"src/a.py": "c"})
        self.assertIn("LEVEL x full", self.kit("x"), "a lower is gone with the next commit")
        self.assertIsNone(common.read(file)["lowered"])
        self.git(self.lane, "reset", "-q", "--hard", self.base)
        self.commit({"docs/a.md": "b"})
        self.assertIn("LEVEL x read", self.kit("x"))
        self.assertEqual(common.read(file)["raised"]["level"], "read", "the raise to read stays")
        self.assertIn("is not lower", self.kit("x", "--lower", "read", "--why", "a"))
        head = self.commit({"api/tests/test_a.py": None})
        self.assertEqual(self.kit("x"), f"LEVEL x full fixed=yes head={head[:12]}\n  test edited: api/tests/test_a.py\n"
                                        "  test gone: test_one\n  test gone: test_two\n")
        self.assertIn("nobody lowers x: a test is gone", self.kit("x", "--lower", "read", "--why", "a"))
        self.git(self.lane, "reset", "-q", "--hard", self.base)
        self.commit({"docs/a.md": "b"})
        for args, want in (["--raise", "full", "--why", "a guard in disguise"], "full"), (["--lower", "read", "--why", "b"], "read"), (["--raise", "read"], "full"):
            self.assertIn(f"LEVEL x {want}", self.kit("x", *args), args)  # `kit ready` raises to read by itself, for `Covers:`
        self.commit({"docs/a.md": "c"})
        self.assertIn("LEVEL x full", self.kit("x"))
        self.assertEqual(common.read(file)["raised"]["why"], "a guard in disguise")
        self.commit({"core/roles/models.json": "{ }"})
        self.assertIn("nobody lowers x: core/roles/models.json", self.kit("x", "--lower", "read", "--why", "names and prices"))


if __name__ == "__main__":
    unittest.main()
