"""What keeps a project's tests through a merge. `refusal` is integrate.py's check of a branch's diff before it
merges: TEST GONE (`tests_gone`), TEST SKIP ADDED (`skips_added`), GATE LISTS (`lists_edited`) and NO TEST
(`untested`). `existing` names the tests and gate files the merge base had that the branch edits: the review pack
shows them whole (`review-pack.py`), the report says why (`ready_check.py`, `unexplained`), the review signs them
(`merge_gate.py`). Pure: paths and texts in, a refusal or a list out; a file's reading: test_parse.py."""
from __future__ import annotations

import ast
import re
from collections import Counter

from test_parse import (CLOSE, OPEN, OTHER_NAME, TEST_NAME, _blanked, _group, _other_tests, _py_tests,  # noqa: F401
                        _skip, only_added, test_names)  # the file readers: test_parse.py

# A builder told to "extend a table" folded a project's own tests into one renamed table test (trial runs, 2 of 2):
# each test name a branch's test files lose is named in its report's `## Removed tests`, with why, or never merges.
# A case dropped from a table counts too (kit trial 2026-12-17: a dropped `subTest` row passed): the rows of each
# `parametrize` list, list a `subTest` loop walks (inline or a NAME the file assigns) and `it.each` list or template,
# summed over the changed test files, so a row moved to another file is no loss and an edited row stays one row.
# Not read: a table built by code: its removals are the report's to name. A code file with a `test`/`spec` word in
# its name or under a tests folder is a test file too (`is_test`; audit 2026-12-21 F13: no name list per language);
# one whose tests `test_names` cannot read is shown whole and named in the report (`existing`).
# Go, Rust, C#, Java and Kotlin by their own conventions; a Rust source file holding `#[test]`s on the merge base too.
TEST_FILE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$|\.(test|spec)\.[cm]?[jt]sx?$"
                       r"|(^|/)__tests__/[^/]+\.[cm]?[jt]sx?$|_test\.go$|(^|/)tests/[^/]+\.rs$"
                       r"|Tests?\.(cs|java|kt)$|(^|/)src/test/.+\.(java|kt)$")
TEST_WORD = re.compile(r"(^|/)([^/]*[_.-])?(tests?|specs?)([_.-][^/]*)?\.\w+$|[a-z0-9](Tests?|Spec)\.\w+$")
# what switches tests off from outside a test file (m3 review MF4: `collect_ignore` in conftest.py merged unseen);
# a new one too (m3 review 2 MF-C). Known limits, not read: `pyproject.toml` and `setup.cfg` (a dependency bump
# would need a report line, audit answer 2026-12-21), `package.json`'s test script, `vite.config.*` (it holds
# vitest's settings beside the build's), `jest.config.json`, `pytest.toml`, other runners' configs
RUNNER = re.compile(r"(^|/)(conftest\.py|pytest\.ini|tox\.ini|(vitest|jest|playwright)\.config\.[cm]?[jt]s)$")
RUST_HOST = re.compile(r"#\[(?:cfg\(test\)|(?:tokio::)?test)\]")
REMOVED = re.compile(r"^#{2,4}\s+Removed tests\s*$(.*?)(?=^#{1,4}\s|\Z)", re.M | re.S)


TABLE = re.compile(r"\bparametrize\s*\(|^[ \t]*(?:async\s+)?for\b[^\n]*?\bin\s+"
                   r"(?=[\[(]|(?:self\.|cls\.)?[A-Za-z_]\w*\s*:)"
                   r"|(?<![.\w])(?:test|it|describe)\.each\s*(?=[\[(`])", re.M)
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
                '"## Removed tests" in the report, with why (a rename also under "## Existing test changes")')
    return ""


# Test-first had only words: two trial builders changed the code with no test and lost a hidden test-first check
# (split-1-c, split-2-c). A branch that changes code and no test never merges, unless its report says why.
CODE = re.compile(r"\.(py|[cm]?[jt]sx?|go|rs|java|kt|cs|rb|php|swift|c|cc|cpp|h|vue|svelte)$")
TESTISH = re.compile(r"(^|/)(tests?|__tests__|e2e|spec)/")  # a helper or fixture beside the tests is a test change
KIT = re.compile(r"^(tools|\.vibecode|\.opencode|\.githooks)/")  # the kit's own tooling, tested in the kit
NO_TEST = re.compile(r"^#{2,4}\s+No test\s*$\s*[^\s#]", re.M)  # a reason line, not the next heading


def is_test(path: str) -> bool:
    return bool(TEST_FILE.search(path) or CODE.search(path) and (TEST_WORD.search(path) or TESTISH.search(path)))


def untested(files: list[str], report: str) -> str:
    """integrate.py's NO TEST, or "": `files` are the paths a branch changes; a code file changed with no test file
    changed, and no `## No test` part with a line in `report`."""
    code = [f for f in files if CODE.search(f) and not (is_test(f) or KIT.match(f))]
    if code and not any(is_test(f) for f in files) and not NO_TEST.search(report):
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
    """The test files among a branch's `files`: by name or folder (`is_test`), a runner's setup (`RUNNER`), or a
    Rust file whose merge-base text (`base_of(path)`) holds its own tests."""
    return [f for f in files if is_test(f) or RUNNER.search(f) or f.endswith(".rs") and RUST_HOST.search(base_of(f))]


def texts(files: list[str], base_of, head_of) -> tuple[dict[str, str], dict[str, str]]:
    """({path: text} on the merge base, on the head) of the test files among `files` ("" where a side has none)."""
    tests, bom = test_files(files, base_of), lambda t: t.removeprefix("\ufeff")  # ast refuses one (m3 review MF3)
    return {f: bom(base_of(f)) for f in tests}, {f: bom(head_of(f)) for f in tests}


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
    checks nothing (`pass`). A test no longer in its file is compared where the head holds its name once (m3 review
    MF2: a file renamed and emptied). A file a side cannot parse is `path::* (not readable)` (MF3: one skipped
    passed). A test gone is `tests_gone`'s."""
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


def lists_edited(files: list[str]) -> list[str]:
    return [f for f in LISTS if f in files]


def existing(before: dict[str, str], after: dict[str, str], files: list[str]) -> list[str]:
    """The test files the merge base had that the branch deletes or changes, each runner file it adds (`RUNNER`,
    m3 review 2 MF-C), then each gate file (`GATE_FILES`) among `files`. A line added counts (a `return` or a
    decorator put above an assert deletes no line), unless it only adds new tests (`only_added`); a new test file
    is none, nor one moved or renamed byte-equal to a name the runner collects (`TEST_FILE`; review 2 m7). Known
    limit: only the name is read, so a move to a folder the runner does not walk (`attic/test_a.py`) passes."""
    lines = lambda t: [line.rstrip() for line in t.splitlines() if line.strip()]
    moved = {t for q, t in after.items() if t and not before.get(q) and TEST_FILE.search(q)}
    return sorted(p for p, t in before.items() if (t or RUNNER.search(p) and after.get(p))
                  and lines(t) != lines(after.get(p, "")) and not only_added(p, t, after.get(p, ""))
                  and not (t and not after.get(p) and t in moved)) + [
        f for f in GATE_FILES if f in files]


def edited(files: list[str], base_of, head_of) -> list[str]:
    """`existing` read from git: `base_of(path)`, `head_of(path)` give a file's text ("" where a commit has none)."""
    return existing(*texts(files, base_of, head_of), files)


CHANGES = re.compile(r"^#{2,4}\s+(?:Existing test changes|Removed tests)\s*$(.*?)(?=^#{1,4}\s|\Z)",
                     re.M | re.S)  # a removal said is an edit said


def not_named(items: list[str], report: str | None, before: dict[str, str] | None = None) -> list[str]:
    """The `items` (`path::test` of `weakened`, paths of `existing`) the report's `## Existing test changes` part
    does not name (m3 review MF5: `None.` or a line on another test let an emptied test through): a test by its
    name; a file by its path, its name, or a test it holds on the base (`before`)."""
    said = "".join(CHANGES.findall(report or ""))
    def names(item):
        path, _, test = item.partition("::")
        if test and test != "* (not readable)":
            return [test, test.rsplit(".", 1)[-1]]
        return [path, path.rsplit("/", 1)[-1], *(() if test else test_names((before or {}).get(path, "")))]
    return [i for i in items if not any(re.search(rf"(?<![\w.-]){re.escape(n)}(?![\w-]|\.\w)", said)
                                        for n in names(i))]


def unexplained(olds: list[str], report: str | None, before: dict[str, str] | None = None) -> str:
    """ready_check.py's `existing-tests` FAIL and integrate.py's EXISTING TESTS EDITED, or "": the existing tests and
    gate files a branch edits (`existing`) that its report's `## Existing test changes` part does not name."""
    if olds := not_named(olds, report, before):
        return (f"the branch edits {', '.join(olds[:5])}{' ...' if len(olds) > 5 else ''} and its report's "
                "`## Existing test changes` part does not name it (the file or a test of it, with why)")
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
    if weak := not_named(weakened(before, after), report):
        return (f"EXISTING TESTS WEAKENED: {', '.join(weak[:5])}{' ...' if len(weak) > 5 else ''} (an existing test "
                "checks less: its body emptied, an assert dropped or made constant, a `return` above its asserts): "
                'restore it, or say why under "## Existing test changes" in the report; no flag lets it through')
    if why := tests_gone(before, after, report) or untested(files, report):
        return why
    return f"EXISTING TESTS EDITED: {why}" if (why := unexplained(existing(before, after, []), report, before)) else ""  # gate files: GATE LISTS, the review


def rows(files: list[str], before: dict[str, str], after: dict[str, str], report: str | None) -> list[tuple[str, str, str]]:
    """ready_check.py's `KEPT` rows (name, PASS or FAIL why, the fix): what `refusal` stops at the merge."""
    skips, lists, gone = skips_added(before, after), lists_edited(files), tests_gone(before, after, report or "")
    weak = not_named(weakened(before, after), report)
    why = unexplained(existing(before, after, files), report, before)
    return [("test-skip", f"FAIL TEST SKIP ADDED: {', '.join(skips[:5])}" if skips else "PASS",
             'fix the code or the test; a skip the coordinator accepts merges with `--allow-test-skip "<why>"`'),
            ("gate-lists", f"FAIL GATE LISTS: the branch edits {', '.join(lists)}" if lists else "PASS",
             "drop the edit: a list is edited on main; the coordinator's `--allow-gate-lists \"<why>\"` merges one"),
            ("test-gone", f"FAIL {gone}" if gone else "PASS", "keep the test, or name it under `## Removed tests`"),
            ("test-weakened", f"FAIL EXISTING TESTS WEAKENED: {', '.join(weak[:5])}" if weak else "PASS",
             "restore its asserts, or say why under `## Existing test changes` in the report"),
            ("existing-tests", f"FAIL {why}" if why else "PASS", "a `## Existing test changes` part in the report: "
             "a line per file and test, why its old expectation was wrong or is superseded (the spec, an issue)")]