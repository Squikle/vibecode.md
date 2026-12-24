"""Reads test files: which file is one, each test by name and by place, and which tests check less than before. For `kit pack`
and `kit prove`. Texts in, names out."""
from __future__ import annotations

import ast
import io
import re
import tokenize
from collections import Counter

# Python and JavaScript by their usual names; Go, Rust, C#, Java and Kotlin by their own conventions
TEST_FILE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$|\.(test|spec)\.[cm]?[jt]sx?$"
                       r"|(^|/)__tests__/[^/]+\.[cm]?[jt]sx?$|_test\.go$|(^|/)tests/[^/]+\.rs$"
                       r"|Tests?\.(cs|java|kt)$|(^|/)src/test/.+\.(java|kt)$")
TEST_WORD = re.compile(r"(^|/)([^/]*[_.-])?(tests?|specs?)([_.-][^/]*)?\.\w+$|[a-z0-9](Tests?|Spec)\.\w+$")
# what switches tests off from outside a test file. Not read: `pyproject.toml`, `package.json`, `vite.config.*`
RUNNER = re.compile(r"(^|/)(conftest\.py|pytest\.ini|tox\.ini|(vitest|jest|playwright)\.config\.[cm]?[jt]s)$")
CODE = re.compile(r"\.(py|[cm]?[jt]sx?|go|rs|java|kt|cs|rb|php|swift|c|cc|cpp|h|vue|svelte)$")
TESTISH = re.compile(r"(^|/)(tests?|__tests__|e2e|spec)/")  # a helper or fixture beside the tests is a test change
TEST_NAME = re.compile(r"^\s*(?:async\s+)?def\s+(test\w*)\s*\(|(?<![.\w])(?:test|it)\s*\(\s*([\"'`])(.+?)\2"
                       r"|(?<![.\w])(?:test|it)\.each\b[\s\S]*?[)`]\s*\(\s*([\"'`])(.+?)\4", re.M)
OTHER_NAME = re.compile(  # each alternative's one group: the name
    r"^func\s+(Test\w*)\s*\("  # Go
    r"|#\[(?:tokio::)?test\](?:\s*#\[[^\]]*\])*\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+(\w+)"  # Rust
    r"|\[(?:Fact|Theory|Test|TestMethod|DataTestMethod|TestCase)\b[^\]]*\](?:\s*\[[^\]]*\])*\s*"  # C#
    r"(?:(?:public|private|protected|internal|static|async|virtual|override)\s+)*[\w<>\[\],.?]+\s+(\w+)\s*\("
    r"|@(?:Test|ParameterizedTest|RepeatedTest)\b(?:\([^)]*\))?(?:\s*@\w+(?:\([^)]*\))?)*\s*"  # Java, Kotlin
    r"(?:(?:public|private|protected|internal|static|final|open|suspend|override)\s+)*"
    r"(?:fun\s+(?:`([^`]+)`|(\w+))|[\w<>\[\],.?]+\s+(\w+))\s*\(", re.M)


def test_names(text: str) -> Counter:
    """Each test a file defines, by name: a Python `def test_*`, a JS `test("...")`, `it("...")` or
    `it.each(..)("...")`, a Go `func Test*`, a Rust `#[test] fn`, a C# `[Fact]`/`[Theory]`/`[Test]`/`[TestMethod]`
    method, a Java or Kotlin `@Test` one."""
    return (Counter(m.group(1) or m.group(3) or m.group(5) for m in TEST_NAME.finditer(text))
            + Counter(next(g for g in m.groups() if g) for m in OTHER_NAME.finditer(text)))


OPEN, CLOSE = "([{", ")]}"


def _skip(text: str, i: int, py: bool) -> int:
    """The index after a string or comment starting at `i`, or `i` when none starts there."""
    if text.startswith(("'''", '"""'), i) and py:
        end = text.find(text[i:i + 3], i + 3)
        return len(text) if end < 0 else end + 3
    if text[i] in "'\"`":
        j = i + 1
        while j < len(text) and text[j] != text[i] and (text[i] == "`" or text[j] != "\n"):
            j += 2 if text[j] == "\\" else 1
        return j + 1
    if text.startswith("#" if py else "//", i):
        end = text.find("\n", i)
        return len(text) if end < 0 else end
    return i


def _group(text: str, i: int, py: bool) -> tuple[int, list[str]]:
    """(the index after the bracket group opening at `i`, the texts of its top-level items)."""
    depth, j, items, start = 0, i, [], i + 1
    while j < len(text):
        if (k := _skip(text, j, py)) != j:
            j = k
            continue
        c = text[j]
        if c in OPEN:
            depth += 1
        elif c in CLOSE:
            depth -= 1
            if depth == 0:
                return j + 1, [s for s in items + [text[start:j]] if s.strip()]
        elif c == "," and depth == 1:
            items.append(text[start:j])
            start = j + 1
        j += 1
    return j, []


TABLE = re.compile(r"\bparametrize\s*\(|^[ \t]*(?:async\s+)?for\b[^\n]*?\bin\s+"
                   r"(?=[\[(]|(?:self\.|cls\.)?[A-Za-z_]\w*\s*:)"
                   r"|(?<![.\w])(?:test|it|describe)\.each\s*(?=[\[(`])", re.M)


def _named(text: str, name: str, py: bool) -> list[str]:
    decl = r"^[ \t]*(?:(?:export\s+)?(?:const|let|var)\s+)?"  # a JS table; indented: a class attribute (`self.CASES`)
    m = re.search(rf"{decl}{re.escape(name)}\s*(?::[^=\n]*)?=\s*(?=[\[(])", text, re.M)
    return _group(text, m.end(), py)[1] if m else []


def table_rows(text: str, py: bool) -> int:
    """The rows of the tables that a test file walks: a `parametrize` list, a list that a loop with `subTest` goes through (in place
    or by a name the file gives it), `it.each`. Not read: a table built by code, a loop without `subTest`."""
    n = 0
    for m in TABLE.finditer(text):
        at, word = m.end(), m.group(0)
        if word.startswith("parametrize"):
            end, args = _group(text, at - 1, py)
            values = args[1].strip() if len(args) > 1 else ""
            n += len(_group(values, 0, py)[1]) if values[:1] in OPEN else len(_named(text, values, py))
        elif word.lstrip().startswith(("for", "async")):
            if name := re.match(r"(?:self\.|cls\.)?([A-Za-z_]\w*)", text[at:]):
                end, rows = at + len(name.group(0)), _named(text, name.group(1), py)
            else:
                end, rows = _group(text, at, py)
            n += len(rows) if "subTest(" in text[end:end + 300] else 0
        else:  # `it.each([..])`, `it.each(NAME)` or `` it.each`..` ``
            at = re.compile(r"\(?\s*").match(text, at).end() if text[at] == "(" else at
            if text[at:at + 1] == "`":
                end = text.find("`", at + 1)
                n += max(sum(1 for line in text[at + 1:end].splitlines() if line.strip()) - 1, 0)
            elif name := re.match(r"[A-Za-z_]\w*", text[at:]):
                n += len(_named(text, name.group(0), py))
            elif text[at:at + 1] in OPEN:
                n += len(_group(text, at, py)[1])
    return n


def _blanked(text: str, py: bool) -> str:
    """`text` with each string and comment turned to spaces, its newlines kept: a skip quoted in a fixture string
    skips nothing.
    Python by `tokenize`; else, or a file tokenize refuses, by `_skip` and `/* */`."""
    out = list(text)
    if py:
        kinds = {tokenize.STRING, tokenize.COMMENT, *(getattr(tokenize, k) for k in ("FSTRING_MIDDLE", "TSTRING_MIDDLE")
                                                       if hasattr(tokenize, k))}
        starts = [0]
        for line in text.split("\n"):
            starts.append(starts[-1] + len(line) + 1)
        try:
            for tok in tokenize.generate_tokens(io.StringIO(text).readline):
                if tok.type in kinds:
                    out[starts[tok.start[0] - 1] + tok.start[1]:starts[tok.end[0] - 1] + tok.end[1]] = [
                        c if c == "\n" else " " for c in text[starts[tok.start[0] - 1] + tok.start[1]:
                                                               starts[tok.end[0] - 1] + tok.end[1]]]
            return "".join(out)
        except (tokenize.TokenError, SyntaxError):
            out = list(text)
    i = 0
    while i < len(text):
        end = text.find("*/", i + 2) if not py and text.startswith("/*", i) else -2
        k = _skip(text, i, py) if end == -2 else len(text) if end < 0 else end + 2
        out[i:k] = [c if c == "\n" else " " for c in text[i:k]]
        i = max(k, i + 1)
    return "".join(out)


def _py_tests(text: str) -> list[tuple[int, int, set[str], ast.AST]] | None:
    """(first line with its decorators, last line, the test names it holds, its node) of each test function
    (`T.test_a`) and each class in a Python file; None when it does not parse."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    out: list = []

    def walk(body, prefix):
        for n in body:
            first = min([d.lineno for d in getattr(n, "decorator_list", [])] + [getattr(n, "lineno", 0)])
            if isinstance(n, ast.ClassDef):
                at = len(out)
                walk(n.body, f"{prefix}{n.name}.")
                out.append((first, n.end_lineno, set().union(*(s[2] for s in out[at:]
                                                               if not isinstance(s[3], ast.ClassDef))), n))
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test"):
                out.append((first, n.end_lineno, {prefix + n.name}, n))
    walk(tree.body, "")
    return out


def _other_tests(text: str) -> list[tuple[int, int, str]]:
    """(start, end of the match, name) of each test a non-Python file defines (`test_names`), by place."""
    return sorted([(m.start(), m.end(), m.group(3) or m.group(5)) for m in TEST_NAME.finditer(text) if not m.group(1)]
                  + [(m.start(), m.end(), next(g for g in m.groups() if g)) for m in OTHER_NAME.finditer(text)])


def test_spans(path: str, text: str) -> dict[str, tuple[int, int]] | None:
    """{test name: (first line, last line)}; None when a Python file does not parse. Python by `ast` (decorators
    in); else the test call's own parens (`it("a", () => {..})`), and a `{..}` body right after them (Go, Java), up
    to the first closing line at the test's own indent. A name held twice keeps its last place."""
    if path.endswith(".py"):
        scopes = _py_tests(text)
        return None if scopes is None else {
            next(iter(n)): (a, b) for a, b, n, node in scopes if not isinstance(node, ast.ClassDef)}
    code, out = _blanked(text, False), {}
    for start, end, name in _other_tests(text):
        paren = code.rfind("(", start, end) if "(" in code[start:end] else code.find("(", end)
        stop = _group(code, paren, False)[0] if paren >= 0 else end
        if body := re.compile(r"\s*\{").match(code, stop):
            stop = _group(code, body.end() - 1, False)[0]
        indent = re.compile(r"[ \t]*").match(text, text.rfind("\n", 0, start + 1) + 1).group(0)
        if close := re.compile(rf"^{indent}(?:\}}?\)|\}}[ \t]*$)", re.M).search(code, end, stop):
            stop = close.end()  # an apostrophe or a bracket in a regex hid the end: the closing line at its indent
        out[name] = (code.count("\n", 0, start) + 1, code.count("\n", 0, stop) + 1)
    return out


def _new_classes(path: str, before: str, after: str, old: dict) -> list[tuple[int, int]]:
    """The spans of the Python classes `after` adds: each test in one is new and its name is nowhere in `before`
    (one named as an old class replaces it)."""
    return [(a, b) for a, b, names, node in (_py_tests(after) if path.endswith(".py") else None) or ()
            if isinstance(node, ast.ClassDef) and names and not names & set(old)
            and not re.search(rf"(?<!\w){re.escape(node.name)}(?!\w)", before)]


def only_added(path: str, before: str, after: str) -> bool:
    """Whether `after` is `before` with new tests added and nothing else: each old test is still there, its own lines the same cut in
    two by a new `def` and `return`), and the head's lines outside its new tests and new classes (`_new_classes`) are
    the base's, in order: a new test takes in no old line, a helper's or `setUp`'s neither a line
    diff missed that, and refused a JS test put between two old ones). A file whose tests are not read (`test_spans`
    finds none on the base), or an import or fixture added, is False.
    Known limits: an added test that changes shared state
    (`T.test_add = lambda s: None`) or focuses itself (`test.only`, `{ only: true }`) passes, and so does code on a
    new test's own first or last line (`test("n", () => {}); return`); a new `describe` around new tests does not
    (the wrapper is in no test), nor a renamed file that also gains a test (its old name reads as emptied)."""
    old, new = test_spans(path, before), test_spans(path, after)
    if not old or new is None or not set(old) <= set(new):
        return False
    a_lines, b_lines = before.splitlines(), after.splitlines()
    own = lambda text, span: [s.rstrip() for s in text[span[0] - 1:span[1]] if s.strip()]
    fresh = [s for n, s in new.items() if n not in old] + _new_classes(path, before, after, old)
    if any(own(a_lines, old[n]) != own(b_lines, new[n]) for n in old):
        return False
    rest = [s.rstrip() for i, s in enumerate(b_lines, 1) if s.strip() and not any(x <= i <= y for x, y in fresh)]
    return rest == [s.rstrip() for s in a_lines if s.strip()]


def is_test(path: str) -> bool:
    return bool(TEST_FILE.search(path) or CODE.search(path) and (TEST_WORD.search(path) or TESTISH.search(path)))


SKIP = re.compile(r"@(?:unittest\.)?skip\w*|\bskipTest\(|\bSkipTest\(|\bpytest\.(?:mark\.)?(?:skip\w*|xfail|importorskip)\b|"
                  r"@(?:unittest\.)?expectedFailure\b|"
                  r"\b(?:it|test|describe)\.(?:skip(?:If)?|runIf|todo|only|fixme|fails?)\b|\bskip\w*\s+as\s+\w|\b__test__\s*=\s*False\b|\bx(?:it|test|describe)\(|"
                  r"@Disabled\b|@Ignore\b|\bt\.Skip\w*\(|#\[ignore\b|\bSkip\s*=|\[Ignore\b")

ASSERT = re.compile(r"\bassert\w*!?\s*\(|\bexpect\s*\(|\bAssert(?:That)?\.\w+\s*\(|\bt\.(?:Error|Fatal)\w*\s*\("
                    r"|\brequire\.\w+\s*\(|\bverify\s*\(")


def _checks(node) -> tuple[int, bool]:
    """(the asserts a Python test runs: up to its first top-level `return` or `raise`, none of constants alone,
    whether its body checks nothing: `pass`, a docstring, a bare `return`, constant asserts)."""
    def an_assert(x):
        if isinstance(x, ast.Assert):
            return not isinstance(x.test, ast.Constant)
        f = getattr(x, "func", None) if isinstance(x, ast.Call) else None
        name = getattr(f, "attr", None) or getattr(f, "id", "") or ""
        if name.startswith("fail") or name == "raises":
            return True
        return name.startswith("assert") and not all(isinstance(a, ast.Constant) for a in [*x.args, *(
            k.value for k in x.keywords)])
    live = []
    for s in node.body:
        live.append(s)
        if isinstance(s, (ast.Return, ast.Raise)):
            break
    empty = all(isinstance(s, ast.Pass) or isinstance(s, ast.Return) and s.value is None or isinstance(s, ast.Expr)
                and (isinstance(s.value, ast.Constant) or isinstance(s.value, ast.Call) and not an_assert(s.value)
                     and getattr(getattr(s.value, "func", None), "attr", "").startswith("assert"))
                for s in node.body)
    return sum(an_assert(x) for s in live for x in ast.walk(s)), empty


def _strength(path: str, text: str) -> dict[str, tuple[int, bool]] | None:
    """{test name: `_checks`} of a file; a non-Python test's asserts counted (`ASSERT`) up to the next test."""
    if path.endswith(".py"):
        scopes = _py_tests(text)
        return None if scopes is None else {
            next(iter(names)): _checks(n) for _, _, names, n in scopes if not isinstance(n, ast.ClassDef)}
    code, tests, out = _blanked(text, False), _other_tests(text), Counter()
    for i, (a, _, name) in enumerate(tests):
        out[name] += len(ASSERT.findall(code, a, tests[i + 1][0] if i + 1 < len(tests) else len(code)))
    return {n: (c, c == 0) for n, c in out.items()}


def weakened(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """`path::test` of each test the base and the head both hold that checks less on the head: fewer live,
    non-constant asserts (an assert dropped or made `assertTrue(True)`, a `return` above them), or a body that now
    checks nothing (`pass`). A test no longer in its file is compared where the head holds its name once
    (a file renamed and emptied). A file a side cannot parse is `path::* (not readable)`. A test gone is `tests_gone`'s."""
    def read(texts):
        tests, bad = {}, set()
        for p, t in texts.items():
            if t and (s := _strength(p, t)) is None:
                bad.add(p)
            elif t:
                tests.update({(p, n): v for n, v in s.items()})
        return tests, bad
    (old, bad_old), (new, bad_new) = read(before), read(after)
    once = Counter(n for _, n in new)
    moved = {n: v for (_, n), v in new.items() if once[n] == 1}
    out = [f"{p}::* (not readable)" for p in sorted(bad_old | bad_new) if before.get(p) and after.get(p)]
    for (p, n), v in old.items():
        if (w := new.get((p, n)) or moved.get(n)) and (w[0] < v[0] or w[1] and not v[1]):
            out.append(f"{p}::{n}")
    return sorted(out)


def existing(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """The test files the base had that the change deletes or changes, and each runner file it adds (`RUNNER`). A line added
    counts (a `return` or a decorator put above an assert deletes no line), unless it only adds new tests (`only_added`); a new
    test file is none, nor one moved or renamed byte-equal to a name the runner collects (`TEST_FILE`). Known limit: only the
    name is read, so a move to a folder the runner does not walk (`attic/test_a.py`) passes."""
    lines = lambda t: [line.rstrip() for line in t.splitlines() if line.strip()]
    moved = {t for q, t in after.items() if t and not before.get(q) and TEST_FILE.search(q)}
    return sorted(p for p, t in before.items() if (t or RUNNER.search(p) and after.get(p))
                  and lines(t) != lines(after.get(p, "")) and not only_added(p, t, after.get(p, ""))
                  and not (t and not after.get(p) and t in moved))
