"""How kept_tests.py reads a test file: each test by name (`test_names`) and by place (`test_spans`), its code
without strings and comments (`_blanked`), and whether a branch only added tests to it (`only_added`). Pure: texts in."""
from __future__ import annotations

import ast
import io
import re
import tokenize
from collections import Counter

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


def _blanked(text: str, py: bool) -> str:
    """`text` with each string and comment turned to spaces, its newlines kept: a skip quoted in a fixture string
    skips nothing (the kit's own test_flow_ready.py, test_integrate_args.py, test_review_pack.py read as skips).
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
    (one named as an old class replaces it). m3 review 2 MF-B: a new class of new tests is only added."""
    return [(a, b) for a, b, names, node in (_py_tests(after) if path.endswith(".py") else None) or ()
            if isinstance(node, ast.ClassDef) and names and not names & set(old)
            and not re.search(rf"(?<!\w){re.escape(node.name)}(?!\w)", before)]


def only_added(path: str, before: str, after: str) -> bool:
    """Whether `after` is `before` with new tests added and nothing else (audit 2026-12-21 F7: a test added beside
    the old ones needs no paper): each old test is still there, its own lines the same (m3 review 2 MF-A: cut in
    two by a new `def` and `return`), and the head's lines outside its new tests and new classes (`_new_classes`) are
    the base's, in order: a new test takes in no old line, a helper's or `setUp`'s neither (review 3 MF-D: a line
    diff missed that, and refused a JS test put between two old ones). A file whose tests are not read (`test_spans`
    finds none on the base), or an import or fixture added, is False.
    Known limits, a reader's (review pack) and no rule: an added test that changes shared state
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
