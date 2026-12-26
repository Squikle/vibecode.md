"""`kit prove`: tests before and after, checks taken out, the same text elsewhere; the job's folder stays as it is."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pack" / "tests"))
from one_job import CORE, Project, common  # noqa: E402
from gate import lock  # noqa: E402
from pack import change  # noqa: E402
from pack import cli as pack  # noqa: E402
from prove import cli, copies, found, runs  # noqa: E402

HALF, WHOLE = "def double(x):\n    return x\n", "def double(x):\n    return x + x\n"
HEAD = "import unittest\n\nfrom m import double\n\n\nclass T(unittest.TestCase):\n"
OLD = HEAD + "    def test_old(self):\n        self.assertEqual(double(0), 0)\n"
NEW = OLD + """
    def test_double(self):
        for x, y in [(0, 0), (2, 4)]:
            with self.subTest(x=x):
                self.assertEqual(double(x), y)

    def test_right_before(self):
        self.assertEqual(double(0), 0)

    def test_wrong(self):
        self.assertEqual(double(2), 5)

    @unittest.skip("too slow")
    def test_off(self):
        self.assertEqual(double(1), 3)
"""
FRESH = "import unittest\n\n\nclass N(unittest.TestCase):\n    def test_one(self):\n        from n import ONE\n        self.assertEqual(ONE, 1)\n"
IMPORTS = "import unittest\nfrom n import ONE\n\n\nclass I(unittest.TestCase):\n    def test_it(self):\n        self.assertEqual(ONE, 1)\n"
VITEST = """import fs from 'node:fs'; import path from 'node:path'; import { pathToFileURL } from 'node:url'
const out = process.argv.find(x => x.startsWith('--outputFile=')).slice(13), testResults = []
fs.mkdirSync('node_modules/.cache', { recursive: true }); fs.writeFileSync('node_modules/.cache/x', 'x')
let each, last, cases
globalThis.it = (title, run) => cases.push([title, run]); globalThis.describe = (_, run) => run(); globalThis.beforeEach = run => { each = run }; globalThis.afterAll = run => { last = run }
globalThis.it.each = list => (title, run) => list.forEach(x => cases.push([title.replace('%s', x), () => run(x)]))
for (const name of fs.readdirSync('src', { recursive: true }).map(x => path.resolve('src', x)).filter(x => x.replaceAll('\\\\', '/').includes(process.argv[3]))) {
let message = '', rows = []
each = last = () => {}, cases = []
try { await import(pathToFileURL(name)) } catch (e) { message = e.message }
for (const [title, run] of cases) try { each(); run(); rows.push({ title, status: 'passed', failureMessages: [] }) } catch (e) { rows.push({ title, status: 'failed', failureMessages: [e.code == 'ERR_ASSERTION' ? e.stack : e.message] }) }
try { last() } catch (e) { message = e.message }
testResults.push({ name, status: message || rows.some(r => r.status == 'failed') ? 'failed' : 'passed', message, assertionResults: rows }) }
fs.writeFileSync(out, JSON.stringify({ testResults }))
"""


class Prove(Project):
    def setUp(self):
        super().setUp()
        self.tmp = self.temp / "tmp"
        self.tmp.mkdir()
        for name in ("TMPDIR", "TEMP", "TMP"):
            patch = mock.patch.dict(os.environ, {name: str(self.tmp)})
            patch.start(), self.addCleanup(patch.stop)
        copies.tempfile.tempdir = None
        self.addCleanup(setattr, copies.tempfile, "tempdir", None)

    def prove(self, code=0):
        got, said = self.call(cli.main, "prove", "job")
        self.assertEqual(got, code, said)
        self.assertEqual([x.name for x in self.tmp.iterdir()], [], "the copies are gone")
        return said, self.record("job/prove.json") if not code else None

    def outcomes(self, rec):
        return {t["test"].split("::", 1)[1]: (t["before"], t["after"]) for t in rec["tests"]}

    def test_each_new_test_before_and_after(self):
        self.job({"src/m.py": HALF, "tests/test_m.py": OLD}, {"src/m.py": WHOLE, "src/n.py": "ONE = 1\n", "tests/test_m.py": NEW, "tests/test_n.py": FRESH,
                                                            "tests/test_i.py": IMPORTS, "tests/test_torn.py": "def test_x(:\n", "tests/x_test.go": "func TestGo(t *testing.T) {\n}\n"})
        said, rec = self.prove()
        lacks = "ModuleNotFoundError: No module named 'n'"
        self.assertEqual(self.outcomes(rec), {
            "T.test_double": ("red: AssertionError: 2 != 4", "green"), "T.test_right_before": ("green", "green"),
            "T.test_wrong": ("red: AssertionError: 2 != 5", "red: AssertionError: 4 != 5"), "T.test_off": ("not run: skipped, too slow",) * 2,
            "N.test_one": (f"red: {lacks}", "green"), "I.test_it": (f"red: it did not begin: {lacks}", "green"), "TestGo": ("not run: `kit prove` runs Python tests and vitest",) * 2})
        self.assertEqual((rec["head"], rec["base"], rec["unread"]), (self.head, self.base, ["tests/test_torn.py: does not parse"]))
        self.assertIn("7 new or changed tests: 1 red before and green now, 2 red before with no proof, 1 green on both, 1 not green now, 2 not run", said)
        self.assertIn(f"tests/test_i.py::I.test_it: red: it did not begin: {lacks}\n", said)
        self.assertRegex(said, r"green on both, so it does not show the change:\n  tests/test_m\.py::T\.test_right_before\n")

    def test_a_program_that_lets_go_of_its_file_late(self):
        """Windows deletes no file that a program holds, and one that was just ended lets go a moment later: the next run has a file of its own."""
        held = []

        def run(args, *_):
            Path(args[-1]).write_text('["T.test_old", "green", ""]\n["*", "ended", ""]\n', encoding="utf-8")
            held.append(open(args[-1], encoding="utf-8"))
            self.addCleanup(held[-1].close)
            return 0, ""
        (self.tmp / "test_m.py").write_text(OLD, encoding="utf-8")
        runner = runs.Runner(types.SimpleNamespace(temp=self.tmp, run=run), None)
        for _ in range(2):
            self.assertEqual(runner.of(self.tmp, "test_m.py", ["T.test_old"]), {"T.test_old": "green"})
        self.assertEqual(len({x.name for x in held}), 2)

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "no pytest here")
    def test_pytest(self):
        test = ("import pytest\nfrom m import double\n\n\n@pytest.mark.parametrize('x, y', [(0, 0), (2, 4)])\ndef test_table(x, y):\n    assert double(x) == y\n\n\n"
                "def test_plain():\n    assert double(0) == 0\n\n\nclass TestIt:\n    def test_in(self):\n        assert double(3) == 6\n")
        self.job({"api/pyproject.toml": "[tool.pytest.ini_options]\n", "api/src/m.py": HALF}, {"api/src/m.py": WHOLE, "api/tests/test_m.py": test})
        self.assertEqual(self.outcomes(self.prove()[1]), {"test_table": ("red: assert 2 == 4", "green"), "test_plain": ("green", "green"),
                                                          "TestIt.test_in": ("red: assert 3 == 6", "green")})

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "no pytest here")
    def test_what_is_no_proof_by_pytest(self):
        test = ("import os\nimport unittest\nimport pytest\nimport m\n\n\n@pytest.fixture\ndef shop():\n    return m.Shop(tax=1)\n\n\n@pytest.fixture\ndef right():\n    assert m.double(2) == 4\n\n\n"
                "def test_fixture(shop):\n    assert True\n\n\ndef test_check_in_a_fixture(right):\n    assert True\n\n\ndef test_no_raise():\n    with pytest.raises(ValueError):\n        m.strict()\n\n\n"
                "def test_fail():\n    if m.double(2) != 4:\n        pytest.fail('Timeout')\n\n\n@pytest.mark.xfail\ndef test_off():\n    assert m.double(2) == 4\n\n\n"
                "class TestU(unittest.TestCase):\n    def setUp(self):\n        self.assertTrue(hasattr(m, 'Shop') or self.id().endswith('sub'))\n\n    def test_set_up(self):\n        self.assertTrue(True)\n\n"
                "    def test_sub(self):\n        for x in (0, 2):\n            with self.subTest(x=x):\n                self.assertEqual(m.double(x), x + x)\n\n\n"
                "@pytest.mark.parametrize('x', [0, 1])\ndef test_z_ends(x):\n    if x and m.double(2) != 4:\n        os._exit(0)\n\n\ndef test_z_later():\n    assert m.double(2) == 4\n")
        self.job({"src/m.py": HALF + "\n\ndef strict():\n    pass\n"}, {"src/m.py": WHOLE + "\n\ndef strict():\n    raise ValueError\n\n\nclass Shop:\n    def __init__(self, tax):\n        pass\n", "tests/test_m.py": test})
        said, rec = self.prove()
        got = self.outcomes(rec)
        self.assertRegex(got.pop("test_no_raise")[0], "^red: Failed: DID NOT RAISE")
        self.assertRegex(got.pop("TestU.test_sub")[0], "^red: AssertionError: 2 != 4")
        out = "red: outside its body: "
        self.assertEqual(got, {
            "test_fixture": (out + "AttributeError: module 'm' has no attribute 'Shop'", "green"), "test_check_in_a_fixture": (out + "AssertionError: assert 2 == 4", "green"),
            "test_fail": ("red: Failed: Timeout", "green"), "test_off": ("not run: skipped, it is expected to fail",) * 2, "TestU.test_set_up": (out + "AssertionError: False is not true", "green"),
            "test_z_ends": ("red: the run ended in it, exit 0", "green"), "test_z_later": ("not run: the run ended before it", "green")})
        self.assertIn(": 2 red before and green now, 5 red before with no proof, ", said)

    def test_what_is_no_proof(self):
        """Only a check that failed in the test's own body is one. Each of these was red, or had no result, on the old code and is green now."""
        case = "class {}(unittest.TestCase):\n".format
        right = "        self.assertEqual(m.double(0), 0)\n"
        test = ("import unittest\nfrom unittest import mock\nimport m\n\n\n" + case("T") + "    def test_patch(self):\n        with mock.patch.object(m, 'helper'):\n    " + right +
                "\n    @mock.patch('m.helper')\n    def test_patched(self, x):\n" + right + "\n    def test_argument(self):\n        m.double(0, 1)\n\n    def test_crash(self):\n        self.assertEqual(m.total({}), 0)\n\n"
                "    def test_skips_a_part(self):\n        with self.subTest():\n            if not hasattr(m, 'helper'):\n                self.skipTest('no helper')\n\n"
                "    def test_error_then_check(self):\n        with self.subTest(1):\n            m.helper()\n        with self.subTest(2):\n            self.assertEqual(m.double(2), 4)\n\n"
                "    def test_program(self):\n        self.assertEqual(m.double(2), 4, 'Traceback (most recent call last):\\n  File m\\nOSError: gone\\n')\n\n"
                "    @unittest.expectedFailure\n    def test_odd(self):\n        self.assertEqual(m.double(2), 2)\n\n    @mock.patch('m.double', return_value=3)\n    def test_good_patched(self, x):\n        self.assertEqual(m.twice(1), 3)\n\n\n" +
                case("Before") + "    def setUp(self):\n        if m.double(2) != 4:\n            raise RuntimeError('no server')\n\n    def test_t(self):\n" + right + "\n\n" +
                case("Check") + "    def setUp(self):\n        self.assertEqual(m.double(2), 4)\n\n    def test_t(self):\n" + right + "\n\n" +
                case("After") + "    def tearDown(self):\n        self.assertEqual(m.double(2), 4)\n\n    def test_t(self):\n" + right + "\n\n" +
                case("Last") + "    @classmethod\n    def tearDownClass(cls):\n        assert m.double(2) == 4\n\n    def test_t(self):\n" + right)
        ends = "import os\nimport unittest\nimport m\n\n\n" + case("E") + "    def test_a(self):\n        self.assertEqual(m.double(2), 4)\n\n    def test_b(self):\n        m.double(2) == 4 or os._exit(3)\n\n    def test_c(self):\n        self.assertEqual(m.double(2), 4)\n"
        two = "import unittest\nimport m\n\n\n" + "\n\n".join(f"class {x}:\n    class In(unittest.TestCase):\n        def test_t(self):\n            self.assertEqual(m.double({n}), {n + n})\n" for x, n in (("A", 0), ("B", 2)))
        self.job({"src/m.py": HALF + "\n\ndef total(row):\n    return row['total']\n\n\ndef twice(x):\n    return x\n"},
                 {"src/m.py": "def double(x, y=0):\n    return x + x\n\n\ndef total(row):\n    return row.get('total', 0)\n\n\ndef twice(x):\n    return double(x)\n\n\ndef helper():\n    pass\n",
                  "tests/test_m.py": test, "tests/test_ends.py": ends, "tests/test_two.py": two})
        said, rec = self.prove()
        got, out = self.outcomes(rec), "red: outside its body: "
        self.assertRegex(got.pop("T.test_patch")[0], "^red: AttributeError: "), self.assertRegex(got.pop("T.test_argument")[0], "^red: TypeError: ")
        patched = got.pop("T.test_patched")
        self.assertRegex(patched[0], "^red: outside its body: AttributeError: ")
        self.assertEqual(got, {
            "T.test_crash": ("red: KeyError: 'total'", "green"), "T.test_skips_a_part": ("not run: skipped, no helper", "green"), "T.test_odd": ("red: it was expected to fail", "not run: skipped, it is expected to fail"),
            "T.test_good_patched": ("red: AssertionError: 1 != 3", "green"), "T.test_error_then_check": ("red: AssertionError: 2 != 4", "green"),
            "T.test_program": ("red: AssertionError: 2 != 4 : Traceback (most recent call last): OSError: gone", "green"), "Before.test_t": (out + "RuntimeError: no server", "green"), "Check.test_t": (out + "AssertionError: 2 != 4", "green"),
            "After.test_t": (out + "AssertionError: 2 != 4", "green"), "Last.test_t": (out + "AssertionError", "green"),
            "E.test_a": ("red: AssertionError: 2 != 4", "green"), "E.test_b": ("red: the run ended in it, exit 3", "green"), "E.test_c": ("not run: the run ended before it", "green"),
            "A.In.test_t": ("green", "green"), "B.In.test_t": ("red: AssertionError: 2 != 4", "green")})
        self.assertIn(": 5 red before and green now, 9 red before with no proof, 1 green on both, 0 not green now, 3 not run", said)
        self.assertIn("  tests/test_m.py::T.test_crash: red: KeyError: 'total'\n", said)

    def test_one_that_has_no_end(self):
        """It takes no other test of its file along."""
        test = HEAD + "    def test_a(self):\n        self.assertEqual(double(2), 4)\n\n    def test_b(self):\n        import time\n        double(2) == 4 or time.sleep(200)\n\n    def test_c(self):\n        self.assertEqual(double(0), 0)\n"
        self.job({"src/m.py": HALF}, {"src/m.py": WHOLE, "tests/test_m.py": test})
        with mock.patch.object(runs, "RUN_S", 15):
            said, rec = self.prove()
        self.assertEqual(self.outcomes(rec), {"T.test_a": ("red: AssertionError: 2 != 4", "green"), "T.test_b": ("red: no end in 15 s", "green"), "T.test_c": ("not run: the run ended before it", "green")})
        self.assertIn(": 1 red before and green now, 1 red before with no proof, ", said)

    @unittest.skipUnless(shutil.which("node"), "no node here")
    def test_what_is_no_proof_by_vitest(self):
        """Which test a title belongs to, in which file, and a check around the tests or in lines that are not the test's own."""
        top = "import assert from 'node:assert'\nimport { double } from './m.mjs'\n"
        titles = ("it.each(['a', 'b'])('%s', x => {\n  assert.equal(x, x)\n})\nit('doubles', () => {\n  assert.equal(double(2), 4)\n})\n"
                  "it.each([2])('good %s', x => {\n  assert.equal(double(x), 4)\n})\n"
                  "describe('a', () => {\n  it('works', () => {\n    assert.equal(double(2), 4)\n  })\n})\ndescribe('b', () => {\n  it('works', () => {\n    assert.equal(double(0), 0)\n  })\n})\n")
        hook = "beforeEach(() => {\n  assert.equal(double(2), 4)\n})\nit('hooked', () => {\n  assert.equal(double(0), 0)\n})\n"
        after = "afterAll(() => {\n  if (double(2) !== 4) throw new Error('left open')\n})\nit('ended', () => {\n  assert.equal(double(0), 0)\n})\n"
        self.job({"web/package.json": "{}", "web/src/m.mjs": "export const double = x => x\n", "web/src/in/src/m.test.mjs": "it('doubles', () => {\n  throw new Error('of the other file')\n})\n"},
                 {"web/src/m.mjs": "export const double = x => x + x\n", "web/src/m.test.mjs": top + titles, "web/src/h.test.mjs": top + hook, "web/src/a.test.mjs": top + after})
        real = self.top / "web/node_modules/vitest"
        real.mkdir(parents=True), (real / "vitest.mjs").write_text(VITEST)
        said, rec = self.prove()
        got = self.outcomes(rec)
        self.assertEqual({k: [x.split(" [")[0] for x in v] for k, v in got.items()}, {
            "%s": ["green"] * 2, "doubles": ["red: AssertionError", "green"], "good %s": ["red: AssertionError", "green"], "works": ["not run: two tests have this title"] * 2,
            "hooked": ["red: outside its body: AssertionError", "green"], "ended": ["red: outside its body: left open", "green"]})
        self.assertIn(": 2 red before and green now, 2 red before with no proof, 1 green on both, 0 not green now, 1 not run", said)

    @unittest.skipUnless(shutil.which("node"), "no node here")
    def test_a_package_of_the_project_itself(self):
        """`node_modules` links to it: each side runs its own, and what a test writes there stays in the copy. So with one that only the new code has."""
        test = "import fs from 'node:fs'\nimport assert from 'node:assert'\nimport { d } from '@x/ui'\nit('new', () => {\n  fs.writeFileSync('node_modules/@x/ui/left.txt', 'x')\n  assert.equal(d, 2)\n})\n"
        pack = '{"name": "ui", "type": "module", "main": "i.js"}'
        self.job({"web/package.json": "{}", "packages/ui/package.json": pack, "packages/ui/i.js": "import { a } from 'dep'\nexport const d = a\n"},
                 {"packages/ui/i.js": "import { a } from 'dep'\nexport const d = a + a\n", "packages/more/i.js": "export const e = 1\n", "web/src/m.test.mjs": test})
        for at in (self.lane, self.top):  # its packages stand in the lane, then only in the main checkout
            with self.subTest(at.name):
                for name, text in (("web/node_modules/vitest/vitest.mjs", VITEST), ("packages/ui/node_modules/dep/index.js", "export const a = 1\n"), ("packages/ui/node_modules/dep/package.json", '{"type": "module"}')):
                    (at / name).parent.mkdir(parents=True, exist_ok=True), (at / name).write_text(text)
                for name in ("ui", "more"):
                    (at / "packages" / name).mkdir(exist_ok=True), copies.shared.link(at / "packages" / name, at / "web/node_modules/@x" / name)
                before, after = self.outcomes(self.prove()[1])["new"]
                self.assertRegex(before, "^red: AssertionError"), self.assertEqual(after, "green")
                self.assertEqual([x for x in self.temp.rglob("left.txt")], [])
                copies.gone(at / "web/node_modules")

    @unittest.skipUnless(shutil.which("node"), "no node here")
    def test_vitest(self):
        """A stand-in for vitest, in the main checkout's `node_modules`; what it writes there stays in the copy."""
        test = ("import { double } from './m.mjs'\nconst is = (a, b) => { if (a !== b) throw new Error(`${a} is not ${b}`) }\n"
                "it.each([1, 2])('doubles %s', x => is(double(x), x + x))\nit('keeps 0', () => {\n  is(double(0), 0)\n})\n")
        real = self.top / "web/node_modules"
        self.job({"web/package.json": "{}", "web/src/m.mjs": "export const double = x => x\n"},
                 {"web/src/m.mjs": "export const double = x => x + x\n", "web/src/m.test.mjs": test, "web/src/n.test.mjs": "import { one } from './n.mjs'\nit('one', () => one)\n",
                  "web/src/n.mjs": "export const one = 1\n", "web/e2e/a.spec.ts": "import { test } from '@playwright/test'\ntest('opens', async () => {\n})\n"})
        (real / "vitest").mkdir(parents=True), (real / "vitest/vitest.mjs").write_text(VITEST)
        got = self.outcomes(self.prove()[1])
        self.assertRegex(got["one"][0], "red: it did not begin: Cannot find module"), got.pop("one")
        self.assertEqual(got, {"doubles %s": ("red: 1 is not 2", "green"), "keeps 0": ("green", "green"),
                               "opens": ("not run: a browser test, it needs the running app",) * 2})
        self.assertEqual([x.name for x in real.iterdir()], ["vitest"])

    @unittest.skipUnless(shutil.which("node"), "no node here")
    def test_the_real_packages_stay(self):
        """What a test puts beside the packages or into a scope, and what it deletes there: only in the copy."""
        real = self.top / "web/node_modules"
        test = ("import fs from 'node:fs'\nimport { d } from './m.mjs'\nit('writes', () => {\n  fs.mkdirSync('node_modules/new'), fs.mkdirSync('node_modules/@s/new')\n"
                "  if (!fs.existsSync('node_modules/@s/one/i.js')) throw new Error('a scope is empty')\n"
                "  for (const x of ['two', '@s/one', '@s']) fs.rmSync('node_modules/' + x, { recursive: true })\n  if (d !== 2) throw new Error('old')\n})\n")
        self.job({"web/package.json": "{}", "web/src/m.mjs": "export const d = 1\n"}, {"web/src/m.mjs": "export const d = 2\n", "web/src/m.test.mjs": test})
        for name, text in (("vitest/vitest.mjs", VITEST), ("two/i.js", "2"), ("@s/one/i.js", "1")):
            (real / name).parent.mkdir(parents=True), (real / name).write_text(text)
        see = lambda: {p.relative_to(real).as_posix(): p.is_file() and p.read_text() for p in real.rglob("*")}
        before = see()
        self.assertEqual(self.outcomes(self.prove()[1]), {"writes": ("red: old", "green")})
        self.assertEqual(see(), before)

    def test_what_a_test_leaves_behind(self):
        """A child that still runs, with the copy as its folder, and a folder nobody may open. And an end of its class that fails."""
        mark = self.temp / "pids"
        test = HEAD + (f"    def test_left(self):\n        import os, subprocess, sys, time\n        p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])\n"
                       f"        open({str(mark)!r}, 'a').write(f'{{p.pid}} {{time.time()}}\\n')\n        os.makedirs('shut/in'), open('shut/in/f', 'w').close(), os.chmod('shut/in', 0), os.chmod('shut', 0)\n"
                       "        self.assertEqual(double(2), 4)\n\n\n"
                       "class Ends(unittest.TestCase):\n    def test_ends(self):\n        self.assertEqual(double(2), 4)\n\n    @classmethod\n    def tearDownClass(cls):\n        raise OSError('left open')\n")
        self.job({"src/m.py": HALF}, {"src/m.py": WHOLE, "tests/test_m.py": test})
        got = self.outcomes(self.prove()[1])
        self.assertEqual(got, {"T.test_left": ("red: AssertionError: 2 != 4", "green"), "Ends.test_ends": ("red: AssertionError: 2 != 4", "red: OSError: left open")})
        rows = [x.split() for x in mark.read_text().splitlines()]
        self.assertEqual((len(rows), [x for x in rows if not lock.gone(f"pid {x[0]}", float(x[1]))]), (2, []))  # Windows soon gives the number of one that ended to another

    def test_a_copy_that_cannot_be_deleted(self):
        """The result of the run is there all the same; the copy is named, and the next one tries it again and works meanwhile."""
        self.job({"src/m.py": HALF}, {"src/m.py": WHOLE, "tests/test_m.py": HEAD + "    def test_t(self):\n        self.assertEqual(double(2), 4)\n"})
        with mock.patch.object(copies, "gone", lambda folder: False):
            for n in (1, 2):
                code, said = self.call(cli.main, "prove", "job")
                left = [x.as_posix() for x in self.tmp.iterdir()]
                self.assertEqual((code, len(left), [x for x in left if x not in said.replace("\\", "/")]), (0, n, []), said)
                self.assertEqual(self.record("job/prove.json")["tests"], [{"test": "tests/test_m.py::T.test_t", "before": "red: AssertionError: 2 != 4", "after": "green"}])
                (self.work / "job/prove.json").unlink()
        self.assertNotIn("cannot be deleted", self.prove()[0])
        self.assertFalse((self.work / "job/prove-run.json").exists())

    def test_the_user_s_git_settings_change_nothing(self):
        """`kit pack` and `kit prove` say the same with a git that is set up in every odd way."""
        self.job({"src/m.py": HALF + "    assert x\n\n\ndef b(x):\n    return other(x, first, last)\n", "src/n.py": "def c(x):\n    return other(x, first, last)\n", "tests/test_m.py": OLD},
                 {"src/m.py": WHOLE + "\n\ndef b(x):\n    return x\n", "tests/test_m.py": OLD.replace("(0), 0", "(1), 2"), "docs/\u00e4.md": "x\n"})

        def both():
            return [[row for row in self.call(main, "x", "job")[1].splitlines() if "test_m.py (1 of" not in row] + [(self.work / file).read_text(encoding="utf-8").split('"at"')[0]]
                    for main, file in ((cli.main, "job/prove.json"), (pack.main, "job/pack.md"))]
        plain = both()
        self.assertIn("1 red before and green now", plain[0][0]), self.assertIn("src/n.py:2", "\n".join(plain[0]))
        settings = self.temp / "home/git/config"
        settings.parent.mkdir(parents=True)
        (settings.parent / "attributes").write_text("*.py -diff\n")
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(settings.parents[1])}):
            odd = {"diff.noprefix": "true", "diff.external": "echo", "diff.mnemonicPrefix": "true", "color.ui": "always", "core.quotePath": "true", "core.pager": "cat -n", "pager.diff": "true",
                   "diff.interHunkContext": "9", "diff.context": "7", "diff.renames": "copies", "diff.algorithm": "patience", "diff.submodule": "log", "grep.column": "true", "grep.lineNumber": "false",
                   "log.showSignature": "true", "log.decorate": "full", "clone.defaultRemoteName": "up"}
            for less in ((), ("diff.noprefix", "diff.external")):  # these two would hide some of the others
                with self.subTest(without=less):
                    settings.write_text("")
                    for key in odd.keys() - set(less):
                        self.git("config", "--file", settings, key, odd[key])
                    self.assertEqual(both(), plain)

    def test_the_job_s_folder_is_untouched(self):
        """Times too, but for git's objects: git renews the time of one that a commit in a copy would write again."""
        self.job({"src/m.py": HALF}, {"src/m.py": WHOLE, "tests/test_m.py": NEW + "\n    def test_writes(self):\n        open('left.txt', 'w').close()\n"
                                      "        import subprocess\n        subprocess.run(['git', 'commit', '-q', '--allow-empty', '-m', 'x'], check=False)\n"})
        (self.lane / "src/m.py").write_text("not committed"), (self.lane / "notes.txt").write_text("mine")
        see = lambda: ({p.as_posix(): ("objects" in p.parts or p.stat().st_mtime_ns, p.is_file() and p.read_bytes()) for top in (self.lane, self.top / "src", self.top / ".git") for p in top.rglob("*")},
                       self.git("worktree", "list", "--porcelain"), self.git("for-each-ref"))
        self.git("status", cwd=self.lane), self.git("status")
        before = see()
        self.prove()
        after = see()
        self.assertEqual({k for k in {*before[0], *after[0]} if before[0].get(k) != after[0].get(k)}, set())
        self.assertEqual(after[1:], before[1:])

    def test_one_that_was_cut_off(self):
        """The next one ends the test that still runs and deletes that folder; a folder like it stays."""
        slow = HEAD + f"    def test_slow(self):\n        import os, time\n        mark = {str(self.temp / 'mark')!r}\n        if not os.path.exists(mark):\n" \
                      "            open(mark, 'w').write(str(os.getpid()))\n            time.sleep(300)\n"
        self.job({"src/m.py": HALF}, {"src/m.py": WHOLE, "tests/test_m.py": slow})
        run = subprocess.Popen([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(CORE)!r}); from prove import cli; cli.main(['prove', 'job'])"], cwd=self.top)
        mark = self.temp / "mark"
        for _ in range(600):
            if mark.exists() and mark.read_text():
                break
            time.sleep(0.1)
        code, said = self.call(cli.main, "prove", "job")
        self.assertEqual(code, 3, said)
        run.kill(), run.wait()
        test, wrote, left = f"pid {mark.read_text()}", mark.stat().st_mtime, [x.name for x in self.tmp.iterdir()]
        for _ in range(100 * common.WIN):  # there it ends with the command
            time.sleep(0.1 * (not lock.gone(test, wrote)))
        self.assertEqual((len(left), lock.gone(test, wrote)), (1, common.WIN))
        other = self.tmp / "kit-prove-0123456789ab"
        other.mkdir()
        self.assertEqual(self.call(cli.main, "prove", "job")[0], 0)
        self.assertEqual([x.name for x in self.tmp.iterdir()], [other.name])
        self.assertTrue(lock.gone(test, wrote))
        self.assertFalse((self.work / "job/prove-run.json").exists())

    def test_a_record_that_names_another_folder(self):
        """Only a folder with the name that this command gives is ever deleted."""
        self.job({"src/m.py": HALF}, {"src/m.py": WHOLE})
        for folder in (self.lane, "", self.tmp):
            with self.subTest(folder=folder):
                self.put("job/prove-run.json", {"folder": str(folder), "pid": os.getpid(), "started": 1})
                self.assertEqual(self.call(cli.main, "prove", "job")[0], 0)
                self.assertTrue((self.lane / "src/m.py").is_file() and self.tmp.is_dir())


class Kinds(unittest.TestCase):
    def test_red_is_not_always_a_proof(self):
        """Only a check that failed in the test is one: not an error, a missing name, a set-up, an end that never came."""
        for why, want in (("AssertionError: 2 != 4", "good"), ("assert 2 == 4", "good"), ("Failed: DID NOT RAISE <class 'ValueError'>", "good"), ("AssertionError: expected 'ImportError: x is not a function' to be ''", "good"),
                          ("ImportError: cannot import name 'helper' from 'm'", "lacks"), ("ReferenceError: total is not defined", "lacks"), ("Error: Failed to load url ./n (resolved id: ./n)", "lacks"),
                          ("Failed: Timeout (>5.0s)", "lacks"), ("outside its body: AssertionError: 2 != 4", "lacks")):
            with self.subTest(why):
                kinds = cli.sorts([{"test": "t", "before": f"red: {why}", "after": "green"}])
                self.assertEqual([k for k, rows in kinds.items() if rows], [want])

    def test_the_reason_is_shown(self):
        rec = {"head": "0" * 40, "tests": [{"test": "a", "before": "red: NameError: name 'x' is not defined", "after": "green"}, {"test": "b", "before": "red: no end in 300 s", "after": "green"},
                                              {"test": "d", "before": "red: AssertionError: 1 != 0", "after": "green"}],
               "removed": [], "same": [], "more": {"removed": 0, "same": 0}, "unread": ["c: gone"]}
        said = "\n".join(cli.said("job", rec))
        for want in ("1 red before and green now, 2 red before with no proof", "1 not looked at", "d: red: AssertionError: 1 != 0", "a: red: NameError: name 'x' is not defined", "b: red: no end in 300 s", "c: gone"):
            self.assertIn(want, said)


GUARDED = "def f(p):\n    try:\n        run(p, check=True)\n    except OSError as e:\n        raise SystemExit(e)\n    assert p\n"


TABLE = "import unittest\nfrom m import double\n\nCASES = [\n    (0, 0),\n    (1, 1),\n]\n\n\nclass T(unittest.TestCase):\n    def test_t(self):\n        for x, y in CASES:\n" \
        "            self.assertEqual(double(x), y)\n            self.assertTrue(y)\n"
BESIDE = ("src/testutil/a.go", "web/src/mocks/a.ts", "web/src/model/testkit.ts", "web/src/testing/a.ts", "web/src/w.fixture.json")
ONE = "it('works', () => {\n  expect(double(%d)).toBe(%d)\n})\n"


class Found(Project):
    def test_which_tests_changed_and_what_was_not_read(self):
        """A change that reaches a test from outside its own lines is named: "0 new or changed tests" is never the whole answer."""
        py, js = "tests/test_m.py", "web/m.test.ts"
        for name, before, after, tests, unread in (
                ("a new file, whole", {}, {py: TABLE}, [f"{py}::T.test_t"], []),
                ("a row added", {py: TABLE}, {py: TABLE.replace("    (1, 1),\n", "    (1, 1),\n    (2, 2),\n")}, [], [f"{py}:7: "]),
                ("a row taken out", {py: TABLE}, {py: TABLE.replace("    (1, 1),\n", "")}, [], [f"{py}:6 (before): "]),
                ("a row and the test", {py: TABLE}, {py: TABLE.replace("    (1, 1),\n", "    (1, 2),\n").replace("(double", "(1 + double")}, [f"{py}::T.test_t"], []),
                ("an assert taken out", {py: TABLE}, {py: TABLE.replace("            self.assertTrue(y)\n", "")}, [f"{py}::T.test_t"], []),
                ("a comment", {py: TABLE}, {py: "# why\n\n" + TABLE}, [], []),
                ("moved, and an assert taken out", {py: TABLE}, {py: None, "tests/test_k.py": TABLE.replace("            self.assertTrue(y)\n", "")}, ["tests/test_k.py::T.test_t"], []),
                ("only moved", {py: TABLE}, {py: None, "tests/test_k.py": TABLE}, [], []),
                ("a test file gone", {py: TABLE}, {py: None}, [], [f"{py}: "]),
                ("a helper", {"tests/helper.py": "def same(a, b):\n    assert a == b\n"}, {"tests/helper.py": "def same(a, b):\n    assert a\n"}, [], ["tests/helper.py: "]),
                ("a fixture", {"tests/fixtures/w.json": "2\n"}, {"tests/fixtures/w.json": "4\n"}, [], ["tests/fixtures/w.json: "]),
                ("a picture", {"web/__snapshots__/a.png": "\0a"}, {"web/__snapshots__/a.png": "\0b"}, [], ["web/__snapshots__/a.png: "]),
                ("a new conftest", {}, {"tests/conftest.py": "collect_ignore = ['test_m.py']\n"}, [], ["tests/conftest.py: "]),
                ("a new fixture", {}, {"tests/fixtures/w.json": "4\n"}, [], []),
                ("data of tests", {"testdata/w.json": "2\n"}, {"testdata/w.json": "4\n"}, [], ["testdata/w.json: "]),
                ("helpers and data beside the code", dict.fromkeys(BESIDE, "1\n"), dict.fromkeys(BESIDE, "2\n"), [], [f"{x}: " for x in BESIDE]),
                ("data of tests, JavaScript", {"web/src/__fixtures__/w.json": "2\n"}, {"web/src/__fixtures__/w.json": "4\n"}, [], ["web/src/__fixtures__/w.json: "]),
                ("what also sets the runner up", {"api/pyproject.toml": "[project]\n"}, {"api/pyproject.toml": "[tool.pytest]\n", "web/vite.config.ts": "export default {}\n"}, [], ["api/pyproject.toml: ", "web/vite.config.ts: "]),
                ("the first of two with one title", {js: ONE % (0, 0) + ONE % (1, 1)}, {js: ONE % (2, 4) + ONE % (1, 1)}, [], [f"{js}:2: "]),
                ("tests that nobody can read", {}, {"spec/a_spec.rb": "it 'adds' do\nend\n"}, [], ["spec/a_spec.rb: "]),
                ("tests in the code of Rust", {}, {"src/a.rs": "fn a() {}\n\n#[test]\nfn adds() {\n    assert!(true);\n}\n"}, ["src/a.rs::adds"], []),
                ("code only", {"src/a.py": "A = 1\n"}, {"src/a.py": "A = 2\n"}, [], [])):
            with self.subTest(name):
                self.git("rm", "-r", "-q", "--ignore-unmatch", "."), self.temp.joinpath("my shop/keep").write_text("x")
                base = self.commit(before)
                head = self.commit(after)
                got, said = found.tests(base, head)
                self.assertEqual((got, len(said)), (tests, len(unread)), said)
                for row, want in zip(said, unread):
                    self.assertTrue(row.startswith(want), row)

    def test_a_file_the_old_code_lacks(self):
        """One in a language that is not run is not opened either."""
        self.assertEqual(runs.Runner(None, None).of(self.temp, "src/a.rs", ["adds"]), {"adds": "not run: `kit prove` runs Python tests and vitest"})

    def test_checks_taken_out(self):
        web = "export function f(x) {\n  if (!x) return null\n  assert(x.id)\n  return g(x)\n}\n"
        for name, path, before, after, want in (
                ("nothing", "a.py", GUARDED, GUARDED + "\n", []),
                ("an assert", "a.py", GUARDED, GUARDED.replace("    assert p\n", ""), [(6, "assert p")]),
                ("weaker", "a.py", GUARDED, GUARDED.replace("check=True", "check=False"), [(3, "run(p, check=True)")]),
                ("an edit", "a.py", GUARDED, GUARDED.replace("run(p, check=True)", "run(str(p), check=True)"), []),
                ("a move", "a.py", GUARDED, "def f(p):\n    assert p\n" + GUARDED[10:].replace("    assert p\n", ""), []),
                ("the way out", "a.py", GUARDED, "def f(p):\n    run(p)\n", [(3, "run(p, check=True)"), (4, "except OSError as e:"), (5, "raise SystemExit(e)"), (6, "assert p")]),
                ("a test's own", "tests/test_a.py", "assert f(1)\n", "assert f(2)\n", []),
                ("a doc", "a.md", "raise the bar\n", "", []),
                ("JavaScript", "a.ts", web, web.replace("  if (!x) return null\n  assert(x.id)\n", ""), [(2, "if (!x) return null"), (3, "assert(x.id)")]),
                ("a file gone", "a.py", "def f(p):\n    assert p\n", None, [(2, "assert p")])):
            with self.subTest(name):
                base = self.commit({path: before})
                head = self.commit({path: after})
                self.assertEqual([(x["line"], x["text"]) for x in found.removed(change.hunks(change.diff(base, head)))], want)

    def test_the_same_text_elsewhere(self):
        often = "".join(f"def g{n}(x):\n    return clean(x, trim=True, lower=True)\n" for n in range(9))
        base = self.commit({"src/a.py": "import json, os, sys\nrows = [x.split(',') for x in text]\nreturn clean(x, trim=True, lower=True)\nkept = one(two, three, four)\n",
                            "src/b.py": "import json, os, sys\n\nothers = [x.split(',') for x in text]\n# [x.split(',') for x in text]\n",
                            "src/c.py": often + "old = one(two, three, four)\n", "docs/a.md": "[x.split(',') for x in text]\n", "tests/test_a.py": "[x.split(',') for x in text]\n"})
        head = self.commit({"src/a.py": "rows = list(csv.reader(text))\nkept = safe(one(two, three, four))\n"})
        rows = change.hunks(change.diff(base, head))
        self.assertEqual(found.twins(rows, head, ""), ([{"file": "src/b.py", "line": 3, "text": "others = [x.split(',') for x in text]", "was": "src/a.py:2"}], []))
        out, bad = found.twins([], head, "Do it.\n- Sweep: `csv\\.reader`\nSweep: `(`\n")
        self.assertEqual([(x["file"], x["line"], x["was"]) for x in out], [("src/a.py", 1, "Sweep: csv\\.reader")])
        self.assertEqual((len(bad), bad[0][:11]), (1, "Sweep: (: f"), bad)


if __name__ == "__main__":
    unittest.main()
