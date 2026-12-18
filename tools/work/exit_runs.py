"""The `red-green` exit check's runs (`exit_checks.red_green`): the Python tests a diff adds to or changes in a scope of
the head's `ready_tests` (`tools/ci/ci.json`), each found by its `ast` span holding an added line; each run alone as
`lk test` runs it (`lk_test.unit_runs`: unittest `discover -s -p -k`; an entry with `--pytest`: pytest on its id), in a
base copy (a `git archive` of the base, the head's changed test files on top) and in the head's worktree; and each one
not red then green."""
from __future__ import annotations

import ast
import io
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

import lk_args
import lk_test

RUN_S = 300  # one test run's timeout
GIT_S = 120  # one `git archive` or `git show`'s timeout: `reply.py` brings this module into the watchdog
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
TEST_FILE = re.compile(r"(?:^|/)(?:test_[^/]*|[^/]*_test)\.py$")
TEST_PART = re.compile(r"(?:^|/)tests?/|(?:^|/)conftest\.py$")  # a test's helper: copied to the base with the tests


def zsplit(out: str) -> list[str]:
    return [p for p in out.split("\0") if p]


def added_lines(diff: str) -> dict[str, set[int]]:
    """{file: the head's line numbers the `-U0` diff adds}."""
    out, file = {}, ""
    for line in diff.splitlines():
        if line.startswith("+++ "):
            file = line[6:] if line.startswith("+++ b/") else ""
        elif (m := HUNK.match(line)) and file:
            start, count = int(m.group(1)), int(m.group(2) or 1)
            out.setdefault(file, set()).update(range(start, start + count))
    return out


def touched(source: str, added: set[int], pytest: bool) -> list[str]:
    """The cases (`Class.test_x`; pytest: `Class::test_x`, a module's `test_x` too) of the test functions in `source`
    whose span, decorators in, holds an added line; unittest runs only a class's."""
    out = []

    def visit(body, prefix):
        for node in body:
            if isinstance(node, ast.ClassDef):
                visit(node.body, node.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test") \
                    and (prefix or pytest):
                first = min([d.lineno for d in node.decorator_list] + [node.lineno])
                if added & set(range(first, node.end_lineno + 1)):
                    out.append(f"{prefix}{'::' if pytest else '.'}{node.name}" if prefix else node.name)
    visit(ast.parse(source).body, "")
    return out


def scope(entry: list[str]) -> tuple[str, list[str], dict, set[str]]:
    """A `ready_tests` entry as `lk test` reads it: (its `--in` folder, its paths from the tree, its options, its
    flags); no path: the whole folder."""
    options, flags, rest = lk_args.test_split([str(a) for a in entry])
    prefix = Path((options["inside"] or ".").replace("\\", "/")).as_posix().strip("/")
    prefix = "" if prefix == "." else prefix
    roots = [rest[k].replace("\\", "/").removeprefix("./").rstrip("/") for k in lk_args.path_at(rest)]
    return prefix, [f"{prefix}/{r}" if prefix else r for r in roots] or [prefix], options, flags


def within(file: str, root: str) -> bool:
    return not root or file == root or file.startswith(root + "/")


def new_tests(git, base: str, head: str, entries: list[list[str]]) -> list[tuple[str, list[str]]]:
    """(id from the tree, its entry) of each test the diff adds to or changes in a test file under an entry's paths;
    an id is `<file>::<case>`."""
    diff = git("-c", "core.quotepath=off", "diff", "--no-renames", "--no-color", "-U0", base, head, "--", "*.py").stdout
    out = []
    for file, added in added_lines(diff).items():
        entry = next((e for e in entries if TEST_FILE.search(file) and any(within(file, r) for r in scope(e)[1])), None)
        if entry is not None:
            pytest = "--pytest" in scope(entry)[3]
            out += [(f"{file}::{case}", entry) for case in touched(git("show", f"{head}:{file}").stdout, added, pytest)]
    return out


def outcome(done: subprocess.CompletedProcess | None, text: str, pytest: bool) -> str:
    """`green`, `not run` (no test of that name ran) or `red: <the runner's verdict>`."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if done is None:
        return "red: timed out"
    if pytest:
        said = next((m[1] for line in reversed(lines) if (m := lk_test.SUMMARY.match(line))), "")
        if done.returncode in (4, 5) or said == "no tests ran":
            return "not run"
        green = done.returncode == 0 and "passed" in said and not re.search(r"failed|error", said)
        return "green" if green else f"red: {said or f'exit {done.returncode}'}"
    count = next((m[1] for line in lines if (m := lk_test.RAN.match(line))), None)
    verdict = next((line for line in reversed(lines) if lk_test.VERDICT.match(line)), "")
    if count == "0":
        return "not run"
    return "green" if count and done.returncode == 0 and verdict.startswith("OK") else \
        f"red: {verdict or f'exit {done.returncode}'}"


def run_one(tree: Path, tid: str, entry: list[str]) -> tuple[str, str]:
    """(outcome, output) of the test `tid` alone in `tree`, as `lk test` runs its entry there."""
    prefix, _, options, flags = scope(entry)
    run, pytest = tree / prefix, "--pytest" in flags
    rel = tid[len(prefix) + 1:] if prefix else tid
    python = options["python"] or sys.executable
    temp = lk_test.basetemp(tree)
    if pytest:
        argv = [python, "-m", "pytest", rel, "-q", "-p", "no:cacheprovider", "--basetemp", str(temp)]
    else:
        argv = [python, "-m", "unittest", *lk_test.unit_runs([rel], run)[0][1]]
    try:
        done = subprocess.run(argv, cwd=run, env=lk_test.run_env(run, temp), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=RUN_S)
        text = done.stdout + "\n" + done.stderr
    except (subprocess.TimeoutExpired, OSError) as error:
        done, text = None, f"{tid}: {type(error).__name__}"
    finally:
        lk_test.removed(temp)
    return outcome(done, text, pytest), text


def base_copy(git, base: str, head: str, dest: Path) -> Path:
    """`base`'s tracked files in `dest` (`git archive`, no `.git`), the head's changed test files on top."""
    lk_test.removed(dest)
    top = git("rev-parse", "--show-toplevel").stdout.strip()
    data = subprocess.run(["git", "-C", top, "archive", "--format=tar", base], capture_output=True, check=True,
                          timeout=GIT_S).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    for f in zsplit(git("diff", "--name-only", "-z", "--no-renames", base, head).stdout):
        if not (TEST_FILE.search(f) or TEST_PART.search(f)):
            continue
        done = subprocess.run(["git", "-C", top, "show", f"{head}:{f}"], capture_output=True, timeout=GIT_S)
        target = dest / f
        if done.returncode:
            target.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(done.stdout)
    return dest


def judge(found: list[tuple[str, str, str]]) -> list[str]:
    """Each (id, base outcome, head outcome) not green on the head, or not red on the base."""
    out = []
    for tid, before, after in found:
        if after != "green":
            out.append(f"{tid} not green on the head ({after})")
        elif not before.startswith("red"):
            out.append(f"{tid} {before} on the base")
    return out


def red_green(git, base: str, head: str, tree: Path, entries: list[list[str]]) -> tuple[list[str], int, str]:
    """(the misses, the tests run, the runs' output) of the new tests, on a base copy under `<tree>/.bt` (removed
    after), then on `tree`."""
    ids = new_tests(git, base, head, entries)
    if not ids:
        return [], 0, ""
    copy = base_copy(git, base, head, tree / ".bt" / f"exit-base-{os.getpid()}")
    try:
        before = [run_one(copy, tid, entry) for tid, entry in ids]
    finally:
        lk_test.removed(copy)
    after = [run_one(tree, tid, entry) for tid, entry in ids]
    texts = [t for _, t in before + after]
    return judge([(tid, b[0], a[0]) for (tid, _), b, a in zip(ids, before, after)]), len(ids), "\n".join(texts)
