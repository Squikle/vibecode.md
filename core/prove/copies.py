"""The two copies `kit prove` works in, outside the project: `old`, the code before the change with the tests of now, and `new`.

Each is a clone of its own with no server, so nothing a test does with git reaches the project, and git lists no worktree more.
`.work/<id>/prove-run.json` names the folder before it is made, and the run at work. So the next `kit prove <id>` takes away
exactly what one that was cut off left, and nothing else."""
import contextlib
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import common
from branch import shared
from gate import lock
from pack import change
from prove import ends

NAME = re.compile(r"kit-prove-[0-9a-f]{12}")
GIT = ("-c", "core.longpaths=true", "-c", "core.hooksPath=.git/none")


class Copies:
    def __init__(self, batch):
        self.record = shared.folder(batch) / "prove-run.json"
        self.folder = Path(tempfile.gettempdir()).resolve() / f"kit-prove-{uuid.uuid4().hex[:12]}"
        self.old, self.new, self.temp = (self.folder / x for x in ("old", "new", "temp"))
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GIT_", "KIT_", "VIBECODE_", "OPENCODE"))}
        self.env.update(PYTHONDONTWRITEBYTECODE="1", GIT_LFS_SKIP_SMUDGE="1", **dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(self.temp)))
        self.stuck = []  # copies that could not be deleted

    def make(self, base, head, paths):
        self.note()
        self.temp.mkdir(parents=True)
        for tree, commit in ((self.old, base), (self.new, head)):
            self.git("clone", "-q", "-s", "-n", "-o", "origin", common.main_tree(), tree)
            self.git("remote", "remove", "origin", cwd=tree)
            self.git("checkout", "-q", "--detach", commit, cwd=tree)
        tests = [p for p in paths if change.is_test(p)]
        there = set(shared.told("ls-tree", "-r", "-z", "--name-only", head).split("\0"))
        for n in range(0, len(tests), 100):
            if some := [p for p in tests[n:n + 100] if p in there]:
                self.git("checkout", "-q", head, "--", *some, cwd=self.old)
        for path in set(tests) - there:
            (self.old / path).unlink(missing_ok=True)

    def note(self, **run):
        common.write(self.record, {"folder": str(self.folder), "left": self.stuck, **run})

    def git(self, *args, cwd=None):
        done = common.run(["git", *GIT, *args], 600, cwd=cwd or self.folder, env=self.env)
        if done.returncode:
            common.refuse(f"cannot make the copy to run tests in: git {args[0]}: {(done.stderr or done.stdout).strip()[-300:]}", "see git's message")

    def run(self, args, cwd, seconds, more):
        """(exit code, what it printed); None: it had to be ended after `seconds`. The run is on record while it works."""
        log = self.temp / "out.txt"
        with open(log, "wb") as out:
            whole = ends.Whole([str(x) for x in args], cwd=cwd, env={**self.env, **more}, stdin=subprocess.DEVNULL, stdout=out, stderr=out)
            try:
                self.note(pid=whole.proc.pid, started=lock.started(whole.proc.pid) or time.time())
                code = whole.proc.wait(seconds)
            except subprocess.TimeoutExpired:
                code = None
            finally:
                whole.end()
        return code, log.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n")

    def modules(self, tree, folder, real, homes):
        """`node_modules` of `folder` in a copy: a folder of its own with a link for each package, a scope (`@x`) too, so that what
        is written beside them (a cache) stays in the copy. What is written into a package reaches the real one; but one of the project
        itself (`homes`: where the project stands) is the copy's own, and is left out where that has none."""
        at = tree / folder / "node_modules"
        if at.exists():
            return
        at.mkdir(parents=True)
        for row in os.scandir(real):
            if row.name.startswith(".") and row.name not in (".bin", ".pnpm") or not row.is_dir():
                continue
            if row.name.startswith("@"):
                (at / row.name).mkdir()
                for one in os.scandir(row.path):
                    if one.is_dir():
                        self.package(tree, Path(one.path), at / row.name / one.name, homes)
            else:
                self.package(tree, Path(row.path), at / row.name, homes)

    def package(self, tree, src, dst, homes):
        real = src.resolve()
        own = next((x for home in homes if real.is_relative_to(home) and "node_modules" not in (x := real.relative_to(home)).parts), None)
        if own is None:
            shared.link(src, dst)
        elif (tree / own).is_dir():
            shared.link(tree / own, dst)
            if (real / "node_modules").is_dir():
                self.modules(tree, own, real / "node_modules", homes)


@contextlib.contextmanager
def held(batch):
    """The copies, not made yet. They go at the end, however it ends; one that cannot stands in `stuck`, and the next one tries it."""
    with common.lock(f"prove-{batch}", 0.3):
        out = Copies(batch)
        out.stuck = clean(out.record)
        try:
            yield out
        finally:
            out.stuck = clean(out.record)


def clean(record):
    """Ends the run and deletes the folders that a record names. Nobody else works with them: the caller holds the lock.
    The folders that stay; the record keeps them."""
    left = common.read(record) if record.exists() else None
    if not isinstance(left, dict):
        record.unlink(missing_ok=True)
        return []
    more = left.get("left")
    folders = [x for x in map(Path, map(str, [left.get("folder"), *(more if isinstance(more, list) else [])])) if NAME.fullmatch(x.name) and x.is_absolute()]
    pid = left.get("pid")
    if type(pid) is int and lock.alive(pid) and abs((lock.started(pid) or 0) - left.get("started", 0)) < 3:
        ends.group(pid)
    stuck = [str(x) for x in folders if x.is_dir() and not shared.is_link(x) and not gone(x)]
    common.write(record, {"left": stuck}) if stuck else record.unlink(missing_ok=True)
    return stuck


def gone(folder):
    """The folder deleted, a link in it as a link: what it points at stays."""
    at = ("\\\\?\\" if common.WIN else "") + str(folder)

    def loosen(func, name, _):  # git's own files are read-only
        with contextlib.suppress(OSError):
            os.chmod(os.path.dirname(name), stat.S_IRWXU)
            if not shared.is_link(name):
                os.chmod(name, stat.S_IRWXU)
            if func in (os.unlink, os.rmdir):  # one that reads a folder takes more than its name: the next round does it
                func(name)
    for n in range(20):
        shutil.rmtree(at, onerror=loosen)
        if not os.path.lexists(at):
            return True
        time.sleep(0.1 * min(n, 5))  # Windows: a program that was just ended lets go a moment later
    return False
