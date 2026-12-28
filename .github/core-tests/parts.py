"""The tests of `core/` in parts of like length, for GitHub's machines (`../workflows/core-tests.yml`). Python alone, no test is changed.

    parts.py plan [macos]              the jobs, as a matrix for the workflow
    parts.py run <system> <n> <into>   runs part n; <into>/<system>-<n>.json tells what ran; ends 1 when a test is red
    parts.py end <folder> [macos]      the one result: red when a part is red, is missing, or ran no test

A file longer than a part's share is cut by its tests into pieces. `send.py` hands a commit over and judges once more."""
import inspect
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SYSTEMS = {"windows": ("windows-2025", 14), "macos": ("macos-15", 5)}  # {system: (GitHub's machine, parts)}; 20 jobs at a time are free, 5 of them macOS
TEST = re.compile(r"core/(?:[^/]+/)?tests/test_[^/]*\.py")  # what `core/selftest.py` takes
PIECE = "CORE_TESTS_PIECE"
NEW = 60  # seconds, for a file that `seconds.json` does not know yet


def git(*words, cwd=ROOT, env=None):
    return subprocess.run(["git", *words], cwd=cwd, env=env, check=True, capture_output=True).stdout.decode("utf-8").strip()


def files(tree="HEAD", cwd=ROOT):
    return [x for x in git("ls-tree", "-r", "--name-only", tree, "core/", cwd=cwd).splitlines() if TEST.fullmatch(x)]


def split(files, system):
    """[[(file, piece, pieces)]], one list per part: the longest first, each to the part that has least."""
    known, n = json.loads((HERE / "seconds.json").read_text("utf-8"))[system], SYSTEMS[system][1]
    took = {f: known.get(f, NEW) for f in files}
    share = sum(took.values()) / n
    units = []
    for file, seconds in took.items():
        pieces = max(1, math.ceil(seconds / share))
        units += [(seconds / pieces, file, i + 1, pieces) for i in range(pieces)]
    parts = [[0, []] for _ in range(n)]
    for seconds, *unit in sorted(units, key=lambda u: (-u[0], u[1:])):
        least = min(parts, key=lambda p: p[0])
        least[0] += seconds
        least[1].append(tuple(unit))
    return [units for _, units in parts]


def core():
    sys.path.insert(0, str(ROOT / "core"))
    import selftest
    return selftest


def fitting(function, *args):
    """Calls it with as many of these as it takes: a newer `selftest` also takes the names of single tests, last. We ask for none."""
    return function(*args[:len(inspect.signature(function).parameters)])


def one(path):
    """In the child: the tests of one file as `selftest` runs them, or every k-th of them. Says which it skips, and why."""
    selftest, (piece, pieces) = core(), map(int, os.environ[PIECE].split("/"))
    load = unittest.TestLoader.loadTestsFromModule  # of the class: `selftest` may make a loader of its own

    def flat(suite):
        return [t for x in suite for t in flat(x)] if isinstance(suite, unittest.TestSuite) else [suite]

    class Result(selftest.Result):
        def addSkip(self, test, reason):
            super().addSkip(test, reason)
            print(f"\nSKIPPED {test.id()}: {reason}", file=sys.__stdout__, flush=True)  # a row may end while a test has `sys.stdout`

    def some(loader, module, **more):
        suite = load(loader, module, **more)
        return unittest.TestSuite(flat(suite)[piece - 1::pieces]) if module.__name__ == Path(path).stem else suite

    selftest.Result, unittest.TestLoader.loadTestsFromModule = Result, some
    return fitting(selftest.one, path, [])


def run(system, n, into):
    selftest, rows = core(), []
    selftest.__file__ = __file__  # the child it starts is `one` above
    for file, piece, pieces in split(files(), system)[n - 1]:
        start = time.monotonic()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as box, mock.patch.dict(os.environ, {PIECE: f"{piece}/{pieces}"}):
            home = Path(box, "home")
            if hasattr(selftest, "ran"):  # whole, for `one` above cuts it
                tests, red, skipped, said, *_ = selftest.ran(ROOT / file, 1, 1, home, ())
            else:  # an older commit is sent with this runner too
                home.mkdir()
                [(tests, red, skipped, said)] = fitting(selftest.part, [ROOT / file], selftest.scratch_env(home), {})
            if calls := selftest.common.read(home / selftest.CALLS):
                red, said = red + 1, f"{said}\na test called the real `opencode`:\n{calls}"
        rows.append({"file": file, "piece": piece, "pieces": pieces, "tests": tests, "red": red, "skipped": skipped, "seconds": round(time.monotonic() - start),
                     "skips": re.findall(r"(?m)^SKIPPED (.+)$", said), "said": said if red else ""})
        print(line(rows[-1]), rows[-1]["said"], sep="\n", flush=True)
    Path(into).mkdir(parents=True, exist_ok=True)
    (Path(into) / f"{system}-{n}.json").write_text(json.dumps({"tree": git("rev-parse", "HEAD^{tree}"), "rows": rows}), encoding="utf-8")
    return 1 if not rows or any(r["red"] for r in rows) else 0


def line(row):
    """As our own runs say it: `ok  deploy/tests/test_deploy.py 49 OK 2402s`."""
    piece = [f"{row['piece']}/{row['pieces']}"] if row["pieces"] > 1 else []
    said = ["RED", f"FAILED (red={row['red']})"] if row["red"] else ["ok ", "OK"]
    skipped = [f"(skipped={row['skipped']})"] if row["skipped"] else []
    return " ".join([said[0], row["file"].removeprefix("core/"), *piece, str(row["tests"]), said[1], *skipped, f"{row['seconds']}s"])


def judge(folder, tree, names, system):
    """(what is wrong, lines to print) of one system: `names` are the test files of `tree`, `folder` holds what the parts wrote."""
    wrong, rows = [], []
    for n, units in enumerate(split(names, system), 1):
        at = Path(folder) / f"{system}-{n}.json"
        if not at.is_file():
            wrong.append(f"part {system}-{n} is missing, with {', '.join(f for f, *_ in units)}")
            continue
        part = json.loads(at.read_text("utf-8"))
        if part["tree"] != tree:
            wrong.append(f"part {system}-{n} ran another tree, {part['tree']}")
        if sum(r["tests"] - r["skipped"] for r in part["rows"]) <= 0:
            wrong.append(f"part {system}-{n} ran no test")
        rows += part["rows"]
    asked = sorted(u for units in split(names, system) for u in units)
    ran = sorted((r["file"], r["piece"], r["pieces"]) for r in rows)
    wrong += [f"{f} {i}/{k} ran {ran.count((f, i, k))} times, not once" for f, i, k in sorted({*asked, *ran}) if ran.count((f, i, k)) != asked.count((f, i, k))]
    wrong += [f"{r['file']} is red" for r in rows if r["red"]]
    lines = [line(r) + (f"\n{r['said']}" if r["red"] else "") for r in sorted(rows, key=lambda r: (not r["red"], r["file"], r["piece"]))]
    return wrong, lines + [f"not run: {s}" for r in rows for s in r["skips"]]


def end(folder, tree, names, systems):
    """Prints the one result, and returns 0 only when all of it is green."""
    bad = []
    for system in systems:
        wrong, lines = judge(folder, tree, names, system)
        skipped = sum(x.startswith("not run: ") for x in lines)
        print(f"== {system}, tree {tree}", *lines, *(f"WRONG {w}" for w in wrong),
              f"{system}: {'RED' if wrong else 'green'}, {len(names)} files" + (f", {skipped} skipped" if skipped else ""), sep="\n")
        bad += wrong
    return 1 if bad or not systems or not names else 0


def main(argv):
    if os.environ.get(PIECE):
        return one(argv[0])
    systems = ["windows", *(["macos"] if "macos" in argv else [])]
    if argv[0] == "plan":
        jobs = [{"system": s, "machine": SYSTEMS[s][0], "part": n + 1} for s in systems for n in range(SYSTEMS[s][1])]
        print("parts=" + json.dumps({"include": jobs}))
        return 0
    if argv[0] == "run":
        return run(argv[1], int(argv[2]), argv[3])
    return end(argv[1], git("rev-parse", "HEAD^{tree}"), files(), systems)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
