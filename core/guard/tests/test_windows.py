"""No program of the kit opens a window on the owner's screen, however OpenCode was started."""
import base64
import ctypes
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

import common
import guard_run
import selftest
from engine import opencode

CORE = Path(__file__).resolve().parents[2]
DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: so OpenCode starts its own service, with no console
CONSOLES = "ConsoleWindowClass", "PseudoConsoleWindow"  # the second: a console that Windows Terminal shows
# The real git behind it ends within 30 ms, often before its window can be seen.
GIT = """import subprocess, time
with open(%r, "a", encoding="utf-8") as file:
    file.write(f"{os.getppid()} {' '.join(args)}\\n")
time.sleep(0.5)
sys.exit(subprocess.call([%r, *args]))"""
# Each way that program.mjs has is called once, with nothing behind it that starts: was the window hidden?
WAYS = """import cp from "node:child_process"
import { syncBuiltinESMExports } from "node:module"
let hidden
for (const x of Object.keys(cp)) if (typeof cp[x] === "function") cp[x] = (...a) => { hidden.push(a.some((how) => how?.windowsHide === true)) }
syncBuiltinESMExports()
const said = {}
for (const [name, start] of Object.entries(await import(process.argv[1]))) hidden = said[name] = [], start("git", [], { timeout: 1 }, () => {})
console.log(JSON.stringify(said))"""


class Watch(threading.Thread):
    """The process of each console window that shows while it runs, whoever opened it."""

    def __init__(self):
        super().__init__()
        self.pids, self.saw, self.end = set(), False, threading.Event()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_):
        self.end.set(), self.join()

    def run(self):
        from ctypes import wintypes as w
        user = ctypes.WinDLL("user32")

        @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def one(window, _):
            name, pid = ctypes.create_unicode_buffer(80), w.DWORD()
            user.GetClassNameW(w.HWND(window), name, 80)
            if name.value in CONSOLES and user.IsWindowVisible(w.HWND(window)):
                user.GetWindowThreadProcessId(w.HWND(window), ctypes.byref(pid))
                self.pids.add(pid.value)
            self.saw = True
            return True
        while not self.end.wait(0.02):
            user.EnumWindows(one, 0)


class Windows(unittest.TestCase):
    def test_a_guard_starts_a_program_in_one_place(self):
        """There it is hidden. 2026-12-24: three guards started git by themselves, and each git opened a terminal."""
        own = [x.relative_to(CORE).as_posix() for x in CORE.rglob("*") if x.suffix in (".js", ".mjs", ".cjs", ".ts", ".tsx") and "tests" not in x.parts
               and re.search(r"child_process|\bBun\.(spawn|\$)|[\"']bun[\"']", x.read_text(encoding="utf-8"))]
        # after-cut stands by itself in a project without the kit too, so it has no file beside it: its one start says the word itself.
        # walk_door starts none: it changes a word of Playwright's own starts.
        self.assertEqual(sorted(own), ["guard/after-cut.js", "guard/program.mjs", "walk/walk_door.cjs"])
        said = (CORE / "guard/after-cut.js").read_text(encoding="utf-8")
        self.assertRegex(said, r'(?m)^import \{ execFile \} from "node:child_process"$')
        self.assertEqual((len(re.findall(r"child_process|\bBun\b", said)), said.count("execFile("), len(re.findall(r"execFile\([^\n]*windowsHide: true", said))), (1, 1, 1))

    @unittest.skipIf(guard_run.NODE is None, "no node")
    def test_each_way_to_start_a_program_hides_its_window(self):
        """The service of the next test starts its programs in one of these ways only."""
        done = subprocess.run([guard_run.NODE, "--input-type=module", "-e", WAYS, (CORE / "guard/program.mjs").as_uri()], capture_output=True, encoding="utf-8", timeout=60)
        said = json.loads(done.stdout or "{}")
        self.assertEqual((sorted(said), [x for x in said if said[x] != [True]]), (["launch", "run", "runSync"], []), done.stderr)

    @unittest.skipUnless(common.WIN, "not looked at: Windows' own")
    def test_an_opencode_with_no_console_shows_no_window(self):
        real = os.environ.get("KIT_REAL_OPENCODE", shutil.which("opencode"))  # the selftest has a stand-in first on the path, and hands on "" where there is none
        if not real:
            self.skipTest("not looked at: no OpenCode here")
        with mock.patch.dict(os.environ, PATH=str(Path(real).parent)):
            exe = opencode._exe()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            home = Path(temp).resolve()
            project, trace = home / "project", home / "gits"
            common.write(home / "config/opencode/opencode.json", {"enabled_providers": ["claude-agent"]})
            shutil.copytree(CORE / "guard", project / "tools/kit/guard", ignore=shutil.ignore_patterns("tests", "__pycache__"))
            shutil.copytree(CORE / "roles", project / "tools/kit/roles", ignore=shutil.ignore_patterns("tests", "__pycache__"))
            for name in opencode.GUARDS:
                common.write(project / f".opencode/plugins/{name}.js", common.read(CORE / "deploy/stub.js").replace("GUARD", name))
            common.git("init", "-q", "-b", "main", cwd=project)
            common.git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-q", "--allow-empty", "-m", "x", cwd=project)
            slow = selftest.stand_in(home / "slow", "git", GIT % (str(trace), shutil.which("git")))
            env = {**os.environ, "PATH": os.pathsep.join([slow, os.environ["PATH"]]), **{f"XDG_{x}_HOME": str(home / x.lower()) for x in ("DATA", "CONFIG", "STATE", "CACHE")}, "HOME": str(home), "USERPROFILE": str(home),
                   "OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DISABLE_FREE_MODELS": "1"}
            with socket.create_server(("127.0.0.1", 0)) as one:  # without a port each service takes the same one, which the user's own may hold
                port = str(one.getsockname()[1])
            with Watch() as watch, open(home / "log", "wb") as log:
                server = subprocess.Popen([*exe, "serve", "--service", "--port", port], cwd=home, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=DETACHED)
                try:
                    self.until(lambda: any(home.glob("state/**/service.json")), home / "log")
                    at = common.read(next(home.glob("state/**/service.json")))
                    for what in ("plugin", "agent", "session"):
                        self.ask(at, what, project)
                    self.until(lambda: sum(x.startswith("-C") for x in self.gits(trace).values()) > 2, home / "log")  # the guards' own: without them nothing was looked at
                    time.sleep(1)
                finally:
                    common._kill_tree(server)
            self.assertTrue(watch.saw, "not one window was seen: no desktop here, or the look is broken")
            self.assertEqual([line for pid, line in self.gits(trace).items() if int(pid) in watch.pids], [])

    def gits(self, trace):
        """The words of each git that ran, by its process."""
        return dict(x.split(" ", 1) for x in (common.read(trace) or "").splitlines())

    def until(self, true, log):
        end = time.monotonic() + 60
        while not true():
            if time.monotonic() > end:
                self.fail(f"nothing after 60 s: {log.read_text(encoding='utf-8', errors='replace')[-500:]}")
            time.sleep(0.1)

    def ask(self, at, what, project):
        sign = base64.b64encode(f"opencode:{at['password']}".encode()).decode()
        where = urllib.parse.urlencode({"location[directory]": project.as_posix()})
        end = time.monotonic() + 60
        while True:  # `service.json` stands there before the server is ready
            try:
                with urllib.request.urlopen(urllib.request.Request(f"{at['url'].rstrip('/')}/api/{what}?{where}", headers={"authorization": f"Basic {sign}"}), timeout=60) as said:
                    return json.load(said)
            except urllib.error.HTTPError as e:
                if e.code != 503 or b"service_starting" not in e.read() or time.monotonic() > end:
                    raise
            time.sleep(0.5)


if __name__ == "__main__":
    unittest.main()
