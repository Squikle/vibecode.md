"""`kit settings back`, in a scratch project whose hidden folder has a copy of the kit: from each state the settings can be left in, and what it
refuses. That only the coordinator may run it, and every other way to throw work away stays shut: `test_outside.py`, `test_git_guard.py`.
The whole way to `kit status` "in sync": `core/tests/test_hidden.py`."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import common

FILE = ".kit/kit.json"
GOOD = json.dumps({"engine": "fake", "builders": 3, "name": "ж"}, ensure_ascii=False, indent=1) + "\n"
MINE = '{"engine": "nowhere"}'  # what another one wrote: no such coding tool is there
TORN = GOOD.encode("utf-8")[:-8]  # cut off within the last letter


class SettingsBack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(folder.cleanup)
        cls.top = Path(folder.name).resolve() / "pro ject" / common.HIDDEN
        shutil.copytree(common.HERE, cls.top / "tools/kit", ignore=shutil.ignore_patterns("__pycache__", ".work", "tests"))
        cls.git("init", "-q", "-b", "main", cls.top.parent, cwd=folder.name)
        cls.git("init", "-q", "-b", "main")
        cls.put(".gitignore", ".work/\n__pycache__/\n")
        cls.put(".gitattributes", "* text=auto eol=lf\n")  # as `kit deploy` writes it
        cls.put(FILE, "{}\n")
        cls.put("docs/a.md", "saved\n")
        cls.git("add", "-A"), cls.git("commit", "-q", "-m", "The first")
        cls.put(FILE, GOOD)
        cls.git("commit", "-qam", "The settings")
        cls.head = cls.git("rev-parse", "HEAD")

    @classmethod
    def git(cls, *args, cwd=None):
        return subprocess.run(["git", "-c", "core.autocrlf=false", *map(str, args)], cwd=cwd or cls.top, check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()

    @classmethod
    def put(cls, path, what):
        (cls.top / path).parent.mkdir(parents=True, exist_ok=True)
        (cls.top / path).write_bytes(what if isinstance(what, bytes) else what.encode("utf-8"))

    def setUp(self):
        shutil.rmtree(self.top / ".work", ignore_errors=True)
        self.git("reset", "-q", "--hard", self.head)

    def back(self, *more, code=0, env=None, start=()):
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", *start, str(self.top / "tools/kit/kit.py"), "settings", *(more or ("back",))], cwd=self.top.parent,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", env={**os.environ, **(env or {})})
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def kept(self):
        return sorted(x.read_bytes() for x in (self.top / ".work/kit/settings").glob("*"))

    def test_it_is_back_from_every_state_and_nothing_else_moves(self):
        cases = {  # what is staged, or None; what lies there, or None: no file; what is kept
            "another coding tool, staged, as on 12-28": (MINE, MINE, [MINE]), "the same, not staged": (None, MINE, [MINE]), "cut off": (None, TORN, [TORN]), "empty": (None, "", [""]),
            "no object": (None, "[]", ["[]"]), "staged, and written over once more": (MINE, "{", ["{", MINE]), "staged alone": (MINE, GOOD, [GOOD, MINE]), "gone": (None, None, []),
            "staged with bytes that are no letters": (b"\xe9\xff", "{", ["{", b"\xe9\xff"])}
        for name, (staged, lies, kept) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.put("docs/a.md", "nobody saved this\n")
                self.put("docs/b.md", "nor this\n"), self.git("add", "docs/b.md")
                if staged is not None:
                    self.put(FILE, staged), self.git("add", FILE)
                (self.top / FILE).unlink() if lies is None else self.put(FILE, lies)
                said = self.back()
                self.assertIn("SETTINGS back", said)
                self.assertEqual((self.top / FILE).read_bytes(), GOOD.encode("utf-8"))
                self.assertEqual(self.git("status", "--porcelain").split("\n"), ["M docs/a.md", "A  docs/b.md"])  # the first line without its space
                self.assertEqual((self.top / "docs/a.md").read_text(encoding="utf-8"), "nobody saved this\n")
                self.assertEqual(self.kept(), sorted(x if isinstance(x, bytes) else x.encode("utf-8") for x in kept))
                self.assertIn("as saved", self.back())  # once more changes nothing, and keeps nothing
                self.assertEqual(len(self.kept()), len(kept))

    def test_a_file_that_git_was_told_not_to_look_at(self):
        for mark in ("skip-worktree", "assume-unchanged"):
            with self.subTest(mark):
                self.setUp()
                self.git("update-index", f"--{mark}", FILE)
                self.addCleanup(self.git, "update-index", f"--no-{mark}", FILE)
                self.put(FILE, "{")
                self.assertEqual(self.git("status", "--porcelain"), "")  # git sees nothing
                self.assertIn("SETTINGS back", self.back())
                self.assertEqual(((self.top / FILE).read_bytes(), self.kept()), (GOOD.encode("utf-8"), [b"{"]))
                self.doCleanups()

    def test_a_file_of_the_old_size_and_the_old_time(self):
        path, old = self.top / FILE, (1_600_000_000, 1_600_000_000)
        os.utime(path, old)
        self.git("update-index", "--refresh")
        self.put(FILE, bytes(len(GOOD.encode("utf-8"))))
        os.utime(path, old)
        self.assertIn("SETTINGS back", self.back())
        self.assertEqual(path.read_bytes(), GOOD.encode("utf-8"))

    def test_a_file_whose_time_nobody_here_may_set(self):
        """On Linux and macOS one that another user wrote, as from a container; git can replace it all the same."""
        self.put(FILE, "{")
        shut = """import os, runpy, sys
def utime(path, *_, **__):
    if str(path).endswith("kit.json"):
        print("no time set")
        raise PermissionError(1, "Operation not permitted", str(path))
os.utime, sys.argv = utime, sys.argv[1:]
sys.path.insert(0, os.path.dirname(sys.argv[0]))
runpy.run_path(sys.argv[0], run_name="__main__")"""
        said = self.back(start=("-c", shut))
        self.assertIn("no time set", said)  # else this proves nothing
        self.assertIn("SETTINGS back", said)
        self.assertEqual(((self.top / FILE).read_bytes(), self.kept()), (GOOD.encode("utf-8"), [b"{"]))

    def test_git_takes_the_old_file_away_and_writes_no_new_one(self):
        """A missing file reads as "nothing set" for the guards, and the project's stricter lines would be gone."""
        self.put(".git/info/attributes", f"{FILE} filter=broken\n")
        self.addCleanup((self.top / ".git/info/attributes").unlink)
        for key, what in (("smudge", "exit 1"), ("clean", "cat"), ("required", "true")):
            self.git("config", f"filter.broken.{key}", what)
        self.addCleanup(self.git, "config", "--remove-section", "filter.broken")
        self.put(FILE, "{")
        said = self.back(code=3)
        self.assertIn("git could not write", said)
        self.assertIn(next((self.top / ".work/kit/settings").glob("*")).as_posix(), said)
        self.assertEqual(((self.top / FILE).read_bytes() if (self.top / FILE).exists() else "gone", self.kept()), (b"{", [b"{"]))

    def test_when_git_cannot_write_it_the_copies_are_named(self):
        self.put(FILE, MINE), self.git("add", FILE)
        self.put(FILE, "{")
        (self.top / ".kit").chmod(0o555)  # stops git where an open file does not
        self.addCleanup((self.top / ".kit").chmod, 0o755)
        with (self.top / FILE).open("rb"):
            said = self.back(code=3)
        for copy in (self.top / ".work/kit/settings").glob("*"):
            self.assertIn(copy.as_posix(), said)
        self.assertEqual(((self.top / FILE).read_bytes(), self.kept()), (b"{", sorted([b"{", MINE.encode()])))

    def test_what_git_writes_in_another_form_is_not_called_back(self):
        self.put(".git/info/attributes", f"{FILE} text working-tree-encoding=UTF-16\n")
        self.addCleanup((self.top / ".git/info/attributes").unlink)
        self.put(FILE, "{")
        self.assertIn("still not as the last commit has it", self.back(code=1))
        self.assertEqual(self.kept(), [b"{"])

    def test_no_other_file_no_other_commit(self):
        self.put(FILE, MINE), self.put("docs/a.md", "nobody saved this\n")
        for more in (("back", "docs/a.md"), ("back", "HEAD~1"), ("back", "--source", "HEAD~1"), ("back", "."), ("docs/a.md",), ("bac",)):
            with self.subTest(more):
                self.back(*more, code=2)
        other = self.top.parent.with_name("other")  # another repository, named by what git reads from the environment
        other.mkdir()
        self.git("init", "-q", "-b", "main", cwd=other)
        (other / ".kit").mkdir()
        (other / FILE).write_text('{"ship": "request"}', encoding="utf-8")
        self.git("add", "-A", cwd=other), self.git("commit", "-q", "-m", "Theirs", cwd=other)
        self.assertEqual((self.top / FILE).read_text(encoding="utf-8"), MINE)
        self.back(env={"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(self.top), "GIT_INDEX_FILE": str(other / ".git/index")})
        self.assertEqual((self.top / FILE).read_bytes(), GOOD.encode("utf-8"))
        self.assertEqual((self.top / "docs/a.md").read_text(encoding="utf-8"), "nobody saved this\n")

    def test_refused_and_nothing_changes(self):
        def merging():
            (self.top / ".git/MERGE_HEAD").write_text(self.head + "\n")
            self.addCleanup((self.top / ".git/MERGE_HEAD").unlink, missing_ok=True)

        def elsewhere():
            self.git("switch", "-q", "-C", "side")
            self.addCleanup(self.git, "switch", "-q", "main")

        def held():  # by another program
            if os.name == "nt":
                import msvcrt
                file = (self.top / FILE).open("r+b")
                self.addCleanup(file.close)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                (self.top / FILE).chmod(0)
                self.addCleanup((self.top / FILE).chmod, 0o644)
        cases = (("a merge is open", merging, 3, "a merge is open"), ("another program holds it", held, 3, "nothing was changed"), ("the last commit's is torn too", lambda: self.git("commit", "-qam", "Torn"), 1, "cannot be read either"),
                 ("no commit has it", lambda: (self.git("rm", "-q", "--cached", FILE), self.git("commit", "-q", "-m", "Gone")), 1, "has no .kit/kit.json"),
                 ("another branch", elsewhere, 1, "main"))
        for name, make, code, want in cases:
            with self.subTest(name):
                self.setUp()
                self.put(FILE, "{")
                make()
                self.assertIn(want, self.back(code=code))
                self.doCleanups()
                self.assertEqual(((self.top / FILE).read_text(encoding="utf-8"), self.kept()), ("{", []))

    def test_a_folder_that_leads_elsewhere_is_not_followed(self):
        away, kit = self.top.parent.with_name("away"), self.top / ".kit"
        away.mkdir()
        (away / "kit.json").write_text("another one's", encoding="utf-8")
        shutil.rmtree(kit)
        if os.name == "nt":  # a junction needs no rights
            subprocess.run(["cmd", "/c", "mklink", "/J", str(kit), str(away)], check=True, capture_output=True)
        else:
            kit.symlink_to(away)
        try:
            self.assertIn("is a link", self.back(code=1))
            self.assertEqual(((away / "kit.json").read_text(encoding="utf-8"), self.kept()), ("another one's", []))
        finally:
            os.rmdir(kit) if os.name == "nt" else kit.unlink()


if __name__ == "__main__":
    unittest.main()
