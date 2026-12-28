"""`kit selftest [<part> [<test> ...]]`: the tests in `<part>/tests/test_*.py`, or those of these names. `TESTS ok <n> <seconds>s`, or the output of what was red and `TESTS RED <red>/<n>`.
A file is cut into slices of about SLICE tests, also when one part is asked for. Each slice is a process of its own with a scratch home of its own, and as many run
side by side as `room` gives. A test that wants something the whole computer has only once is marked `@selftest.by_itself` and runs after all others, alone.
A file is red too when its slices did not run each of its tests once (`missed`).
Of all parts, which may take an hour, each slice's result is said as it ends too.
What a test starts ends with the run, also when that is cut off (`guarded`).
Skipped tests are in <n> and counted once more: `TESTS ok 9, 7 skipped 60s`."""
import atexit
import collections
import concurrent.futures
import contextlib
import importlib.util
import io
import json
import os
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # the child runs with `-I` too
import common  # noqa: E402

STILL_S = 1800  # a file hangs when no test starts and no row of one ends for so long; the longest whole test took 860 s
SLICE = 3  # tests in one process: fewer start Python too often, with more the longest slice holds up the end
MARK, RUNS = "KIT-RESULT ", "KIT-RUNS "
# The temp folders get names of these letters alone: the kit's mask takes some of Python's own for a key (`tmpwdhua5ra` holds `pwd`; on Windows it hid one path in ten), and a test
# that compares its own folder was red by chance.
tempfile._RandomNameSequence.characters = "bcdfghjlmnqrvxz"
CUT = "--slice="
CALLS = "opencode-calls"  # in the scratch home: each call of the stand-in, one line
# The first line of a made-up server, whose first word is a folder of its test: it ends with that folder, or after 15 minutes. For the tests
# that somebody starts without `kit selftest`: of twelve servers left on 2026-12-24 five were theirs.
ENDS = """import os, sys, threading, time
threading.Thread(target=lambda: ([time.sleep(1) for _ in range(900) if os.path.isdir(sys.argv[1])], os._exit(0)), daemon=True).start()
"""
# For a made-up `down`: ends the server that wrote its number into that file, and never a program that has the number since.
END = f"""def end(note):
    sys.path.insert(0, {str(HERE)!r})
    from gate import lock
    if not lock.gone(f"pid {{note.read_text()}}", note.stat().st_mtime): os.kill(int(note.read_text()), signal.SIGTERM)
"""


def waits(path):
    """For a made-up hook: it stands still as long as that file is there, but no longer than 15 minutes or so."""
    return f"n=0; while [ -f '{path}' ] && [ $n -lt 9000 ]; do n=$((n+1)); sleep 0.1; done"


def by_itself(test):
    """For a test, or a class of them, whose answer another one at the same time could change: it asks which processes this computer runs, or takes one fixed port."""
    test.by_itself = True
    return test


PORTS, TRIES, HELD = 50, 2000, collections.deque(maxlen=8)  # no test holds more at once


def free_port(taken=lambda port: False):
    """A port that no other test on this computer gets, nor one of the 48 after it, where a copy looks when the first is taken: the last of the fifty stays bound
    meanwhile. Below the ports that a system hands out by itself: one of those can go to any program between two looks. `taken`: what else says that somebody has it."""
    for _ in range(TRIES):
        port, mark = random.randrange(20000, 30000, PORTS), socket.socket()
        with contextlib.suppress(OSError):
            mark.bind(("127.0.0.1", port + PORTS - 1))
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", port))
            if not taken(port):
                HELD.append(mark)
                return port
        mark.close()
    raise OSError(f"no free port for a test after {TRIES} tries from 20000 to 29999: other test runs on this computer hold them; run this again when one has ended")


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


def each(suite):
    for x in suite:
        yield from each(x) if isinstance(x, unittest.BaseTestSuite) else (x,)


def one(path, names):
    """In the child: runs one test file, or the slice of it that `--slice=<n>/<of>` in front of the names says; 0 is those that run by themselves. Its last line is the count."""
    cut = [int(x) for x in names.pop(0)[len(CUT):].split("/")] if names and names[0].startswith(CUT) else None
    signal.signal(signal.SIGINT, signal.default_int_handler)  # below a `... &` it is ignored, and so by all that a test starts
    path = Path(path)
    sys.path.insert(1, str(path.parent))
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = sys.modules[path.stem] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    loader = unittest.TestLoader()
    def load(some):
        loader.testNamePatterns = [f"*.{x}" for x in some] or None
        return loader.loadTestsFromModule(module)
    gone = [x for x in names if not load([x]).countTestCases()]
    picked = every = [*each(load(names))]
    if cut:
        single = [x for x in every if getattr(x, "by_itself", False) or getattr(getattr(x, x._testMethodName, None), "by_itself", False)]
        picked = single if not cut[0] else [x for x in every if x not in single][cut[0] - 1::cut[1]]
    done = unittest.TextTestRunner(stream=sys.stderr, resultclass=Result).run(unittest.TestSuite(picked))
    red = len(done.failures) + len(done.errors) + len(done.unexpectedSuccesses) + len(gone)
    if gone:  # the name only stands in a remark, a text or a class that is no test
        print(f"no test {', '.join(gone)} in this file", file=sys.stderr)
    if not every:
        print("no test in this file", file=sys.stderr)
        red = 1
    whole = [len(every), zlib.crc32("\n".join(x.id() for x in every).encode())]
    print("\n" + MARK + json.dumps([done.testsRun, red, len(done.skipped), len(picked), whole]), flush=True)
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


@contextlib.contextmanager
def guarded(folder):
    """What runs in here ends with it, however this process ends. Windows ends a job's processes with its last handle. Elsewhere a process beside
    this one waits until its input closes, which `kill -9` does too, and then ends all that has the name of `folder` on it."""
    if common.WIN:
        if not common.one_job():
            print("tests: Windows gives no job object: what a test leaves running stays", file=sys.stderr)
        yield
        return
    one = subprocess.Popen([sys.executable, "-I", __file__, "--after", str(folder)], stdin=subprocess.PIPE, start_new_session=True)
    try:
        yield
    finally:
        one.stdin.close(), one.wait()


def after(folder):
    """The process beside it. The name stands in the environment (HOME) or in the command line (a temp folder); a system's own `sh` on macOS shows no
    environment, so the children go too. It looks until nothing is left, for one may just have started another."""
    sys.stdin.buffer.read()
    env = ["ps", "-axEww"] if sys.platform == "darwin" else ["ps", "axeww"]
    for _ in range(50):
        rows = [x.split(None, 2) for x in subprocess.run([*env, "-o", "pid=,ppid=,args="], capture_output=True, text=True, errors="replace").stdout.split("\n") if x]  # `splitlines` cuts at U+2028 too, which a program may carry
        ends = {int(x[0]) for x in rows if folder in x[-1]} - {os.getpid()}
        while more := {int(x[0]) for x in rows if int(x[1]) in ends} - ends:
            ends |= more
        for pid in ends:
            with contextlib.suppress(OSError):
                os.kill(pid, 9)
        if not ends:
            break
        time.sleep(0.1)
    shutil.rmtree(folder, ignore_errors=True)


def loose(folder):
    """Does it lie in no repository? The temp folder may lie in the user's home, and some keep that in git: a test that needs a folder outside leaves that case out there."""
    return not any((x / ".git").exists() for x in (Path(folder), *Path(folder).parents))


def alone(folder):
    """Is it for its owner alone, as `tempfile` asks? On Windows an older Python drops that: the folder then takes over ("(I)") what the one above it allows, to all."""
    if not common.WIN:
        return True
    said = common.run(["icacls", folder], 20)
    return said.returncode == 0 and "(I)" not in said.stdout


def ground():
    """The folder for all of it: the temp folder, but where that has a space or a letter outside ASCII, as a home folder with the user's name on Windows, or
    lies in a repository, one that all users have. A test is no judge of such a name by chance; those that are one make it themselves."""
    usual = Path(tempfile.gettempdir()).resolve()
    for at in usual, *(Path(x).resolve() for x in ([os.environ.get("PUBLIC")] if common.WIN else ["/tmp", "/var/tmp"]) if x):
        with contextlib.suppress(OSError):
            if re.fullmatch(r"[\w.:/\\~+-]+", str(at), re.ASCII) and loose(at):
                with tempfile.TemporaryDirectory(dir=at) as probe:
                    if at == usual or alone(probe):
                        return str(at)
    return str(usual)


def settle():
    """One folder there takes all that the tests write, and goes with this process."""
    if Path(at := ground()) != Path(tempfile.gettempdir()).resolve():
        box = tempfile.TemporaryDirectory(prefix="kit-tests-", dir=at, ignore_cleanup_errors=True)
        atexit.register(box.cleanup)  # read-only files too, unlike `rmtree`
        at = tempfile.tempdir = box.name
        os.environ.update(TEMP=at, TMP=at, TMPDIR=at)


def scratch_env(home):
    """No test sees the real home, where another tool keeps its own, a caller's git variables or a tick's mark. `python` is the one that runs the tests: on Windows the
    Store's may stand first, and with a made-up home it changes what the user's registry says of it."""
    (home / ".gitconfig").write_text("[user]\n\tname = Test\n\temail = test@example.com\n[init]\n"
                                     "\tdefaultBranch = main\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GIT_", "XDG_", "KIT_", "VIBECODE_", "OPENCODE_SESSION", "CLAUDE_", "PI_", "NEWS_DATA", "NODE_OPTIONS", "PYTHONPATH",
                                                                      "PYTHONWARNINGS", "FORCE_COLOR", "NO_PROXY"))}
    env |= {"LANGUAGE": "en", "no_proxy": "localhost,127.0.0.1,::1"}  # the tests read what git says, and ask servers of their own
    path = os.pathsep.join([str(Path(sys.executable).parent), stand_in(home / "stand-in", "opencode", OPENCODE % str(home / CALLS)), *filter(None, [env.get("PATH")])])
    if not common.WIN:  # so that all they start and leave can be found, and goes with the home; Windows has its job
        (home / "tmp").mkdir()
        env["TMPDIR"] = str(home / "tmp")
    return {**env, "HOME": str(home), "USERPROFILE": str(home), "PATH": path, "KIT_REAL_OPENCODE": shutil.which("opencode") or ""}


def watched(file, env, names):
    """`common.run` for a test file, but it may take as long as it moves: code 124 when it stood still for STILL_S."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as box:
        out, err = Path(box, "out"), Path(box, "err")
        with open(out, "wb") as o, open(err, "wb") as e:
            args = [*([] if common.WIN else ["nice", "-n", "10"]), sys.executable, "-I", "-X", "utf8", __file__, str(file), *names]
            proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=o, stderr=e, cwd=HERE, env=env,
                                    **({"creationflags": common.FLAGS | 0x4000} if common.WIN else {"start_new_session": True}))  # below normal: the user goes first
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


def slices(file, names):
    """[(file, which, of)]: `which` counts from 1; 0 is the one of the tests that run by themselves."""
    text = file.read_text(encoding="utf-8")
    of = -(-(len(names) or len(re.findall(r"(?m)^\s+def test_", text))) // SLICE) or 1
    return [(file, n, of) for n in range(0 if re.search(r"(?m)^\s*@selftest\.by_itself\b", text) else 1, of + 1)]


def ran(file, which, of, home, names, tell=False):
    """(tests, red, skipped, output, how many it was to run, what it found in the file) of one slice, in a home of its own: no two write into one.
    `names`: the tests asked for by name. `tell`: a line as it ends."""
    home.mkdir()
    start, at = time.monotonic(), "" if of == 1 and which else f" {which}/{of}" if which else " alone"
    done = watched(file, {**scratch_env(home), "KIT_TEST": file.name}, [f"{CUT}{which}/{of}", *sorted(names)])
    last = [x for x in done.stdout.splitlines() if x.startswith(MARK)]
    n, red, skipped, picked, whole = json.loads(last[-1][len(MARK):]) if last else (0, 1, 0, 0, None)
    where = f": stopped, it stood still for {STILL_S} s" if done.returncode == 124 else ""
    if not last and (runs := re.findall(rf"(?m)^{RUNS}(\d+) (.+)$", done.stdout)):
        n = int(runs[-1][0])
        where = f"{where or ': ended early'}, {n - 1} tests had finished, {runs[-1][1]} was running"
    said = re.sub(rf"\n(?:{RUNS}|{MARK}).*\n", "", done.stdout)
    red = red or int(done.returncode != 0)
    if tell:
        print(f"{'RED' if red else 'ok'} {n} {time.monotonic() - start:.0f}s {file.relative_to(HERE).as_posix()}{at}", file=sys.stderr, flush=True)
    return n, red, skipped, f"== {file}{at}{where}\n{said}{done.stderr}", picked, whole


def missed(file, done):
    """A red one if its slices, none of them red, were not each of the file's tests once: one is marked in a way that `slices` does not see, or the file has other tests at each start."""
    found = [x[5] for x in done]
    if any(x[1] for x in done) or all(x == found[0] for x in found) and sum(x[4] for x in done) == found[0][0]:
        return []
    return [(0, 1, 0, f"== {file}: {sum(x[4] for x in done)} tests were to run in {len(done)} slices, which found {sorted({x[0] for x in found})} in it, not the same ones each time")]


def room():
    """How many processors the tests take, and so how many slices run at once: one of every 20 begun stays the user's, but four at least
    are taken, or a small machine comes to no end in time. What is started from here on keeps to them; macOS knows no such limit, there it only goes last (`nice`)."""
    cores = os.cpu_count() or 4
    take = max(4, cores + -cores // 20)
    if common.WIN:
        import ctypes
        k32, mask, all_ = ctypes.WinDLL("kernel32"), ctypes.c_size_t(), ctypes.c_size_t()
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        me = ctypes.c_void_p(k32.GetCurrentProcess())
        if k32.GetProcessAffinityMask(me, ctypes.byref(mask), ctypes.byref(all_)) and (fewer := mask.value & (1 << take) - 1):
            k32.SetProcessAffinityMask(me, ctypes.c_size_t(fewer))
    elif hasattr(os, "sched_setaffinity"):
        os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:take])
    return take


def no_caller():
    """A hook of git names its repository to all it starts: the copy's commit and each test's would go into that one."""
    for name in [x for x in os.environ if x.upper().startswith("GIT_")]:
        del os.environ[name]


def by_hand(path, names):
    """One file of the tests that somebody starts. In a project it would take that for its own and write its made-up settings there: it runs in a copy, as all do."""
    no_caller(), settle()
    path = Path(path).resolve()
    test = path.name.startswith("test_")  # else a check with a real program: it has a home of its own, and says itself how it ended
    if not (common._hidden() or common._hidden(HERE)):
        return one(path, names) if test else subprocess.call([sys.executable, "-I", "-X", "utf8", str(path), *names])
    if not path.is_relative_to(HERE):
        sys.exit(f"gate: {path} is no test of the kit in {HERE}; fix: start it by the `selftest.py` that lies above it")
    file = path.relative_to(HERE).as_posix()
    return copied([file, *names], "selftest.py", scratch_env) if test else copied(names, file)


def copied(argv, program="kit.py", env=lambda home: os.environ):
    no_caller()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as box:
        at = Path(box).resolve() / "kit" / "core"
        shutil.copytree(HERE, at, ignore=shutil.ignore_patterns("__pycache__", "manifest.json"))  # with its manifest it would be a deployed copy, not the kit
        common.write(at.parent / ".gitignore", "__pycache__/\n")
        for words in ("init", "-q", "-b", "main"), ("add", "-A"), ("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-q", "-m", "The kit"):
            common.git(*words, cwd=at.parent)
        (at.parent.parent / "home").mkdir()
        with guarded(box):
            return subprocess.call([sys.executable, "-I", "-X", "utf8", str(at / program), *argv], cwd=at, env={**env(at.parent.parent / "home"), "TMPDIR": box})  # its home lies in here too


def main(argv):
    settle()
    if common._hidden() or common._hidden(HERE):  # beside real records: the tests run in a copy that finds none
        return copied(argv)
    tests, names, has = {}, argv[2:], {}
    for file in sorted([*HERE.glob("tests/test_*.py"), *HERE.glob("*/tests/test_*.py")]):
        tests.setdefault("core" if file.parents[1] == HERE else file.parents[1].name, []).append(file)
    if argv[1:]:
        tests = {k: v for k, v in tests.items() if k == argv[1]}
    if not tests:
        common.refuse(f"no tests for {' '.join(argv[1:2]) or 'any part'}", "add <part>/tests/test_<name>.py", 2)
    if names:
        has = {file: {x for x in names if f"def {x}(" in file.read_text(encoding="utf-8")} for file in tests[argv[1]]}
        if gone := sorted(set(names) - set().union(*has.values())):
            common.refuse(f"{argv[1]} has no test {', '.join(gone)}", "correct the name, or take it out of the list", 2)
        tests[argv[1]] = [file for file in has if has[file]]
    start = time.monotonic()
    todo = {file: slices(file, has.get(file, ())) for some in tests.values() for file in some}
    todo = sorted((x for some in todo.values() for x in some), key=lambda x: (not x[1], -x[0].stat().st_size / x[2]))  # a long one that begins last holds up the end
    side = sum(1 for x in todo if x[1])
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home, guarded(home):
        with concurrent.futures.ThreadPoolExecutor(room()) as pool:
            go = lambda n: ran(*todo[n], Path(home, str(n)), has.get(todo[n][0], ()), not argv[1:])
            done = [*pool.map(go, range(side))]
        done += [go(n) for n in range(side, len(todo))]
        for file in dict.fromkeys(x[0] for x in todo):
            done += missed(file, [y for x, y in zip(todo, done) if x[0] == file])
        if calls := "".join(common.read(x) for x in sorted(Path(home).glob(f"*/{CALLS}"))):
            done.append((1, 1, 0, f"== a test called the real `opencode`; give its project the engine `fake`, or a stand-in of its own\n{calls}"))
    n, red, skipped = (sum(x[i] for x in done) for i in range(3))
    for x in done:
        if x[1]:
            print(x[3], file=sys.stderr)
    line = (f"RED {red}/{n}" if red else f"ok {n}") + (f", {skipped} skipped" if skipped else "")
    print(f"TESTS {line} {time.monotonic() - start:.0f}s")
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(after(sys.argv[2]) if sys.argv[1] == "--after" else by_hand(sys.argv[1], sys.argv[2:]))
