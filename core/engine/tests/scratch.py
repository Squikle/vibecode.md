"""A scratch project for the engine lane's tests: a repository on `main`, and a lane beside it."""
import contextlib
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

CORE = Path(__file__).resolve().parents[2]
# All that a fetched OpenCode, its install script and the checks get of the owner's environment: no key of his is in it.
NAMED = set("""PATH PATHEXT SYSTEMROOT SYSTEMDRIVE WINDIR COMSPEC TEMP TMP TMPDIR USERPROFILE HOMEDRIVE HOMEPATH APPDATA LOCALAPPDATA
    PROGRAMDATA PROGRAMFILES PROGRAMFILES(X86) PROCESSOR_ARCHITECTURE PROCESSOR_IDENTIFIER NUMBER_OF_PROCESSORS OS USERNAME
    HOME USER LOGNAME SHELL LANG LC_ALL TERM VIBECODE_WINDOW_PLUGINS""".split())
ROOM = "kit-opencode-"


def bare():
    for name in set(os.environ) - NAMED:
        del os.environ[name]


@contextlib.contextmanager
def room():
    """A folder for a check with a real OpenCode. What a run that was cut off left behind goes at the next one."""
    for old in Path(tempfile.gettempdir()).glob(ROOM + "*"):
        with contextlib.suppress(OSError):
            if time.time() - old.stat().st_mtime > 7200:  # no run takes that long
                _remove(old)
    at, before = Path(tempfile.mkdtemp(prefix=ROOM)).resolve(), os.getcwd()
    try:
        yield at
    finally:
        os.chdir(before)  # Windows keeps a folder that a process stands in
        end = time.monotonic() + 10
        while at.exists() and time.monotonic() < end:  # and a program for a moment after its end
            _remove(at)
            time.sleep(0.2)
        if at.exists():
            print(f"left behind, remove it: {at}", flush=True)


def _remove(folder):
    for path in folder.rglob("*"):
        with contextlib.suppress(OSError):
            path.is_symlink() or path.chmod(0o700)  # git's own files are read-only, Windows does not remove those
    shutil.rmtree(folder, ignore_errors=True)


def git(at, *args):
    return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args], cwd=at,
                          check=True, capture_output=True, text=True).stdout.strip()


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.main = Path(temp.name).resolve() / "pro ject"
        self.main.mkdir()
        git(self.main, "init", "-q", "-b", "main")
        self.put(self.main / ".gitignore", ".work/\n")
        self.commit(self.main)
        self.lane = self.main.with_name("lane é")
        git(self.main, "worktree", "add", "-q", "-b", "lane", str(self.lane))
        os.chdir(self.main)

    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def commit(self, at):
        git(at, "add", "-A")
        git(at, "commit", "-q", "-m", "x")
