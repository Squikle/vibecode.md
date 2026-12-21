"""What keeps a project's tests through a merge. `refusal` is integrate.py's check of a branch's diff before it
merges: TEST GONE (`tests_gone`), TEST SKIP ADDED (`skips_added`), GATE LISTS (`lists_edited`) and NO TEST
(`untested`). `existing` names the tests and gate files the merge base had that the branch edits: the review pack
shows them whole (`review-pack.py`), the report says why (`ready_check.py`, `unexplained`), the review signs them
(`merge_gate.py`). Pure: paths and texts in, a refusal or a list out."""
from __future__ import annotations

import ast
import io
import re
import tokenize
from collections import Counter

# A builder told to "extend a table" folded a project's own tests into one renamed table test (trial runs, 2 of 2):
# each test name a branch's test files lose is named in its report's `## Removed tests`, with why, or never merges.
# A case dropped from a table counts too (kit trial 2026-12-17: a dropped `subTest` row passed): the rows of each
# `parametrize` list, list a `subTest` loop walks (inline or a NAME the file assigns) and `it.each` list or template,
# summed over the changed test files, so a row moved to another file is no loss and an edited row stays one row.
# Not read: a file named otherwise (`helpers_spec.py`), a table built by code: those removals are the report's to name.
# Go, Rust, C#, Java and Kotlin by their own conventions; a Rust source file holding `#[test]`s on the merge base too.
TEST_FILE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$|\.(test|spec)\.[cm]?[jt]sx?$"
                       r"|(^|/)__tests__/[^/]+\.[cm]?[jt]sx?$|_test\.go$|(^|/)tests/[^/]+\.rs$"
                       r"|Tests?\.(cs|java|kt)$|(^|/)src/test/.+\.(java|kt)$")
RUST_HOST = re.compile(r"#\[(?:cfg\(test\)|(?:tokio::)?test)\]")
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
REMOVED = re.compile(r"^#{2,4}\s+Removed tests\s*$(.*?)(?=^#{1,4}\s|\Z)", re.M | re.S)


def test_names(text: str) -> Counter:
    """Each test a file defines, by name: a Python `def test_*`, a JS `test("...")`, `it("...")` or
    `it.each(..)("...")`, a Go `func Test*`, a Rust `#[test] fn`, a C# `[Fact]`/`[Theory]`/`[Test]`/`[TestMethod]`
    method, a Java or Kotlin `@Test` one."""
    return (Counter(m.group(1) or m.group(3) or m.group(5) for m in TEST_NAME.finditer(text))
            + Counter(next(g for g in m.groups() if g) for m in OTHER_NAME.finditer(text)))


TABLE = re.compile(r"\bparametrize\s*\(|^[ \t]*(?:async\s+)?for\b[^\n]*?\bin\s+"
                   r"(?=[\[(]|(?:self\.|cls\.)?[A-Za-z_]\w*\s*:)"
                   r"|(?<![.\w])(?:test|it|describe)\.each\s*(?=[\[(`])", re.M)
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


def _named(text: str, name: str, py: bool) -> list[str]:
    decl = r"^[ \t]*(?:(?:export\s+)?(?:const|let|var)\s+)?"  # a JS table; indented: a class attribute (`self.CASES`)
    m = re.search(rf"{decl}{re.escape(name)}\s*(?::[^=\n]*)?=\s*(?=[\[(])", text, re.M)
    return _group(text, m.end(), py)[1] if m else []


def table_rows(text: str, py: bool) -> int:
    """The cases of the tables a test file reads (`TABLE`)."""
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


def tests_gone(before: dict[str, str], after: dict[str, str], report: str) -> str:
    """integrate.py's TEST GONE, or "": `before`/`after` are the test files a branch changes ({path: text} on its merge
    base, on its head; a file gone is ""). A name `before` holds more often than `after` is gone, unless a
    `## Removed tests` part of `report` names it. A file that gains a test is a changed one, so a move is no loss.
    Table cases count the same way, summed: fewer on the head is a loss unless the part names each file that lost
    some."""
    lost = sum((test_names(t) for t in before.values()), Counter()) - sum((test_names(t) for t in after.values()),
                                                                          Counter())
    said = "".join(REMOVED.findall(report))
    rows = {p: table_rows(t, p.endswith(".py")) - table_rows(after.get(p, ""), p.endswith(".py"))
            for p, t in before.items()}
    fewer = sum(rows.values()) - sum(table_rows(t, p.endswith(".py")) for p, t in after.items() if p not in before)
    if fewer > 0:
        lost.update({f"{rows[p]} table case(s) of {p}": 1 for p in rows if rows[p] > 0 and not re.search(
            rf"(?<![\w.-]){re.escape(p.rsplit('/', 1)[-1])}(?![\w.-])", said)})  # the name, not `test_s.py.bak`
    if gone := sorted(n for n in lost if not re.search(rf"(?<!\w){re.escape(n)}(?!\w)", said)):
        return (f"TEST GONE: {', '.join(gone[:5])}{' ...' if len(gone) > 5 else ''} (on the merge base, not on the "
                'branch): a test the project had keeps its name and asserts; a real removal names it under '
                '"## Removed tests" in the report, with why')
    return ""


# Test-first had only words: two trial builders changed the code with no test and lost a hidden test-first check
# (split-1-c, split-2-c). A branch that changes code and no test never merges, unless its report says why.
CODE = re.compile(r"\.(py|[cm]?[jt]sx?|go|rs|java|kt|cs|rb|php|swift|c|cc|cpp|h|vue|svelte)$")
TESTISH = re.compile(r"(^|/)(tests?|__tests__|e2e|spec)/")  # a helper or fixture beside the tests is a test change
KIT = re.compile(r"^(tools|\.vibecode|\.opencode|\.githooks)/")  # the kit's own tooling, tested in the kit
NO_TEST = re.compile(r"^#{2,4}\s+No test\s*$\s*[^\s#]", re.M)  # a reason line, not the next heading


def untested(files: list[str], report: str) -> str:
    """integrate.py's NO TEST, or "": `files` are the paths a branch changes; a code file changed with no test file
    changed, and no `## No test` part with a line in `report`."""
    code = [f for f in files if CODE.search(f) and not (TEST_FILE.search(f) or TESTISH.search(f) or KIT.match(f))]
    if code and not any(TEST_FILE.search(f) or TESTISH.search(f) for f in files) and not NO_TEST.search(report):
        return (f"NO TEST: {', '.join(code[:3])}{' ...' if len(code) > 3 else ''} changed and no test did: logic gets a "
                "test seen red first; a change no test can see (a rename, a constant) says why under \"## No test\" "
                "in the report")
    return ""


# An added skip passed every check (a skip on a failing test read green): one added to a test file the merge base had
# never merges in silence; a new file's own skips are the review pack's sign (`weak_tests.py`).
SKIP = re.compile(r"@(?:unittest\.)?skip\w*|\bskipTest\(|\bSkipTest\(|\bpytest\.(?:mark\.)?(?:skip\w*|xfail|importorskip)\b|"
                  r"@(?:unittest\.)?expectedFailure\b|"
                  r"\b(?:it|test|describe)\.(?:skip|todo|only|fixme|fail)\b|\bx(?:it|test|describe)\(|"
                  r"@Disabled\b|@Ignore\b|\bt\.Skip\w*\(|#\[ignore\b|\bSkip\s*=|\[Ignore\b")
# The gate's lists judge a gate (`tools/ci/README.md`, "Known reds"): read at the base, edited on main only.
LISTS = ("tools/ci/known-reds.json", "tools/ci/blind-ok.json")
GATE_FILES = (*LISTS, "tools/ci/ci.json")  # shown to the reviewer whole when a branch edits one


def test_files(files: list[str], base_of) -> list[str]:
    """The test files among a branch's `files`: by name (`TEST_FILE`), or a Rust file whose merge-base text
    (`base_of(path)`) holds its own tests."""
    return [f for f in files if TEST_FILE.search(f) or f.endswith(".rs") and RUST_HOST.search(base_of(f))]


def texts(files: list[str], base_of, head_of) -> tuple[dict[str, str], dict[str, str]]:
    """({path: text} on the merge base, on the head) of the test files among `files` ("" where a side has none)."""
    tests = test_files(files, base_of)
    return {f: base_of(f) for f in tests}, {f: head_of(f) for f in tests}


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


JS_MARK = re.compile(r"(?:it|test|describe)\.\w+|x(?:it|test|describe)\(")  # a JS marker that names its test
JS_SKIPPED = re.compile(r"\s*\(?\s*([\"'`])(.+?)\1")  # the name after `test.skip(` or `xit(`
GAP = re.compile(r"[^\n{};]*?(?:\s|@\w+(?:\([^)]*\))?|#\[[^\]]*\]|\[[^\]]*\])*")  # attributes up to the next test


def skipped(path: str, text: str) -> Counter:
    """The tests a file skips or focuses (`SKIP`, outside strings and comments), by name: a decorator's or a body's
    test, a class's each test, `*` for the whole file (a module-level `pytest.importorskip`)."""
    py = path.endswith(".py")
    code, got = _blanked(text, py), Counter()
    scopes = _py_tests(text) if py else None
    tests = [] if py else _other_tests(text)
    for m in SKIP.finditer(code):
        if py and scopes is not None:
            line = code.count("\n", 0, m.start()) + 1
            inside = [s for s in scopes if s[0] <= line <= s[1] and s[2]]
            got.update(min(inside, key=lambda s: s[1] - s[0])[2] if inside else {"*"})
        elif not py and JS_MARK.fullmatch(m.group(0)) and (js := JS_SKIPPED.match(text, m.end())):
            got[js.group(2)] += 1  # `test.skip("a"`, `xit("a"`: the marker names its test
        elif not py:
            nxt = next((t for t in tests if t[0] >= m.end()), None)
            if any(a <= m.start() < b for a, b, _ in tests):
                got[next(n for a, b, n in tests if a <= m.start() < b)] += 1
            elif nxt and nxt[0] - m.end() < 400 and GAP.fullmatch(code, m.end(), nxt[0]):
                got[nxt[2]] += 1
            else:
                got[next((n for a, _, n in reversed(tests) if a <= m.start()), "*")] += 1
        else:
            got["*"] += 1
    return got


def skips_added(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """The test files the merge base had whose head skips or focuses a test the base did not (`skipped`, by name:
    a skip moved from one test to another nets to the same count, yet one test runs no more)."""
    return sorted(p for p, t in before.items() if t and after.get(p) and skipped(p, after[p]) - skipped(p, t))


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
    checks nothing (`pass`). A test gone is `tests_gone`'s."""
    out = []
    for p, t in before.items():
        if not (t and after.get(p)) or (old := _strength(p, t)) is None or (new := _strength(p, after[p])) is None:
            continue
        out += [f"{p}::{n}" for n in old if n in new and (new[n][0] < old[n][0] or new[n][1] and not old[n][1])]
    return sorted(out)


def lists_edited(files: list[str]) -> list[str]:
    return [f for f in LISTS if f in files]


def existing(before: dict[str, str], after: dict[str, str], files: list[str]) -> list[str]:
    """The test files the merge base had that the branch deletes or changes at all, then each gate file
    (`GATE_FILES`) among `files`. A line only added counts: a `return` or a decorator put above an assert, or a
    test of the same name appended, deletes no line of the base; a new test file is none."""
    lines = lambda t: [line.rstrip() for line in t.splitlines() if line.strip()]
    return sorted(p for p, t in before.items() if t and lines(t) != lines(after.get(p, ""))) + [
        f for f in GATE_FILES if f in files]


def edited(files: list[str], base_of, head_of) -> list[str]:
    """`existing` read from git: `base_of(path)`, `head_of(path)` give a file's text ("" where a commit has none)."""
    return existing(*texts(files, base_of, head_of), files)


EXPLAINED = re.compile(r"^#{2,4}\s+Existing test changes\s*$\s*[^\s#]", re.M)  # a line under it, not a heading


def unexplained(olds: list[str], report: str | None) -> str:
    """ready_check.py's `existing-tests` FAIL, or "": the existing tests and gate files a branch edits (`existing`)
    and no `## Existing test changes` part with a line in its report."""
    if olds and not EXPLAINED.search(report or ""):
        return (f"the branch edits {', '.join(olds[:5])}{' ...' if len(olds) > 5 else ''} and its report has no "
                "`## Existing test changes` part")
    return ""


def refusal(files: list[str], before: dict[str, str], after: dict[str, str], report: str, skip_why: str | None,
            lists_why: str | None) -> str:
    """integrate.py's refusal of a branch's diff, or "": `files` it changes, its test files' texts (`texts`), its
    reports; `skip_why`, `lists_why`: the coordinator's `--allow-test-skip`, `--allow-gate-lists`."""
    if (skips := skips_added(before, after)) and not skip_why:
        return (f"TEST SKIP ADDED: {', '.join(skips[:5])} (a skip or focus marker added to a test file the merge base "
                "had): fix the code or the test; a skip the coordinator accepts merges with "
                '`--allow-test-skip "<why>"`, the why in the merge commit')
    if (lists := lists_edited(files)) and not lists_why:
        return (f"GATE LISTS: the branch edits {', '.join(lists)}: a gate reads them at the base, a branch never lists "
                'its own reds or blind tests; an edit the coordinator accepts merges with `--allow-gate-lists "<why>"`, '
                "the why in the merge commit")
    if (weak := weakened(before, after)) and not EXPLAINED.search(report):
        return (f"EXISTING TESTS WEAKENED: {', '.join(weak[:5])}{' ...' if len(weak) > 5 else ''} (an existing test "
                "checks less: its body emptied, an assert dropped or made constant, a `return` above its asserts): "
                'restore it, or say why under "## Existing test changes" in the report; no flag lets it through')
    return tests_gone(before, after, report) or untested(files, report)

def rows(files: list[str], before: dict[str, str], after: dict[str, str], report: str | None) -> list[tuple[str, str, str]]:
    """ready_check.py's `KEPT` rows (name, PASS or FAIL why, the fix): what `refusal` stops at the merge."""
    skips, lists, gone = skips_added(before, after), lists_edited(files), tests_gone(before, after, report or "")
    weak = [] if EXPLAINED.search(report or "") else weakened(before, after)
    why = unexplained(existing(before, after, files), report)
    return [("test-skip", f"FAIL TEST SKIP ADDED: {', '.join(skips[:5])}" if skips else "PASS",
             'fix the code or the test; a skip the coordinator accepts merges with `--allow-test-skip "<why>"`'),
            ("gate-lists", f"FAIL GATE LISTS: the branch edits {', '.join(lists)}" if lists else "PASS",
             "drop the edit: a list is edited on main; the coordinator's `--allow-gate-lists \"<why>\"` merges one"),
            ("test-gone", f"FAIL {gone}" if gone else "PASS", "keep the test, or name it under `## Removed tests`"),
            ("test-weakened", f"FAIL EXISTING TESTS WEAKENED: {', '.join(weak[:5])}" if weak else "PASS",
             "restore its asserts, or say why under `## Existing test changes` in the report"),
            ("existing-tests", f"FAIL {why}" if why else "PASS", "a `## Existing test changes` part in the report: "
             "a line per file and test, why its old expectation was wrong or is superseded (the spec, an issue)")]