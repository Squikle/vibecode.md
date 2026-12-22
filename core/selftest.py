"""`kit selftest [<part>]`: the tests in `<part>/tests/test_*.py`, parts side by side, each file in a process of its
own, with a scratch home. `TESTS ok <n> <seconds>s`, or the output of each red file and `TESTS RED <red>/<n>`.
Skipped tests are in <n> and counted once more: `TESTS ok 9, 7 skipped 60s`."""
import concurrent.futures
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # the child runs with `-I` too
import common  # noqa: E402

FILE_S = 3000  # one test file: it ends one that hangs; on a full machine a good one took over 900 s
MARK, RUNS = "KIT-RESULT ", "KIT-RUNS "


class Result(unittest.TextTestResult):
    def startTest(self, test):
        super().startTest(test)
        print(f"\n{RUNS}{self.testsRun} {test.id()}", flush=True)  # all that is known of a file that is stopped


def one(path):
    """In the child: runs one test file; its last line is the count."""
    path = Path(path)
    sys.path.insert(1, str(path.parent))
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = sys.modules[path.stem] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    done = unittest.TextTestRunner(stream=sys.stderr, resultclass=Result).run(unittest.defaultTestLoader.loadTestsFromModule(module))
    red = len(done.failures) + len(done.errors) + len(done.unexpectedSuccesses)
    if not done.testsRun and not done.skipped:
        print("no test in this file", file=sys.stderr)
        red = 1
    print("\n" + MARK + json.dumps([done.testsRun, red, len(done.skipped)]), flush=True)
    return 1 if red else 0


def scratch_env(home):
    """No test sees the real home, a caller's git variables or a tick's mark."""
    (home / ".gitconfig").write_text("[user]\n\tname = Test\n\temail = test@example.com\n[init]\n"
                                     "\tdefaultBranch = main\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GIT_", "XDG_", "KIT_", "VIBECODE_"))}
    return {**env, "HOME": str(home), "USERPROFILE": str(home)}


def part(files, env):
    """[(tests, red, skipped, output)] of one part's files, one after the other."""
    out = []
    for file in files:
        done = common.run([sys.executable, "-I", "-X", "utf8", __file__, file], FILE_S, cwd=HERE, env=env)
        last = [x for x in done.stdout.splitlines() if x.startswith(MARK)]
        n, red, skipped = json.loads(last[-1][len(MARK):]) if last else (0, 1, 0)
        where = f": stopped after {FILE_S} s" if done.returncode == 124 else ""
        if not last and (runs := re.findall(rf"(?m)^{RUNS}(\d+) (.+)$", done.stdout)):
            n = int(runs[-1][0])
            where = f"{where or ': ended early'}, {n - 1} tests had finished, {runs[-1][1]} was running"
        said = re.sub(rf"\n(?:{RUNS}|{MARK}).*\n", "", done.stdout)
        out.append((n, red or int(done.returncode != 0), skipped, f"== {file}{where}\n{said}{done.stderr}"))
    return out


def main(argv):
    if len(argv) > 2:
        common.refuse(f"kit selftest takes one part, not {argv[1:]}", "kit selftest [<part>]", 2)
    tests = {}
    for file in sorted([*HERE.glob("tests/test_*.py"), *HERE.glob("*/tests/test_*.py")]):
        tests.setdefault("core" if file.parents[1] == HERE else file.parents[1].name, []).append(file)
    if argv[1:]:
        tests = {k: v for k, v in tests.items() if k == argv[1]}
    if not tests:
        common.refuse(f"no tests for {' '.join(argv[1:]) or 'any part'}", "add <part>/tests/test_<name>.py", 2)
    start = time.monotonic()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        env = scratch_env(Path(home))
        with concurrent.futures.ThreadPoolExecutor(len(tests)) as pool:
            done = [x for some in pool.map(lambda files: part(files, env), tests.values()) for x in some]
    n, red, skipped = (sum(x[i] for x in done) for i in range(3))
    for x in done:
        if x[1]:
            print(x[3], file=sys.stderr)
    line = (f"RED {red}/{n}" if red else f"ok {n}") + (f", {skipped} skipped" if skipped else "")
    print(f"TESTS {line} {time.monotonic() - start:.0f}s")
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(one(sys.argv[1]))
