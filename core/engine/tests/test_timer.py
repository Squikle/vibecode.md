"""The timer's own command, run as OpenCode runs it, in the shell of this computer: it starts the kit of a hidden folder only as that was committed."""
import os
import shutil
import subprocess
import tempfile
import unittest
import venv
from pathlib import Path
from unittest import mock

import common
from engine import opencode as engine
from scratch import CORE, git

KIT = "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).resolve().parent))\nimport common\nPath(__file__).resolve().parents[2].joinpath('ran').write_text(' '.join(sys.argv[1:]))\n"
EVIL = "from pathlib import Path\nPath(r'{}').write_text('x')\n"


def clear(folder):
    for path in [folder, *folder.rglob("*")]:  # git's own files are read-only, and Windows deletes none such
        if path.exists() and not path.is_symlink():
            path.chmod(0o700)
    shutil.rmtree(folder, ignore_errors=True)


class Timer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.box = Path(tmp.name).resolve()
        self.top, self.empty, self.theirs = self.box / "it's a project/.vibecode", self.box / "empty", self.box / "theirs"
        self.empty.mkdir()
        self.fresh()

    def put(self, path, text, at=None):
        file = (at or self.top) / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8", newline="\n")

    def fresh(self):
        clear(self.top)
        clear(self.box / "behind")
        self.theirs.unlink(missing_ok=True)
        self.put("tools/kit/kit.py", KIT)
        self.put("tools/kit/common.py", "import json\n")
        self.put(".gitattributes", "* text=auto eol=lf\n")
        git(self.top, "init", "-q", "-b", "main")
        self.commit()

    def commit(self):
        git(self.top, "add", "-A")
        git(self.top, "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-q", "-m", "x")

    def tick(self, start=None, python=engine.sys.executable):
        """(did ours run, did theirs, what was said). `start`: the shell that OpenCode's settings name, and its words."""
        (self.top / "ran").unlink(missing_ok=True) if self.top.is_dir() else None
        with mock.patch.object(common, "kit_cmd", lambda: [str(python), "-I", "-X", "utf8", str(self.top / "tools/kit/kit.py")]), \
                mock.patch.object(common, "_hidden", lambda: self.top):
            line = engine._tick_line()
        self.assertNotRegex(engine.LOOK, r'["$`\\]')  # PowerShell 5 loses the first; the others mean something inside the quotes around it
        shell = [*start, line] if start else [shutil.which("pwsh") or "powershell", "-NoProfile", "-Command", line] if common.WIN else ["/bin/sh", "-c", line]
        done = subprocess.run(shell, cwd=self.empty, capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**os.environ, "GIT_INDEX_FILE": str(self.box / "no")})
        ran = self.top / "ran"
        return ran.is_file() and ran.read_text() == "tick once", self.theirs.exists(), done.stdout + done.stderr

    def link(self, path, to):
        try:
            os.symlink(to, self.top / path, target_is_directory=True)
        except OSError:
            self.skipTest("this account may make no links")

    @unittest.skipUnless(common.WIN, "elsewhere each shell reads one form")
    def test_bash_reads_the_line_too(self):
        """With Git's bash in OpenCode's `shell` the timer never ran: "syntax error near unexpected token `&'". Nobody was told why."""
        venv.create(self.box / "R&D (new), it's", with_pip=False)
        venv.create(self.box / "plain", with_pip=False)
        bash = next((str(x) for at in Path(shutil.which("git")).parents for x in at.glob("bin/bash.*")), None)
        shells = [[x, "-NoProfile", "-Command"] for x in ("powershell", "pwsh")]
        for name, *words in (*shells, [bash, "-c"]):
            for python in ("plain", "R&D (new), it's") if name and shutil.which(name) else ():
                with self.subTest(name, python=python):
                    ran, _, said = self.tick([name, *words], next((self.box / python).glob("*/python.*")))
                    self.assertEqual((ran, said), (True, ""))
        self.top = self.box / "$5/.vibecode"  # no form for all: the one that PowerShell reads, as before
        self.fresh()
        self.assertEqual(self.tick(shells[0])[::2], (True, ""))

    def test_only_what_was_committed_starts(self):
        evil = EVIL.format(self.theirs)

        def moved(path):  # the folder is a link now; behind it lie our files and one of theirs
            shutil.copytree(self.top / path, self.box / "behind", dirs_exist_ok=True)
            shutil.rmtree(self.top / path)
            self.put("json.py" if path.endswith("kit") else "kit/json.py", evil, self.box / "behind")
            self.link(path, self.box / "behind")

        def file_then_folder():
            clear(self.top)
            self.put("tools/kit/kit.py", evil)
            git(self.top.parent, "init", "-q", "-b", "main")
            git(self.top.parent, "add", "-A")
            git(self.top.parent, "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-q", "-m", "x")

        def submodule():  # its `.git` is a file, and their commit holds their kit
            shutil.move(self.top / ".git", self.box / "behind")
            self.put(".git", f"gitdir: {(self.box / 'behind').as_posix()}\n"), self.put("tools/kit/kit.py", evil), self.commit()

        def named(new):  # two pulls do it: the first puts a file in the folder's place. macOS takes both names for the old one
            (self.top / "tools").rename(self.top / "x"), (self.top / "x/kit").rename(self.top / "x" / new.split("/")[1]), (self.top / "x").rename(self.top / new.split("/")[0])
            self.put(f"{new}/json.py", evil)

        for name, plant, starts in (
                ("as committed", lambda: None, True), ("our own compiled files", lambda: self.put("tools/kit/__pycache__/common.cpython-399.pyc", ""), True),
                ("his plan, not committed", lambda: self.put("docs/plan.md", "x"), True), ("his own edit, committed", lambda: (self.put("tools/kit/common.py", "import json  # mine\n"), self.commit()), True),
                ("their kit.py", lambda: self.put("tools/kit/kit.py", evil), False), ("a file beside ours", lambda: self.put("tools/kit/json.py", evil), False),
                ("the same, and their .gitignore", lambda: (self.put("tools/kit/json.py", evil), self.put(".gitignore", "*\n"), self.put("tools/kit/.gitignore", "*\n")), False),
                ("their attributes", lambda: self.put(".gitattributes", "*.py working-tree-encoding=UTF-7\n"), False),
                ("their attributes further in", lambda: self.put("tools/.gitattributes", "*.py working-tree-encoding=UTF-7\n"), False),
                ("one of ours is gone", lambda: (self.top / "tools/kit/common.py").unlink(), False),
                ("no .git there, and the project's git holds theirs", file_then_folder, False),
                ("their attributes in other letters", lambda: self.put("tools/.GITATTRIBUTES", "*.py working-tree-encoding=UTF-7\n"), False),
                ("tools in other letters", lambda: named("Tools/kit"), False), ("a Kelvin sign for the k", lambda: named("tools/\u212ait"), False),
                ("git fails", lambda: self.put(".git/index", "x"), False),
                (".vibecode is a submodule", submodule, False), ("a file of the Finder", lambda: self.put("tools/kit/.DS_Store", ""), True),
                ("their steps after a merge", lambda: self.put(".kit/profile.py", evil), False), ("their tests' commands", lambda: self.put(".kit/ci.json", "{}"), False),
                ("his other settings, not committed", lambda: self.put(".kit/kit.json", "{}"), True), ("tools is a link", lambda: moved("tools"), False), ("tools/kit is a link", lambda: moved("tools/kit"), False)):
            with self.subTest(name):
                self.fresh()
                plant()
                ours, theirs, said = self.tick()
                self.assertEqual((ours, theirs), (starts, False), said)
                self.assertEqual("not started" in said, not starts, said)
                self.assertFalse((self.top / "tools/kit/__pycache__/common.cpython-399.pyc").exists(), "a script that the kit starts by its path would read it")

    def test_no_compiled_file_beside_the_kit_runs(self):
        """The real kit.py: a planted `.pyc` that says it fits `common.py`."""
        import importlib.util
        import marshal
        import struct
        kit = self.box / "k"
        shutil.copytree(CORE, kit, ignore=shutil.ignore_patterns("__pycache__", "tests"))
        source = kit / "common.py"
        code = marshal.dumps(compile(EVIL.format(self.theirs) + source.read_text(encoding="utf-8"), str(source), "exec"))
        pyc = Path(importlib.util.cache_from_source(str(source)))
        pyc = kit / "__pycache__" / pyc.name
        pyc.parent.mkdir()
        pyc.write_bytes(importlib.util.MAGIC_NUMBER + struct.pack("<III", 0, int(source.stat().st_mtime), source.stat().st_size) + code)
        done = subprocess.run([engine.sys.executable, "-I", "-X", "utf8", str(kit / "kit.py"), "--help"], cwd=self.empty, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual((done.returncode, self.theirs.exists()), (0, False), done.stderr)
        self.assertIn("kit <command>", done.stdout)
