"""`kit test [<paths and runner args>]`: the project's Python tests from this checkout, a line per run, then each red with
its reason. Green only when every run came to its end, its summary holds nothing but passed and skipped, each path given has
a test, and one test at least ran. All else is exit 1.

Each run gets a temp folder of its own, `<tree>/.bt/<pid>-<n>` (`TMPDIR`; pytest's `--basetemp`), removed when it passes."""
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import common
from lookup import picks, texts, why
from lookup.texts import ERROR_CHARS, clip

COLUMNS = 400  # pytest's width: its summary keeps a red's reason only as far as the line fits
DAY = 86400  # a test run has no limit of its own; the person or the agent stops it
# `TMPDIR` alone, which `tempfile` reads before `TEMP` and `TMP` on every system; the user's `TEMP` stays, since a Git bash
# a test starts first pins every bash's `/tmp` to its `TEMP`, gone after a green run
TEMP_VARS = ("TMPDIR",)
ENDS = (0, 1, 2, 5)  # what both runners end with; 5: no test ran
START = Path(__file__).resolve().with_name("start.py")
RED, EMPTY = "red", "empty"


def basetemp(root, n=1):
    """A new `<root>/.bt/<pid>-<n>`, claimed by making it: no two runs share one. The folder hides itself from git."""
    parent = Path(root) / ".bt"
    parent.mkdir(parents=True, exist_ok=True)
    if not (parent / ".gitignore").exists():
        (parent / ".gitignore").write_text("*\n", encoding="utf-8", newline="\n")
    while True:
        path = parent / f"{os.getpid()}-{n}"
        try:
            path.mkdir()
            return path
        except FileExistsError:
            n += 1


def removed(path):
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


def run_env(run, temp):
    """A run's environment: `run`'s `src` folder first on `PYTHONPATH` (a shared venv's editable install would import
    another tree's), `temp` its temp folder, no bytecode written."""
    paths = [str(run / "src")] * (run / "src").is_dir() + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    return dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=os.pathsep.join(paths), COLUMNS=str(COLUMNS),
                **dict.fromkeys(TEMP_VARS, str(temp)))


def run_rows(label, done, flags, whole):
    """(the rows of one run, how many tests ran in it, RED, EMPTY or None). `whole`: what `start.py` counted, None when the
    run did not come to its end."""
    pytest = "--pytest" in flags
    said = (done.stderr, done.stdout) if pytest else (done.stdout, done.stderr)  # the runner's own words last: a test may
    text = texts.ANSI.sub("", "\n".join(part or "" for part in said))  # print the output of a run it started itself
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    last, code = clip(lines[-1] if lines else "no output"), done.returncode
    found = why.pytest_runs(lines) if pytest else why.unit_runs(lines, whole)
    if whole is None or not found or code not in ENDS:
        how = "it broke off" if whole is None else f"after `{found[-1].said}`" if found else "it gave no summary"
        return [f"{label} ERROR (exit {code}, {how}): {last}"], 0, RED
    one = found[-1]
    rows = [f"{label} {one.said}"]
    if code in (1, 2) or one.red:
        reds = (why.pytest_rows if pytest else why.unit_rows)(lines, "--all" in flags, "--why" in flags)
        if one.odd:
            reds.append(f"  not known as a pass: {', '.join(one.odd)}")
        elif not reds and not one.red:
            stop = next((m[1] for line in lines if (m := why.BANG.match(line))), last)
            reds.append(f"  exit {code}, though its summary names no red: {stop}")
        return rows + reds, one.ran, RED
    return rows, one.ran, EMPTY if code == 5 or not one.ran and not one.skipped else None


def unit_calls(args, run, tests):
    """(label, unittest argv, a row on what it leaves out) a path, its other args on each; no path: the whole folder."""
    at = picks.path_at(args)
    rest = [arg for k, arg in enumerate(args) if k not in at]
    runs = []
    for arg in (args[k] for k in at):
        file, _, case = arg.partition("::")
        folder = (run / file).is_dir()
        found = ["discover", "-s", file] if folder else ["discover", "-s", str(Path(file).parent), "-p", Path(file).name]
        runs.append((f"unittest {arg}", found + ["-k", case.replace("::", ".")] * bool(case) + rest,
                     picks.unreached(file, run, tests) if folder and "-p" not in rest else []))
    return runs or [("unittest discover", ["discover", *rest], [] if rest else picks.unreached(".", run, tests))]


def started(python, end, module, args, run, temp):
    """(what came out, what `start.py` wrote at its end)."""
    done = common.run([python, START, end, module, *args], DAY, cwd=run, env=run_env(run, temp))
    whole = int(end.read_text(encoding="utf-8")) if end.is_file() else None
    end.unlink(missing_ok=True)
    return done, whole


def without_tests(python, args, run, temp):
    """The paths of one pytest run that brought no test to it, not even one that a file skips as a whole: pytest itself says
    that only of a run as a whole."""
    at = picks.path_at(args)
    asked = [args[k] for k in at] if len(at) > 1 else []
    ask = [python, "-m", "pytest", "--collect-only", "-q", "-rs", "-p", "no:cacheprovider", *picks.choosing(args)]
    said = {path: common.run([*ask, path], DAY, cwd=run, env=run_env(run, temp)) for path in asked}
    return [path for path, done in said.items() if done.returncode == 5 and "\nSKIPPED [" not in f"\n{done.stdout}"]


def main(argv):
    options, flags, rest = picks.split(argv)
    tree = common.root(options["repo"])
    prefix = Path((options["inside"] or ".").replace("\\", "/")).as_posix().strip("/")
    prefix = "" if prefix == "." else prefix
    run = tree / prefix
    if not run.is_dir():
        texts.no_path(run)
    python = Path(options["python"] or sys.executable).absolute()  # it starts in another folder; `resolve` leaves a venv
    if not python.is_file():
        texts.bad(f"no python: {options['python']}", "--python <the path of one>")
    every = texts.known_files(run)
    tests = [f for f in every if Path(f).match("*test_*.py") or Path(f).match("*_test.py")]
    if "--pytest" in flags:  # there `-s` has no value, for unittest it has: the path behind it would not count as one
        rest = ["--capture=no" if x == "-s" else x for x in rest]
    rest = picks.test_paths(rest, run, prefix, tests)
    picks.must_be_there(rest, run, tests)
    given = bool(picks.path_at(rest))
    rest, adds, lost = picks.named(rest, run, every, tests)
    if given and not picks.path_at(rest):  # never the whole discovery for a changed file no test names
        print("\n".join(["ran: (no test names a touched file)", *adds, "RED: no test ran. Name a test file; tests that are "
                         "no Python: their own runner, then kit test --log <its report>"]))
        return 1
    pytest = "--pytest" in flags
    if pytest and subprocess.run([str(python), "-c", "import pytest"], cwd=run, capture_output=True, stdin=subprocess.DEVNULL,
                                 env=run_env(run, tree)).returncode:
        texts.bad(f"no pytest in {python}", f"`{python} -m pip install pytest`, or name one that has it: --python <exe>; "
                                            "or drop --pytest (unittest)")
    rows, red, total, empty = [picks.ran(rest), *adds], bool(lost), 0, []
    planned = [("pytest " + " ".join(rest), rest, [])] if pytest else unit_calls(rest, run, tests)
    for n, (label, args, more) in enumerate(planned, 1):
        temp = basetemp(tree, n)
        head = [*args, "-q", "-p", "no:cacheprovider", "--basetemp", temp] if pytest else args
        done, whole = started(python, temp.with_name(temp.name + ".end"), "pytest" if pytest else "unittest", head, run, temp)
        found, ran, state = run_rows(label, done, flags, whole)
        rows, red, total = rows + found + more, red or state == RED, total + ran
        if state != RED and (stayed := removed(temp)):
            rows.append(f"  kept {temp}: {clip(stayed, ERROR_CHARS)}")
        if state == EMPTY:
            empty.append(label)
        elif pytest and whole is not None:
            empty += without_tests(python, args, run, tree)
    if lost:
        rows.append(f"RED: no test names {', '.join(lost)}, so nothing was run for it")
    if empty or not red and not total:
        rows.append(f"RED: no test ran in {', '.join(empty)}" if empty else "RED: no test ran, each one was skipped")
    print("\n".join(rows))
    return int(red or bool(empty) or not total)
