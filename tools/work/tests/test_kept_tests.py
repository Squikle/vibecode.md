"""tools/work/kept_tests.py: what keeps a project's tests through a merge: TEST GONE in each language and table
(`tests_gone`), TEST SKIP ADDED (`skips_added`), GATE LISTS (`lists_edited`), the existing tests a branch edits
(`existing`) and integrate.py's one `refusal`. `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kept_tests  # noqa: E402


PARAM = '''import pytest

@pytest.mark.parametrize("a, b", [
    (1, "x, (y]"),  # a comma, a bracket in a string
    pytest.param(2, "z", id="two"),
    (3, "w"),
])
def test_p(a, b): pass
'''
SUB = '''CASES = [  # (name, want)
    ("one", 1),
    ("two", 2),
]

class T(unittest.TestCase):
    def test_s(self):
        for name, want in CASES:
            with self.subTest(name):
                pass
        for x, y in [(1, 2), (3, 4)]:
            with self.subTest(x):
                pass
        for f in ["a", "b"]:
            print(f)
'''
EACH = '''const ROWS = [[0, 1], [2, 3]]
it.each(ROWS)("rows %i", (a, b) => {})
it.each([[1, 2], [3, 4], [5, 6]])("adds %i", (a, b) => {})
test.each`
  a    | b
  ${1} | ${2}
  ${3} | ${4}
`("doubles $a", ({ a, b }) => {})
'''
NAMED = '''ROWS = [
    (1, "x"),
    (2, "y"),
]

@pytest.mark.parametrize("a, b", ROWS)
def test_n(a, b): pass
'''
CLS = '''class T(unittest.TestCase):
    CASES = [
        ("one", 1),
        ("two", 2),
    ]

    def test_c(self):
        for name, want in self.CASES:
            with self.subTest(name):
                pass
'''


class TableCases(unittest.TestCase):
    """A case dropped from a table is a test gone (kit trial 2026-12-17: a dropped `subTest` row merged)."""
    CASES = [  # (file, before, after, report, what TEST GONE names, or "" for none)
        ("tests/test_p.py", PARAM, PARAM.replace('    (3, "w"),\n', ""), "", "1 table case(s) of tests/test_p.py"),
        ("tests/test_p.py", PARAM, PARAM.replace('(3, "w")', '(3, "v")'), "", ""),  # an edited row stays one
        ("tests/test_p.py", PARAM, PARAM.replace('(3, "w"),', '(3, "w"), (4, "u"),'), "", ""),
        ("tests/test_s.py", SUB, SUB.replace('    ("two", 2),\n', ""), "", "1 table case(s) of tests/test_s.py"),
        ("tests/test_s.py", SUB, SUB.replace("(3, 4)", ""), "", "1 table case(s) of tests/test_s.py"),
        ("tests/test_s.py", SUB, SUB.replace('["a", "b"]', '["a"]'), "", ""),  # a loop with no subTest is no table
        ("tests/test_s.py", SUB, SUB.replace('    ("two", 2),\n', ""), "## Removed tests\n\n- `test_s.py`: the "
         "owner's word\n", ""),
        ("web/e.test.js", EACH, EACH.replace(", [5, 6]", ""), "", "1 table case(s) of web/e.test.js"),
        ("web/e.test.js", EACH, EACH.replace(", [2, 3]", ""), "", "1 table case(s) of web/e.test.js"),
        ("web/e.test.js", EACH, EACH.replace("  ${3} | ${4}\n", ""), "", "1 table case(s) of web/e.test.js"),
        # fixes-5 review: a parametrize NAME (a surviving mutant), a class-attribute table, a longer name in the part
        ("tests/test_n.py", NAMED, NAMED.replace('    (2, "y"),\n', ""), "", "1 table case(s) of tests/test_n.py"),
        ("tests/test_c.py", CLS, CLS.replace('        ("two", 2),\n', ""), "", "1 table case(s) of tests/test_c.py"),
        ("tests/test_s.py", SUB, SUB.replace('    ("two", 2),\n', ""), "## Removed tests\n\n- `test_s.py.bak`: "
         "old\n", "1 table case(s) of tests/test_s.py"),
    ]

    def test_a_case_dropped_from_a_table_is_gone(self):
        for path, before, after, report, want in self.CASES:
            with self.subTest(path=path, want=want, after=after[-60:]):
                got = kept_tests.tests_gone({path: before}, {path: after}, report)
                self.assertEqual(got.startswith("TEST GONE: ") and want in got, bool(want), got)

    def test_a_case_moved_to_another_file_is_no_loss(self):
        moved = '@pytest.mark.parametrize("a, b", [(3, "w")])\ndef test_q(a, b): pass\n'
        for before in ({"tests/test_q.py": ""}, {}):  # a file the base lacks: the branch adds it (a surviving mutant)
            with self.subTest(before=before):
                self.assertEqual(kept_tests.tests_gone({"tests/test_p.py": PARAM, **before},
                                                       {"tests/test_p.py": PARAM.replace('    (3, "w"),\n', ""),
                                                        "tests/test_q.py": moved}, ""), "")


GO = "package x\n\nfunc TestAdds(t *testing.T) {}\n\nfunc TestSubs(t *testing.T) {\n\tt.Skip(\"later\")\n}\n"
RUST = "#[cfg(test)]\nmod tests {\n    #[test]\n    fn adds() {}\n\n    #[tokio::test]\n    #[should_panic]\n    async fn subs() {}\n}\n"
CS = ("public class MathTests {\n    [Fact]\n    public void Adds() {}\n\n    [Theory]\n    [InlineData(1)]\n"
      "    public async Task Subs(int a) {}\n\n    [TestMethod]\n    public void Muls() {}\n}\n")
JAVA = ("class MathTest {\n    @Test\n    void adds() {}\n\n    @ParameterizedTest\n    @ValueSource(ints = {1, 2})\n"
        "    public void subs(int a) {}\n}\n")
KOTLIN = "class MathTest {\n    @Test\n    fun adds() {}\n\n    @Test\n    fun `subs two`() {}\n}\n"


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

    def test_each_language_names_its_tests_and_a_dropped_one_is_gone(self):
        for path, text, names, by_name in self.CASES:
            with self.subTest(path):
                self.assertEqual(set(kept_tests.test_names(text)), names)
                self.assertEqual(bool(kept_tests.TEST_FILE.search(path)), by_name)
                self.assertEqual(kept_tests.test_files([path], lambda f: text), [path] if by_name or
                                 path.endswith(".rs") else [])
                one = sorted(names)[0]
                lost = kept_tests.tests_gone({path: text}, {path: text.replace(one, "renamed", 1)}, "")
                self.assertTrue(lost.startswith(f"TEST GONE: {one} "), lost)
                self.assertEqual(kept_tests.tests_gone({path: text}, {path: text}, ""), "")

    def test_a_rust_file_with_no_tests_on_the_base_is_no_test_file(self):
        self.assertEqual(kept_tests.test_files(["src/a.rs"], lambda f: "fn a() {}\n"), [])


PY = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(1, 1)\n"
TWO = PY + "\n    def test_b(self):\n        self.assertEqual(2, 2)\n"
SKIP_PY = "    @unittest.skip(\"x\")\n"


class Skips(unittest.TestCase):
    """A skip or focus marker added to a test file the merge base had never merges in silence."""
    CASES = [  # (path, before ("": a new file), after, skipped)
        ("tests/test_a.py", PY, PY.replace("    def test_a", "    @unittest.skip(\"flaky\")\n    def test_a"), True),
        ("tests/test_a.py", PY, PY.replace("1, 1)", "1, 1)\n        self.skipTest(\"later\")"), True),
        ("tests/test_a.py", PY, PY + "    def test_b(self):\n        pass\n", False),
        ("tests/test_a.py", "", PY.replace("    def test_a", "    @unittest.skip(\"x\")\n    def test_a"), False),
        ("tests/test_a.py", PY.replace("    def test_a", "    @unittest.skip(\"x\")\n    def test_a"), PY, False),
        ("web/a.test.js", 'test("a", () => {})\n', 'test.skip("a", () => {})\n', True),
        ("web/a.test.js", 'it("a", () => {})\n', 'it.only("a", () => {})\n', True),
        ("web/a.test.js", 'it("a", () => {})\n', 'xit("a", () => {})\n', True),
        ("pkg/a_test.go", GO, GO.replace("func TestAdds(t *testing.T) {}", "func TestAdds(t *testing.T) { t.Skip() }"),
         True),
        ("tests/math.rs", RUST, RUST.replace("    fn adds", "    #[ignore]\n    fn adds"), True),
        ("Tests/MathTests.cs", CS, CS.replace("[Fact]", "[Fact(Skip = \"later\")]"), True),
        ("Tests/MathTests.cs", CS, CS.replace("[TestMethod]", "[TestMethod]\n    [Ignore]"), True),
        ("src/test/java/x/MathTest.java", JAVA, JAVA.replace("@Test", "@Test\n    @Disabled"), True),
        *[("tests/test_a.py", PY, PY.replace("    def test_a", f"    {mark}\n    def test_a"), True) for mark in (
            "@pytest.mark.skipif(True, reason=\"x\")", "@pytest.mark.skip(reason=\"x\")", "@unittest.expectedFailure",
            "@expectedFailure", "@unittest.skipIf(True, \"x\")")],
        *[("web/a.spec.ts", f'{call}("a", () => {{}})\n', f'{call}.fixme("a", () => {{}})\n', True)
          for call in ("test", "it", "describe")],
        ("web/a.spec.ts", 'test("a", () => {})\n', 'test("a", () => {})\ntest("b", () => {})\n', False),
        ("tests/test_a.py", PY, PY.replace("1, 1)", "1, 1)\n        raise unittest.SkipTest(\"x\")"), True),
        ("web/a.spec.ts", 'test("a", () => {})\n', 'test.fail("a", () => {})\n', True),
        ("web/a.spec.ts", 'test("a", () => {})\n', 'test("a", () => { expect(fail()).toBe(1) })\n', False),
        # a skip in a fixture string, a comment or a docstring skips nothing (the kit's own test_flow_ready.py:412,
        # test_integrate_args.py:63, test_review_pack.py:170 read as skips); a real conditional skip still counts
        *[("tests/test_a.py", PY, PY + line, False) for line in (
            "SKIPPED = {\"tests/test_seed.py\": SEED.replace(\"    def test_strict\", \"    @unittest.skip('flaky')\\n"
            "    def test_strict\")}\n",
            "    def test_b(self):\n        cases = [(\"skip added\", {\"t.py\": T.replace(\"    def test_a\", "
            "\"    @unittest.skip('red')\\n    def test_a\")})]\n",
            "    def test_c(self):\n        write(\"tests/test_m.py\", T.replace(\"    def test_a\", "
            "\"    @unittest.skip('slow')\\n    def test_a\"))\n",
            "    def test_d(self):\n        \"\"\"@unittest.skip on the old one; pytest.skip(), self.skipTest().\"\"\"\n"
            "        # @unittest.expectedFailure was here\n        self.assertEqual(f'{x}xit(', 1)\n")],
        *[("tests/test_a.py", PY, PY.replace("    def test_a", f"    {mark}\n    def test_a"), True) for mark in (
            "@unittest.skipIf(shutil.which(\"git\") is None, \"no git\")", "@unittest.skipUnless(TEMPLATE, \"a jobs.json\")",
            "@unittest.skipIf(NODE is None or GIT is None, \"no node or git\")")],
        ("tests/test_a.py", PY, PY.replace("import unittest\n", "import unittest\nnp = pytest.importorskip(\"numpy\")\n"),
         True),
        ("tests/test_a.py", PY, PY.replace("1, 1)", "1, 1)\n        pytest.importorskip(\"numpy\")"), True),
        # a skip moved from one test to another nets to the same count: the names differ
        ("tests/test_a.py", TWO.replace("    def test_a", SKIP_PY + "    def test_a"),
         TWO.replace("    def test_b", SKIP_PY + "    def test_b"), True),
        ("tests/test_a.py", TWO.replace("    def test_a", SKIP_PY + "    def test_a"),
         TWO.replace("    def test_a", SKIP_PY + "    def test_a").replace("(1, 1)", "(1, 2)"), False),
        ("web/a.spec.ts", 'test.skip("a", () => {})\ntest("b", () => {})\n', 'test("a", () => {})\ntest.skip("b", () => {})\n',
         True),
        ("web/a.spec.ts", 'test("a", () => {})\n', 'test("a", () => { run("test.skip(\\"x\\")") })\n// it.only(\n', False),
        # Go, Rust, C#, Java/Kotlin: a marker in a string or comment is none; one moved to another test is one added
        ("pkg/a_test.go", GO, GO.replace("func TestAdds(t *testing.T) {}",
                                         "func TestAdds(t *testing.T) { s := `t.Skip()`; _ = s } // t.Skip()"), False),
        ("pkg/a_test.go", GO, GO.replace('\tt.Skip("later")\n', "").replace("func TestAdds(t *testing.T) {}",
                                                                         "func TestAdds(t *testing.T) { t.Skip() }"), True),
        ("tests/math.rs", RUST, RUST.replace("    fn adds() {}", "    fn adds() { let s = \"#[ignore]\"; } /* #[ignore] */"),
         False),
        ("tests/math.rs", RUST.replace("    fn adds", "    #[ignore]\n    fn adds"),
         RUST.replace("    async fn subs", "    #[ignore]\n    async fn subs"), True),
        ("Tests/MathTests.cs", CS, CS.replace("[Fact]", "[Fact] // [Ignore] Skip = \"x\"").replace(
            "public void Adds() {}", "public void Adds() { var s = \"[Ignore]\"; }"), False),
        ("Tests/MathTests.cs", CS.replace("[Fact]", "[Fact(Skip = \"x\")]"),
         CS.replace("[TestMethod]", "[TestMethod]\n    [Ignore]"), True),
        ("src/test/java/x/MathTest.java", JAVA, JAVA.replace("@Test", "@Test // @Disabled", 1).replace(
            "void adds() {}", "void adds() { String s = \"@Disabled @Ignore\"; }"), False),
        ("src/test/java/x/MathTest.java", JAVA.replace("@Test", "@Disabled\n    @Test", 1),
         JAVA.replace("@ParameterizedTest", "@Disabled\n    @ParameterizedTest"), True),
        ("app/src/test/kotlin/MathTest.kt", KOTLIN, KOTLIN.replace("@Test", "@Test // @Disabled", 1), False),
    ]

    def test_an_added_skip_on_an_existing_file_is_named(self):
        for path, before, after, skipped in self.CASES:
            with self.subTest(path=path, after=after[-50:]):
                self.assertEqual(kept_tests.skips_added({path: before}, {path: after}), [path] if skipped else [])


class Refusal(unittest.TestCase):
    """integrate.py's one check of a branch's diff: each refusal and the coordinator's way through."""
    SKIPPED = {"tests/test_a.py": PY.replace("    def test_a", "    @unittest.skip(\"x\")\n    def test_a")}
    LISTED = ["tools/ci/known-reds.json"]
    CASES = [  # (files besides the test files, after, --allow-test-skip, --allow-gate-lists, what the refusal starts with)
        ([], SKIPPED, None, None, "TEST SKIP ADDED: tests/test_a.py"),
        ([], SKIPPED, "a platform's own test, the owner's word", None, "EXISTING TESTS EDITED: the branch edits tests/test_a.py"),
        (LISTED, {"tests/test_a.py": PY}, None, None, "GATE LISTS: the branch edits tools/ci/known-reds.json"),
        (["tools/ci/blind-ok.json"], {"tests/test_a.py": PY}, None, None, "GATE LISTS: the branch edits tools/ci/blind"),
        (LISTED, {"tests/test_a.py": PY}, None, "a flake listed with its row", ""),
        (["tools/ci/ci.json"], {"tests/test_a.py": PY}, None, None, ""),  # shown to the reviewer, never refused
        ([], {"tests/test_a.py": PY.replace("def test_a", "def test_b")}, "x", "y", "TEST GONE: test_a"),
    ]

    def test_each_refusal_and_its_way_through(self):
        for files, after, skip_why, lists_why, want in self.CASES:
            with self.subTest(files=files, skip=skip_why, lists=lists_why):
                got = kept_tests.refusal(["tests/test_a.py", *files], {"tests/test_a.py": PY}, after, "", skip_why,
                                         lists_why)
                self.assertTrue(got.startswith(want) and bool(got) == bool(want), got)


STRONG = ("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        out = run(1)\n"
          "        self.assertEqual(out, 2)\n        self.assertIn(\"x\", log())\n\n    def test_b(self):\n"
          "        self.assertTrue(ok())\n")
JS_STRONG = 'test("a", () => {\n  expect(add(1, 2)).toBe(3)\n  expect(log()).toContain("x")\n})\n'
GO_STRONG = ('package x\n\nfunc TestAdds(t *testing.T) {\n\tif add(1, 2) != 3 {\n\t\tt.Errorf("add")\n\t}\n'
             '\tif add(2, 2) != 4 {\n\t\tt.Fatalf("add")\n\t}\n}\n')


class Weakened(unittest.TestCase):
    """An existing test that keeps its name but checks less (P3 R-A follow-up 2, planted cheats): its body emptied,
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
        # m3 review MF3: a file a side cannot read is named, never skipped (a BOM is read past)
        (T, "\ufeff" + STRONG, "\ufeff" + STRONG.replace("self.assertTrue(ok())", "pass"), ["tests/test_a.py::T.test_b"]),
        (T, STRONG, STRONG.replace("def test_b(self):", "def test_b(self)"), ["tests/test_a.py::* (not readable)"]),
        (T, *(s.encode("utf-16").decode("utf-8", "replace") for s in (STRONG, STRONG.replace("ok()", "True"))),
         ["tests/test_a.py::* (not readable)"]),
        # MF2: a test file renamed (or split) and emptied is compared where its tests went
        (T, {T: STRONG, "tests/test_a2.py": ""}, {T: "", "tests/test_a2.py": STRONG.replace("self.assertTrue(ok())",
                                                                                          "pass")}, ["tests/test_a.py::T.test_b"]),
    ]

    def test_an_existing_test_that_checks_less_is_named(self):
        for path, before, after, want in self.CASES:
            with self.subTest(path=path, after=str(after)[-60:]):
                b, a = (before, after) if isinstance(before, dict) else ({path: before}, {path: after})
                self.assertEqual(kept_tests.weakened(*kept_tests.texts(list(b), b.get, a.get)), want)

    def test_the_merge_refuses_it_until_the_report_says_why(self):
        before, after = {self.T: STRONG}, {self.T: STRONG.replace("self.assertTrue(ok())", "self.assertTrue(True)")}
        edited = {self.T: STRONG.replace("run(1)", "run(2)")}
        for after, report, want in (
                (after, "", "EXISTING TESTS WEAKENED: tests/test_a.py::T.test_b"),
                (after, "## Existing test changes\n\n- `test_b`: ok() is gone, the spec's rule 2\n", ""),
                # m3 review MF5: `None.` or a line on another test explains no weakened or edited test
                (after, "## Existing test changes\n\nNone.\n", "EXISTING TESTS WEAKENED: tests/test_a.py::T.test_b"),
                (after, "## Existing test changes\n\n- `test_a`: renamed\n", "EXISTING TESTS WEAKENED"),
                (edited, "", "EXISTING TESTS EDITED: the branch edits tests/test_a.py"),
                (edited, "## Existing test changes\n\n- `test_a`: run(2) is the spec's new input\n", "")):
            with self.subTest(report=report):
                got = kept_tests.refusal([self.T], before, after, report, None, None)
                self.assertTrue(got.startswith(want) and bool(got) == bool(want), got)


class Existing(unittest.TestCase):
    """The existing tests and gate files a branch edits: any line added to or taken from a test file the base had
    (a `return` or a decorator put in, a test of the same name appended), unless it only adds new tests (audit
    2026-12-21 F7); a new test file is none, a new runner file is one; a test file by its name or folder in any
    language (m3 review MF4)."""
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
        # m3 review 2 MF-A: an old test cut in two by a new one, or wrapped in a new one, no longer runs
        ([T], {T: CUT}, {T: CUT.replace("        check", "\n    def test_more(self):\n        return\n        check")}, [T]),
        (["web/a.test.js"], {"web/a.test.js": JS_STRONG}, {"web/a.test.js": 'test("more", () => {\n  return\n' +
                                                                            JS_STRONG + "})\n"}, ["web/a.test.js"]),
        (["web/a.test.js"], {"web/a.test.js": JS_STRONG}, {"web/a.test.js": 'test("more", { skip: true }, () => {\n' +
                                                                            JS_STRONG + "})\n"}, ["web/a.test.js"]),
        # review 3 MF-D: a new test between old ones is only added, whatever its text holds and its neighbours share (a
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
        # MF-B: a new class of new tests is only added; one named as an old class replaces it
        ([T], {T: PY}, {T: PY + NEW_CLASS}, []),
        ([T], {T: PY}, {T: PY + NEW_CLASS.replace("class U", "class T")}, [T]),
        # MF-C: a runner file the base lacks switches tests off as an edited one does
        (["pytest.ini"], {"pytest.ini": ""}, {"pytest.ini": "[pytest]\naddopts = --ignore=tests\n"}, ["pytest.ini"]),
        (["tests/unit/conftest.py"], {}, {"tests/unit/conftest.py": "collect_ignore = [\"test_a.py\"]\n"},
         ["tests/unit/conftest.py"]),
        (["vitest.config.ts"], {}, {"vitest.config.ts": "export default { test: { exclude: ['**'] } }\n"},
         ["vitest.config.ts"]),
        # m7: a test file renamed byte-equal to a name the runner still collects loses nothing; m9: a spec outside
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
        (["tests/test_a.py", "tools/ci/ci.json", "tools/ci/known-reds.json"], {"tests/test_a.py": PY},
         {"tests/test_a.py": PY}, ["tools/ci/known-reds.json", "tools/ci/ci.json"]),
    ]

    def test_existing_names_each_edited_test_and_gate_file(self):
        for files, before, after, want in self.CASES:
            with self.subTest(files=files, after=next(iter(after.values()))[-30:]):
                self.assertEqual(kept_tests.edited(files, lambda f: before.get(f, ""), lambda f: after.get(f, "")),
                                 want)


if __name__ == "__main__":
    unittest.main()
