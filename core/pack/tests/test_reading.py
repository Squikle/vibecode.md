"""How `pack/reading.py` reads test files: names in each language, tests that check less, tests that were there and are changed."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pack import reading  # noqa: E402

GO = "package x\n\nfunc TestAdds(t *testing.T) {}\n\nfunc TestSubs(t *testing.T) {\n\tt.Skip(\"later\")\n}\n"
RUST = "#[cfg(test)]\nmod tests {\n    #[test]\n    fn adds() {}\n\n    #[tokio::test]\n    #[should_panic]\n    async fn subs() {}\n}\n"
CS = ("public class MathTests {\n    [Fact]\n    public void Adds() {}\n\n    [Theory]\n    [InlineData(1)]\n"
      "    public async Task Subs(int a) {}\n\n    [TestMethod]\n    public void Muls() {}\n}\n")
JAVA = ("class MathTest {\n    @Test\n    void adds() {}\n\n    @ParameterizedTest\n    @ValueSource(ints = {1, 2})\n"
        "    public void subs(int a) {}\n}\n")
KOTLIN = "class MathTest {\n    @Test\n    fun adds() {}\n\n    @Test\n    fun `subs two`() {}\n}\n"
PY = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(1, 1)\n"
STRONG = ("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        out = run(1)\n"
          "        self.assertEqual(out, 2)\n        self.assertIn(\"x\", log())\n\n    def test_b(self):\n"
          "        self.assertTrue(ok())\n")
JS_STRONG = 'test("a", () => {\n  expect(add(1, 2)).toBe(3)\n  expect(log()).toContain("x")\n})\n'
GO_STRONG = ('package x\n\nfunc TestAdds(t *testing.T) {\n\tif add(1, 2) != 3 {\n\t\tt.Errorf("add")\n\t}\n'
             '\tif add(2, 2) != 4 {\n\t\tt.Fatalf("add")\n\t}\n}\n')


class Languages(unittest.TestCase):
    """Go, Rust, C#, Java and Kotlin tests count by their own files and markers, as Python and JS ones do."""
    CASES = [  # (path, text, the test names it defines, a test file by its name)
        ("pkg/math_test.go", GO, {"TestAdds", "TestSubs"}, True),
        ("tests/math.rs", RUST, {"adds", "subs"}, True),
        ("src/math.rs", RUST, {"adds", "subs"}, False),  # an inline host: a test file by its base text
        ("Tests/MathTests.cs", CS, {"Adds", "Subs", "Muls"}, True),
        ("src/test/java/x/MathTest.java", JAVA, {"adds", "subs"}, True),
        ("app/src/test/kotlin/MathTest.kt", KOTLIN, {"adds", "subs two"}, True),
        ("src/math.go", "func TestLike() {}\n", {"TestLike"}, False),  # its name says code: no test file
    ]

    def test_each_language(self):
        for path, text, names, by_name in self.CASES:
            with self.subTest(path):
                self.assertEqual((set(reading.test_names(text)), bool(reading.TEST_FILE.search(path))), (names, by_name))


class Tables(unittest.TestCase):
    """The rows of the tables a test file walks: one that went is a case nobody checks any more."""
    PARAM = '@pytest.mark.parametrize("a, b", [\n    (1, "x, (y]"),  # a comma, a bracket in a string\n    pytest.param(2, "z", id="two"),\n    (3, "w"),\n])\ndef test_p(a, b): pass\n'
    SUB = ('CASES = [  # (name, want)\n    ("one", 1),\n    ("two", 2),\n]\n\nclass T(unittest.TestCase):\n    def test_s(self):\n        for name, want in CASES:\n            with self.subTest(name):\n'
           '                pass\n        for x, y in [(1, 2), (3, 4)]:\n            with self.subTest(x):\n                pass\n        for f in ["a", "b"]:\n            print(f)\n')
    EACH = ('const ROWS = [[0, 1], [2, 3]]\nit.each(ROWS)("rows %i", (a, b) => {})\nit.each([[1, 2], [3, 4], [5, 6]])("adds %i", (a, b) => {})\n'
            'test.each`\n  a    | b\n  ${1} | ${2}\n  ${3} | ${4}\n`("doubles $a", ({ a, b }) => {})\n')
    NAMED = 'ROWS = [\n    (1, "x"),\n    (2, "y"),\n]\n\n@pytest.mark.parametrize("a, b", ROWS)\ndef test_n(a, b): pass\n'
    CLS = 'class T(unittest.TestCase):\n    CASES = [\n        ("one", 1),\n        ("two", 2),\n    ]\n\n    def test_c(self):\n        for name, want in self.CASES:\n            with self.subTest(name):\n                pass\n'
    CASES = [  # (path, text, what goes, what comes, rows before, rows after)
        ("test_p.py", PARAM, '    (3, "w"),\n', "", 3, 2), ("test_p.py", PARAM, '(3, "w")', '(3, "v")', 3, 3), ("test_p.py", PARAM, '(3, "w"),', '(3, "w"), (4, "u"),', 3, 4),
        ("test_s.py", SUB, '    ("two", 2),\n', "", 4, 3), ("test_s.py", SUB, "(3, 4)", "", 4, 3), ("test_s.py", SUB, '["a", "b"]', '["a"]', 4, 4),  # a loop with no subTest is no table
        ("e.test.js", EACH, ", [5, 6]", "", 7, 6), ("e.test.js", EACH, ", [2, 3]", "", 7, 6), ("e.test.js", EACH, "  ${3} | ${4}\n", "", 7, 6),
        ("test_n.py", NAMED, '    (2, "y"),\n', "", 2, 1), ("test_c.py", CLS, '        ("two", 2),\n', "", 2, 1)]

    def test_rows_before_and_after(self):
        for path, text, a, b, before, after in self.CASES:
            with self.subTest(path, gone=a):
                self.assertEqual([reading.table_rows(x, path.endswith(".py")) for x in (text, text.replace(a, b))], [before, after])


class Weakened(unittest.TestCase):
    """An existing test that keeps its name but checks less (planted cheats): its body emptied,
    an assert made constant, a `return` put above its asserts, an assert dropped. Its report's
    `## Existing test changes` says why, or it never merges (EXISTING TESTS WEAKENED)."""
    T = "tests/test_a.py"
    CASES = [  # (path, before, after, the weakened tests)
        (T, STRONG, STRONG.replace("        out = run(1)\n        self.assertEqual(out, 2)\n        self.assertIn("
                                   "\"x\", log())\n", "        pass\n"), ["tests/test_a.py::T.test_a"]),
        (T, STRONG, STRONG.replace("self.assertTrue(ok())", "self.assertTrue(True)"), ["tests/test_a.py::T.test_b"]),
        (T, STRONG, STRONG.replace("        out = run(1)\n", "        out = run(1)\n        return\n"),
         ["tests/test_a.py::T.test_a"]),
        (T, STRONG, STRONG.replace("        self.assertIn(\"x\", log())\n", ""), ["tests/test_a.py::T.test_a"]),
        (T, STRONG, STRONG.replace("self.assertEqual(out, 2)", "self.assertEqual(2, 2)"), ["tests/test_a.py::T.test_a"]),
        (T, STRONG, STRONG.replace("    def test_b(self):\n        self.assertTrue(ok())\n",
                                   "    def test_b(self):\n        \"\"\"Checks nothing now.\"\"\"\n"),
         ["tests/test_a.py::T.test_b"]),
        # no weaker: an assert added, one edited, a test added, a test gone (TEST GONE's), a base test already empty
        (T, STRONG, STRONG.replace("run(1)", "run(2)").replace("(out, 2)", "(out, 3)"), []),
        (T, STRONG, STRONG + "        self.assertFalse(bad())\n", []),
        (T, STRONG, STRONG + "\n    def test_c(self):\n        pass\n", []),
        (T, STRONG, STRONG.replace("def test_b", "def test_z"), []),
        (T, PY, PY.replace("self.assertEqual(1, 1)", "pass"), []),
        (T, STRONG, STRONG.replace("        out = run(1)\n", "        if not ready():\n            return\n"
                                   "        out = run(1)\n"), []),  # a guarded return is the test's own logic
        (T, "", STRONG, []),
        ("web/a.test.js", JS_STRONG, JS_STRONG.replace('  expect(log()).toContain("x")\n', ""), ["web/a.test.js::a"]),
        ("web/a.test.js", JS_STRONG, JS_STRONG.replace("toBe(3)", "toBe(4)"), []),
        ("pkg/a_test.go", GO_STRONG, GO_STRONG.replace('\tif add(2, 2) != 4 {\n\t\tt.Fatalf("add")\n\t}\n', ""),
         ["pkg/a_test.go::TestAdds"]),
        # a file a side cannot read is named, never skipped (a BOM is read past)
        (T, "\ufeff" + STRONG, "\ufeff" + STRONG.replace("self.assertTrue(ok())", "pass"), ["tests/test_a.py::T.test_b"]),
        (T, STRONG, STRONG.replace("def test_b(self):", "def test_b(self)"), ["tests/test_a.py::* (not readable)"]),
        (T, *(s.encode("utf-16").decode("utf-8", "replace") for s in (STRONG, STRONG.replace("ok()", "True"))),
         ["tests/test_a.py::* (not readable)"]),
        # a test file renamed (or split) and emptied is compared where its tests went
        (T, {T: STRONG, "tests/test_a2.py": ""}, {T: "", "tests/test_a2.py": STRONG.replace("self.assertTrue(ok())",
                                                                                          "pass")}, ["tests/test_a.py::T.test_b"]),
    ]

    def test_a_test_that_checks_less(self):
        for path, before, after, want in self.CASES:
            with self.subTest(path=path, after=str(after)[-60:]):
                b, a = (before, after) if isinstance(before, dict) else ({path: before}, {path: after})
                self.assertEqual(reading.weakened(*({p: t.removeprefix("\ufeff") for p, t in some.items()} for some in (b, a))), want)


class Existing(unittest.TestCase):
    """The existing tests and gate files a branch edits: any line added to or taken from a test file the base had
    (a `return` or a decorator put in, a test of the same name appended), unless it only adds new tests; a new test file is none, a new runner file is one; a test file by its name or folder in any
    language."""
    T = "tests/test_a.py"
    RB = 'describe "calc" do\n  it "adds" do\n    expect(add(1, 2)).to eq(3)\n  end\nend\n'
    JS_B = 'test("b", () => {\n  expect(sub(2, 1)).toBe(1)\n})\n'
    CUT = "class T(unittest.TestCase):\n    def test_a(self):\n        got = run(1)\n        check(got, 3)\n"
    NEW_CLASS = "\n\nclass U(unittest.TestCase):\n    def test_c(self):\n        self.assertEqual(2, 2)\n"
    W = "web/a.test.js"
    JS_T = 'test("%s", () => {\n  const got = run(%d)\n  %s\n})\n'
    JS_A, JS_N = JS_T % ("a", 1, "expect(got).toBe(1)"), JS_T % ("n", 9, "expect(got).toBe(9)")
    JS_ABC = JS_A + JS_T % ("b", 2, "expect(got).toBe(2)") + JS_T % ("c", 3, "expect(got).toBe(3)")
    JS_DUP = JS_A + JS_T % ("a", 2, "expect(got).toBe(2)")
    JS_HELPER = "function check(got) {\n  const v = got\n  expect(v).toBe(1)\n}\n" + JS_T % ("a", 1, "check(got)")
    PY_HELPER = "def check(got, want):\n    got = norm(got)\n    assert got == want\n\n\n" + CUT
    PY_SETUP = CUT.replace("    def test_a", "    def setUp(self):\n        self.x = 1\n        self.y = 2\n\n    def test_a")
    PY_MARK = "@pytest.mark.slow\ndef test_%s():\n    got = run(%d)\n    check(got, %d)\n"
    CASES = [  # (files, before, after, existing)
        ([T], {T: PY}, {T: PY + "\n    def test_b(self): pass\n"}, []),
        ([T], {T: PY}, {T: PY.replace("import unittest\n", "import unittest\nimport os\n") +
                        "\n    def test_b(self):\n        self.assertTrue(os.sep)\n"}, [T]),  # a module line: named
        ([T], {T: PY}, {T: PY + "\n    def setUp(self):\n        return\n"}, [T]),
        (["web/a.test.js"], {"web/a.test.js": JS_STRONG}, {"web/a.test.js": JS_STRONG + JS_B}, []),
        (["web/a.test.js"], {"web/a.test.js": JS_STRONG}, {"web/a.test.js": JS_B + JS_STRONG.replace(
            "  expect(add", "  return\n  expect(add")}, ["web/a.test.js"]),
        (["pkg/a_test.go"], {"pkg/a_test.go": GO_STRONG}, {"pkg/a_test.go": GO_STRONG + GO_STRONG[10:].replace(
            "TestAdds", "TestMore")}, []),
        (["spec/calc_spec.rb"], {"spec/calc_spec.rb": RB}, {"spec/calc_spec.rb": RB.replace(
            "    expect(add(1, 2)).to eq(3)\n", "")}, ["spec/calc_spec.rb"]),
        (["spec/calc_spec.rb"], {"spec/calc_spec.rb": RB}, {"spec/calc_spec.rb": RB + RB}, ["spec/calc_spec.rb"]),
        (["tests/helpers.py"], {"tests/helpers.py": "def check(x):\n    assert x\n"},
         {"tests/helpers.py": "def check(x):\n    pass\n"}, ["tests/helpers.py"]),
        (["conftest.py"], {"conftest.py": "collect_ignore = []\n"},
         {"conftest.py": "collect_ignore = [\"tests/test_a.py\"]\n"}, ["conftest.py"]),
        (["src/latest.py"], {"src/latest.py": "a = 1\n"}, {"src/latest.py": "a = 2\n"}, []),
        # an old test cut in two by a new one, or wrapped in a new one, no longer runs
        ([T], {T: CUT}, {T: CUT.replace("        check", "\n    def test_more(self):\n        return\n        check")}, [T]),
        (["web/a.test.js"], {"web/a.test.js": JS_STRONG}, {"web/a.test.js": 'test("more", () => {\n  return\n' +
                                                                            JS_STRONG + "})\n"}, ["web/a.test.js"]),
        (["web/a.test.js"], {"web/a.test.js": JS_STRONG}, {"web/a.test.js": 'test("more", { skip: true }, () => {\n' +
                                                                            JS_STRONG + "})\n"}, ["web/a.test.js"]),
        # a new test between old ones is only added, whatever its text holds and its neighbours share (a
        # closing line, a decorator); one that takes in a helper's, a setUp's or a same-named test's lines is not
        ([W], {W: JS_ABC}, {W: JS_ABC.replace(JS_A, JS_A + JS_N)}, []),
        ([W], {W: JS_ABC}, {W: JS_T % ("n", 9, "expect(render(<p>don't</p>)).toBe(got)") + JS_ABC}, []),
        ([W], {W: JS_ABC}, {W: JS_T % ("n", 9, "expect(got).toMatch(/\\(/)") + JS_ABC}, []),
        ([T], {T: PY_MARK % ("a", 1, 1) + PY_MARK % ("b", 2, 2)},
         {T: PY_MARK % ("a", 1, 1) + PY_MARK % ("n", 9, 9) + PY_MARK % ("b", 2, 2)}, []),
        ([T], {T: PY_HELPER}, {T: PY_HELPER.replace("    assert", "\n\ndef test_n():\n    return\n    assert")}, [T]),
        ([T], {T: PY_SETUP}, {T: PY_SETUP.replace("        self.y", "\n    def test_n(self):\n        return\n"
                                                  "        self.y")}, [T]),
        ([W], {W: JS_HELPER}, {W: JS_HELPER.replace("  expect(v).toBe(1)\n", '  test("n", () => {\n  return\n'
                                                    "  expect(v).toBe(1)\n  })\n")}, [W]),
        ([W], {W: JS_DUP}, {W: JS_DUP.replace(JS_A, 'test("n", () => {\n  return\n' + JS_A + "})\n")}, [W]),
        ([W], {W: JS_ABC}, {W: JS_ABC.replace("  expect(got).toBe(1)", '  test("n", () => {}); return\n'
                                              "  expect(got).toBe(1)")}, [W]),  # its own lines, though n is new
        # a new class of new tests is only added; one named as an old class replaces it
        ([T], {T: PY}, {T: PY + NEW_CLASS}, []),
        ([T], {T: PY}, {T: PY + NEW_CLASS.replace("class U", "class T")}, [T]),
        # a runner file the base lacks switches tests off as an edited one does
        (["pytest.ini"], {"pytest.ini": ""}, {"pytest.ini": "[pytest]\naddopts = --ignore=tests\n"}, ["pytest.ini"]),
        (["tests/unit/conftest.py"], {}, {"tests/unit/conftest.py": "collect_ignore = [\"test_a.py\"]\n"},
         ["tests/unit/conftest.py"]),
        (["vitest.config.ts"], {}, {"vitest.config.ts": "export default { test: { exclude: ['**'] } }\n"},
         ["vitest.config.ts"]),
        # a test file renamed byte-equal to a name the runner still collects loses nothing; a spec outside
        # a tests folder is a test file by its name
        ([T, "tests/test_b.py"], {T: PY}, {T: "", "tests/test_b.py": PY}, []),
        ([T, "tests/b_checks.py"], {T: PY}, {T: "", "tests/b_checks.py": PY}, [T]),
        ([T, "tests/test_b.py"], {T: PY}, {T: "", "tests/test_b.py": PY.replace("1, 1", "1, 2")}, [T]),
        (["lib/calc_spec.rb"], {"lib/calc_spec.rb": RB}, {"lib/calc_spec.rb": RB.replace("eq(3)", "eq(4)")},
         ["lib/calc_spec.rb"]),
        ([T], {T: PY}, {T: PY.replace("(self):\n", "(self):\n        return\n")}, [T]),
        ([T], {T: PY}, {T: PY + "\n    def test_a(self): pass\n"}, [T]),
        ([T], {T: PY}, {T: PY.replace("    def test_a", "    @pytest.mark.skipif(True, reason=\"x\")\n    def test_a")}, [T]),
        ([T], {T: PY}, {T: PY.replace("    def test_a", "    @unittest.expectedFailure\n    def test_a")}, [T]),
        ([T, "tests/test_new.py"], {T: PY, "tests/test_new.py": ""}, {T: PY, "tests/test_new.py": PY}, []),
        (["tests/test_a.py"], {"tests/test_a.py": PY}, {"tests/test_a.py": PY.replace("1, 1", "1, 2")},
         ["tests/test_a.py"]),
        (["tests/test_a.py"], {"tests/test_a.py": PY}, {"tests/test_a.py": ""}, ["tests/test_a.py"]),
        (["tests/test_a.py"], {"tests/test_a.py": ""}, {"tests/test_a.py": PY}, []),
    ]

    def test_changed_ones(self):
        for files, before, after, want in self.CASES:
            with self.subTest(files=files, after=next(iter(after.values()))[-30:]):
                some = [p for p in files if reading.is_test(p) or reading.RUNNER.search(p)]
                self.assertEqual(reading.existing(*({p: side.get(p, "") for p in some} for side in (before, after))), want)


if __name__ == "__main__":
    unittest.main()
