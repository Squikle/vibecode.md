"""`lk test [<paths and runner args>] [--in <folder>] [--python <exe>] [--pytest] [--why] [--all] [--repo <tree>]`: the
tests from `<tree>/<folder>` (the tree's top by default) with `<exe>` (this python by default), a `src` folder there
first on `PYTHONPATH`, each run in a new temp folder `<tree>/.bt/<pid>-<n>` (`TMPDIR`; pytest's `--basetemp`),
removed when it passes. unittest by default: a run per path (a folder: `discover -s` it; a file:
`discover -s` its folder `-p` it; `x.py::case`: `-k case`), its other args on each. `--pytest`: one pytest run with
every arg (a python without pytest exits 2 with the fix). A line per run, then each red with its reason (`--why`: the first red's `file:line` and error lines).
Paths are mapped by `lk_args.test_paths`; a path that is nowhere exits 2 with the nearest test files. A touched file
(a file given that is no test, `is_test`) runs the tracked tests whose text names it, a line each (`named`: its name,
or a longer path tail when more than `COMMON` files share it; a `.py`: also its module in an import line); none names
it: a line, nothing run.
In a worktree on a branch, each run's summary row is appended to `<main tree>/.work/<branch>/runs.log` (`logged`).
"""
import fnmatch
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import lk_args
import lk_why

COLUMNS = 400  # pytest's width: its summary keeps a red's reason only as far as the line fits
# a run's own temp folder: `TMPDIR` alone, which `tempfile` reads before `TEMP` and `TMP` on every OS; the user's
# `TEMP` stays, since a Git bash a test starts first pins every bash's `/tmp` to its `TEMP`, gone after a green run
TEMP_VARS = ("TMPDIR",)
TALLY = r"\d+ (?:subtests )?[a-z]+"  # `4 passed`; pytest 9's `3 subtests passed` (lk-subtests-summary)
SUMMARY = re.compile(rf"^=*\s*({TALLY}(?:, {TALLY})*|no tests ran) in \d")  # pytest's last line
RAN = re.compile(r"^Ran (\d+) tests? in ")  # unittest's
VERDICT = re.compile(r"^(OK|FAILED)\b.*$")
UNIT_RED = re.compile(r"^(FAIL|ERROR): (\S+) \(([^)]*)\)")
FRAME = re.compile(r'^\s+File ".*", line \d+')
RULE = re.compile(r"^[=-]{20,}$")
SUMMARY_ROW = re.compile(rf"^\S.* (?:\d+ tests?: (?:OK|FAILED)\b.*|{TALLY}(?:, {TALLY})*|no tests ran)$")  # a run's row
TEST_FILES = ("test_*.py", "*_test.py")  # a test file's name; any other file given is a touched file
COMMON = 3  # a name more tracked files share is too common to find a file's tests by: a longer path tail is the needle


def basetemp(root: Path, n: int = 1) -> Path:
    """A new `<root>/.bt/<pid>-<n>`, claimed by making it (its parent made first): no two runs share a temp root."""
    parent = Path(root) / ".bt"
    parent.mkdir(parents=True, exist_ok=True)
    while True:
        path = parent / f"{os.getpid()}-{n}"
        try:
            path.mkdir()
            return path
        except FileExistsError:
            n += 1


def removed(path: Path) -> str | None:
    """`path` gone, a read-only file (git's objects, on some systems) made writable first; else why it stayed."""
    def writable(func, name, _):
        os.chmod(name, stat.S_IWRITE)
        func(name)
    hook = {"onexc": writable} if sys.version_info >= (3, 12) else {"onerror": writable}
    try:
        shutil.rmtree(path, **hook)
    except OSError as error:
        return f"{type(error).__name__} {error.filename}"
    return None


def run_env(run: Path, temp: Path) -> dict:
    """A run's environment: `run`'s `src` folder first on `PYTHONPATH`, `temp` its temp folder, no bytecode written."""
    # a `src` folder here goes first: a shared venv's editable install would import another tree's
    paths = ([str(run / "src")] if (run / "src").is_dir() else []) + \
        [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    return dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=os.pathsep.join(paths), COLUMNS=str(COLUMNS),
                **dict.fromkeys(TEMP_VARS, str(temp)))


def logged(wt: Path, rows: list[str]) -> None:
    """Append `rows`' run summaries to `<main tree>/.work/<branch>/runs.log` as `<date> <time> <sha8> <row>`, which
    the exit checks' `results` reads (a lane's own runs were logged nowhere); the main tree and a detached head log
    nothing (no batch). A failed write says so on stderr and the run's result stands."""
    def out(*args):
        done = subprocess.run(["git", "-C", str(wt), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace")
        return done.stdout.strip() if done.returncode == 0 else ""
    batch, found = out("branch", "--show-current"), [row for row in rows if SUMMARY_ROW.match(row)]
    common = out("rev-parse", "--path-format=absolute", "--git-common-dir")
    if not batch or not found or not common or Path(common).parent.resolve() == Path(wt).resolve():
        return
    stamp = f"{time.strftime('%Y-%m-%d %H:%M')} {out('rev-parse', '--short=8', 'HEAD') or '-'}"
    try:
        log = Path(common).parent / ".work" / batch / "runs.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as f:
            f.write("".join(f"{stamp} {row}\n" for row in found))
    except OSError as error:
        print(f"lk: runs.log not written: {error}", file=sys.stderr)


def unit_reds(lines: list[str]) -> list[tuple[str, str, str, list[str]]]:
    """Each red of a unittest report: its kind, its id, its reason (the error line under its last frame) and its
    `File ... line` and error lines."""
    out, k = [], 0
    while k < len(lines):
        found = UNIT_RED.match(lines[k])
        k += 1
        if not found:
            continue
        name, where = found[2], found[3]
        block = []
        while k < len(lines) and not UNIT_RED.match(lines[k]) and not RAN.match(lines[k]):
            block.append(lines[k])
            k += 1
        last = max((n for n, line in enumerate(block) if FRAME.match(line)), default=-1)
        said = [line for line in block[last + 1:] if line.strip() and not line[0].isspace() and not RULE.match(line)
                and not line.startswith("Traceback")]
        shown = [line.strip() for line in block if FRAME.match(line)] + said[:1]
        out.append((found[1], where if where.endswith("." + name) else f"{where}.{name}", (said or [""])[0], shown))
    return out


def unit_rows(lines: list[str], every: bool, why: bool, kit) -> list[str]:
    """`lk_why.red_rows`'s rows for a unittest report."""
    found = unit_reds(lines)
    rows = [f"  {kind} {name}" + (f" - {kit.clip(reason, kit.ERROR_CHARS)}" if reason else "")
            for kind, name, reason, _ in found]
    if why and rows:
        more = rows[1:] if every or len(rows) < 2 else [f"  +{len(rows) - 1} more reds"]
        return rows[:1] + [f"    {kit.clip(line)}" for line in found[0][3][:lk_why.WHY_LINES]] + more
    if not every and len(rows) > lk_why.IDS_SHOWN:
        return rows[:lk_why.IDS_SHOWN] + [f"  +{len(rows) - lk_why.IDS_SHOWN} more (--all)"]
    return rows


def run_rows(label: str, done: subprocess.CompletedProcess, flags: set[str], kit) -> list[str]:
    text = kit.ANSI.sub("", (done.stdout or b"").decode("utf-8", errors="replace") + "\n" +
                        (done.stderr or b"").decode("utf-8", errors="replace"))
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    every, why = "--all" in flags, "--why" in flags
    if "--pytest" in flags:
        summary = next((found[1] for line in reversed(lines) if (found := SUMMARY.match(line))), None)
        reds = lk_why.red_rows(lines, every, why, kit.clip, kit.ERROR_CHARS)
    else:
        count = next((found[1] for line in lines if (found := RAN.match(line))), None)
        verdict = next((line for line in reversed(lines) if VERDICT.match(line)), None)
        summary = f"{count} tests: {verdict}" if count is not None and verdict else None
        reds = unit_rows(lines, every, why, kit)
    if summary is None or done.returncode not in (0, 1, 2):
        return [f"{label} ERROR (exit {done.returncode}): {kit.clip(lines[-1] if lines else 'no output')}"]
    return [f"{label} {summary}"] + reds


def unit_runs(args: list[str], run: Path) -> list[tuple[str, list[str]]]:
    """(label, unittest argv) a path, its other args on each; no path: one discovery of the folder."""
    at = lk_args.path_at(args)
    rest = [arg for k, arg in enumerate(args) if k not in at]
    runs = []
    for arg in (args[k] for k in at):
        file, _, case = arg.partition("::")
        found = ["discover", "-s", file] if (run / file).is_dir() else \
            ["discover", "-s", str(Path(file).parent), "-p", Path(file).name]
        runs.append((f"unittest {arg}", found + (["-k", case] if case else []) + rest))
    return runs or [("unittest discover", ["discover", *rest])]


def needle(rel: str, every: list[str]) -> str:
    """`rel`'s shortest path tail (its name first) held by at most `COMMON` of `every`, the tracked files: a test that
    names it names this file, not one of many alike (`AGENTS.md`, `README.md`)."""
    parts = rel.split("/")
    for n in range(1, len(parts) + 1):
        tail = "/".join(parts[-n:])
        if sum(f == tail or f.endswith("/" + tail) for f in every) <= COMMON:
            return tail
    return rel


def is_test(rel: str) -> bool:
    """A test file: `test_*.py`, or `*_test.py` in a `tests`/`test` folder (`tools/work/lk_test.py` is a tool)."""
    path = Path(rel)
    return fnmatch.fnmatch(path.name, TEST_FILES[0]) or \
        (fnmatch.fnmatch(path.name, TEST_FILES[1]) and bool({"tests", "test"} & set(path.parts[:-1])))


def named(args: list[str], run: Path, every: list[str], tests: list[str]) -> tuple[list[str], list[str]]:
    """`args` with each touched file (a file path that is no test file) replaced by the tracked `tests` whose text
    names it (`needle`; a `.py` also by its module in an import line), and a line per test added and per touched
    file no test names."""
    at, out, rows, added, texts = set(lk_args.path_at(args)), [], [], {}, {}
    tests = [t for t in tests if is_test(t)]
    for k, arg in enumerate(args):
        if k not in at or "::" in arg or not (run / arg).is_file() or is_test(arg):
            out.append(arg)
            continue
        rel = Path(arg).as_posix()
        tail, stem = needle(rel, every), Path(rel).stem
        said = re.compile(r"(?<![\w.-])" + re.escape(tail) + r"(?![\w-])")
        imported = re.compile(r"^[ \t]*(?:from|import)[ \t][^\n]*\b" + re.escape(stem) + r"\b", re.M)
        hit = False
        for t in tests:
            if t not in texts:  # each test read once; one deleted but still tracked reads as empty
                texts[t] = (run / t).read_text(encoding="utf-8", errors="replace") if (run / t).is_file() else ""
            why = f"it names {tail}" if said.search(texts[t]) else \
                f"it imports {stem}" if rel.endswith(".py") and imported.search(texts[t]) else ""
            if why:
                hit = added.setdefault(t, f"added {t}: {why} (touched {rel})") is not None
        rows += [] if hit else [f"touched {rel}: no test names {tail}"]
    out += [t for t in added if t not in out]
    return out, list(added.values()) + rows


def test(argv: list[str], kit) -> int:
    """`lk test`; `kit` is `lk` itself."""
    options, flags, rest = lk_args.test_split(argv)
    tree = kit.top_of(options["repo"])
    prefix = Path((options["inside"] or ".").replace("\\", "/")).as_posix().strip("/")
    prefix = "" if prefix == "." else prefix
    run = tree / prefix
    if not run.is_dir():
        raise kit.Bad(kit.no_path(run))
    python = Path(options["python"] or sys.executable)
    if not python.is_file():
        raise kit.Bad(f"no python: {python}")
    tracked = kit.git_paths(run, "ls-files", "--", "*test_*.py", "*_test.py")
    rest = lk_args.test_paths(rest, run, prefix, tracked)
    if lost := lk_args.lost(rest, run, kit.nearest, tracked):
        raise kit.Bad(lost)
    given = bool(lk_args.path_at(rest))
    rest, adds = named(rest, run, kit.git_paths(run, "ls-files"), tracked)
    if given and not lk_args.path_at(rest):  # never the whole discovery for a touched file no test names
        print("\n".join(["ran: (no test names a touched file)", *adds]))
        return 0
    pytest = "--pytest" in flags
    runs = [("pytest " + " ".join(rest), rest)] if pytest else unit_runs(rest, run)
    if pytest and subprocess.run([str(python), "-c", "import pytest"], cwd=run, capture_output=True,
                                 env=run_env(run, tree)).returncode:
        raise kit.Bad(f"no pytest in {python}: `{python} -m pip install pytest`, or name one that has it: --python "
                      "<exe>; or drop --pytest (unittest)")
    rows, code = [lk_args.ran(rest), *adds], 0
    for n, (label, args) in enumerate(runs, 1):
        temp = basetemp(tree, n)
        env = run_env(run, temp)
        argv = [str(python), "-m", "pytest", *args, "-q", "-p", "no:cacheprovider", "--basetemp", str(temp)] if pytest \
            else [str(python), "-m", "unittest", *args]
        done = subprocess.run(argv, cwd=run, env=env, capture_output=True)
        rows += run_rows(label, done, flags, kit)
        if done.returncode == 0 and (why := removed(temp)):
            rows.append(f"  kept {temp}: {kit.clip(why, kit.ERROR_CHARS)}")
        code = code or (1 if done.returncode else 0)
    print("\n".join(rows))
    logged(tree, rows)
    return code
