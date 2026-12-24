"""`kit selftest [<part>]`: the tests in `<part>/tests/test_*.py`, parts side by side, each file in a process of its
own, with a scratch home. `TESTS ok <n> <seconds>s`, or the output of each red file and `TESTS RED <red>/<n>`.
Skipped tests are in <n> and counted once more: `TESTS ok 9, 7 skipped 60s`."""
import concurrent.futures
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # the child runs with `-I` too
import common  # noqa: E402

STILL_S = 1800  # a file hangs when no test starts and no row of one ends for so long; the longest whole test took 860 s
MARK, RUNS = "KIT-RESULT ", "KIT-RUNS "
CALLS = "opencode-calls"  # in the scratch home: each call of the stand-in, one line


class Result(unittest.TextTestResult):
    def startTest(self, test):
        super().startTest(test)
        self.moved(test)

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        self.moved(test)  # Python 3.10 calls this for all rows at once, when the test ends

    def moved(self, test):
        """All that is known of a file that is stopped. Not `sys.stdout`: a row may end while a test has that one."""
        print(f"\n{RUNS}{self.testsRun} {test.id()}", file=sys.__stdout__, flush=True)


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


def stand_in(folder, name, code):
    """A folder for the path, with a program `name` that runs `code`; `args` holds the words it was called with. On Windows a `.cmd` would
    not do, for the kit calls no program through one: there it is made as pip makes its scripts, a launcher with the code behind it."""
    folder.mkdir()
    code = f"import os, sys\nargs = sys.argv[1:]\n{code}\n"
    if common.WIN:
        import ensurepip  # Debian's Python has none
        with zipfile.ZipFile(next(Path(ensurepip.__file__).parent.glob("_bundled/pip-*.whl"))) as pip:
            launcher = pip.read("pip/_vendor/distlib/t64.exe")
        with zipfile.ZipFile(box := io.BytesIO(), "w") as file:
            file.writestr("__main__.py", code)
        (folder / f"{name}.exe").write_bytes(launcher + f'#!"{sys._base_executable}" -I\n'.encode() + box.getvalue())
    else:
        common.write(folder / name, f"#!{sys.executable} -I\n{code}")
        (folder / name).chmod(0o755)
    return str(folder)


# In place of the real one, which would start a service that outlives the tests: on 2026-12-23 one ran for six hours.
OPENCODE = """with open(%r, "a", encoding="utf-8") as file:
    file.write(" ".join([os.environ.get("KIT_TEST", "?") + ": opencode", *args])[:300].replace("\\n", " ") + "\\n")
sys.exit(1)"""


def scratch_env(home):
    """No test sees the real home, a caller's git variables or a tick's mark. `python` is the one that runs the tests: on Windows the
    Store's may stand first, and with a made-up home it changes what the user's registry says of it."""
    (home / ".gitconfig").write_text("[user]\n\tname = Test\n\temail = test@example.com\n[init]\n"
                                     "\tdefaultBranch = main\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GIT_", "XDG_", "KIT_", "VIBECODE_", "OPENCODE_SESSION"))}
    path = os.pathsep.join([str(Path(sys.executable).parent), stand_in(home / "stand-in", "opencode", OPENCODE % str(home / CALLS)), *filter(None, [env.get("PATH")])])
    return {**env, "HOME": str(home), "USERPROFILE": str(home), "PATH": path, "KIT_REAL_OPENCODE": shutil.which("opencode") or ""}


def watched(file, env):
    """`common.run` for a test file, but it may take as long as it moves: code 124 when it stood still for STILL_S."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as box:
        out, err = Path(box, "out"), Path(box, "err")
        with open(out, "wb") as o, open(err, "wb") as e:
            args = [sys.executable, "-I", "-X", "utf8", __file__, str(file)]
            proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=o, stderr=e, cwd=HERE, env=env,
                                    **({"creationflags": common.FLAGS} if common.WIN else {"start_new_session": True}))
        marks = still = 0
        try:
            while proc.poll() is None and still < STILL_S:
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(1)
                now = out.read_bytes().count(RUNS.encode())
                marks, still = now, still + 1 if now == marks else 0  # not by the clock: the machine may have slept
            code = 124 if proc.poll() is None else proc.returncode
        finally:
            if proc.poll() is None:
                common._kill_tree(proc)
        texts = [f.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n") for f in (out, err)]
    return subprocess.CompletedProcess(args, code, *texts)


def part(files, env):
    """[(tests, red, skipped, output)] of one part's files, one after the other."""
    out = []
    for file in files:
        done = watched(file, {**env, "KIT_TEST": file.name})
        last = [x for x in done.stdout.splitlines() if x.startswith(MARK)]
        n, red, skipped = json.loads(last[-1][len(MARK):]) if last else (0, 1, 0)
        where = f": stopped, it stood still for {STILL_S} s" if done.returncode == 124 else ""
        if not last and (runs := re.findall(rf"(?m)^{RUNS}(\d+) (.+)$", done.stdout)):
            n = int(runs[-1][0])
            where = f"{where or ': ended early'}, {n - 1} tests had finished, {runs[-1][1]} was running"
        said = re.sub(rf"\n(?:{RUNS}|{MARK}).*\n", "", done.stdout)
        out.append((n, red or int(done.returncode != 0), skipped, f"== {file}{where}\n{said}{done.stderr}"))
    return out


def copied(argv):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as box:
        at = Path(box).resolve() / "kit" / "core"
        shutil.copytree(HERE, at, ignore=shutil.ignore_patterns("__pycache__"))
        for words in ("init", "-q", "-b", "main"), ("add", "-A"), ("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-q", "-m", "The kit"):
            common.git(*words, cwd=at.parent)
        return subprocess.call([sys.executable, "-I", "-X", "utf8", str(at / "kit.py"), *argv], cwd=at)


def main(argv):
    if common._hidden():  # beside real records: the tests run in a copy that finds none
        return copied(argv)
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
        if calls := common.read(Path(home) / CALLS):
            done.append((1, 1, 0, f"== a test called the real `opencode`; give its project the engine `fake`, or a stand-in of its own\n{calls}"))
    n, red, skipped = (sum(x[i] for x in done) for i in range(3))
    for x in done:
        if x[1]:
            print(x[3], file=sys.stderr)
    line = (f"RED {red}/{n}" if red else f"ok {n}") + (f", {skipped} skipped" if skipped else "")
    print(f"TESTS {line} {time.monotonic() - start:.0f}s")
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(one(sys.argv[1]))
