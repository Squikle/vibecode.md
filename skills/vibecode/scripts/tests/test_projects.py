"""projects: which folders `vibecode` offers at its start, in which order, and the list file it keeps. Temp folders and
a scratch home; nothing of the machine's own is read."""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("projects", Path(__file__).resolve().parents[1] / "projects.py")
projects = importlib.util.module_from_spec(spec)
spec.loader.exec_module(projects)

NOW = 1_800_000_000


def deployed(folder):
    return (folder / "kit").is_file()


def last_env(folder):
    return (folder / "kit").read_text(encoding="utf-8")


class Projects(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home, self.dev = self.root / "home", self.root / "dev"
        self.home.mkdir()

    def make(self, rel, kit="claude", used=None, head="ref: refs/heads/main\n", worktree=False):
        """A folder of a repository; its last checkout at `used`."""
        folder = self.root / rel
        git = folder / ".git"
        if worktree:
            git = self.root / "gitdirs" / folder.name
            folder.mkdir(parents=True)
            (folder / ".git").write_text(f"gitdir: {git}\n", encoding="utf-8")
        (git / "logs").mkdir(parents=True)
        (git / "HEAD").write_text(head, encoding="utf-8")
        (git / "logs/HEAD").write_text("", encoding="utf-8")
        os.utime(git / "logs/HEAD", (used or 1000, used or 1000))
        if kit is not None:
            (folder / "kit").write_text(kit, encoding="utf-8")
        return folder

    def rows(self, cwd):
        return projects.rows(cwd, deployed, last_env, home=self.home)

    def names(self, cwd):
        return [r["name"] + ("" if r["base"] else "?") for r in self.rows(cwd)]

    def keep(self, *rows):
        path = projects.list_file(self.home)
        path.write_text(json.dumps([{"path": str(p), "used": t} for p, t in rows]), encoding="utf-8")

    def test_a_row_holds_the_facts(self):
        web = self.make("dev/web", "pi", NOW, head="ref: refs/heads/feat/cart\n")
        here = self.make("dev/app", "", NOW - 50, head="0123456789abcdef\n")
        self.assertEqual(self.rows(here), [
            {"name": "app", "path": str(here), "branch": "0123456", "env": "", "used": NOW - 50, "here": True,
             "base": True},
            {"name": "web", "path": str(web), "branch": "feat/cart", "env": "pi", "used": NOW, "here": False,
             "base": True}])

    def test_who_is_listed_and_in_which_order(self):
        self.make("dev/old", used=100)
        self.make("dev/new", used=900)
        self.make("dev/plain", kit=None)
        self.make("dev/tree", worktree=True)
        self.make("dev/.hidden")
        (self.dev / "old/src/deep").mkdir(parents=True)
        far = self.make("far/known", used=500)
        self.make("far/beside", used=400)
        self.make("home/Documents")
        in_home = self.make("home/mine", used=300)
        self.keep((far, 5000), (self.dev / "new/../old", 200), (self.root / "gone/x", NOW), (in_home, 1))
        rest = ["beside", "mine"]
        for cwd, want in (("dev/old", ["old", "known", "new", *rest]),  # here first, whatever its last use
                          ("dev/plain", ["known", "new", *rest, "old", "plain?"]),  # no kit here: last, no default
                          ("dev", ["known", "new", *rest, "old", "dev?"]),  # the folder that holds the projects
                          ("dev/old/src/deep", ["old", "known", "new", *rest, "deep?"]),  # in a project: it is first
                          ("dev/tree", ["tree", "known", "new", *rest, "old"])):  # a worktree only when it is here
            with self.subTest(cwd=cwd):
                self.assertEqual(self.names(self.root / cwd), want)

    def test_alone(self):
        for kit, want in ((None, ["one?"]), ("claude", ["one"])):
            with self.subTest(kit=kit):
                self.assertEqual(self.names(self.make(f"{kit}/one", kit)), want)

    def test_a_bad_list_file_is_no_list(self):
        here, path = self.make("dev/app"), projects.list_file(self.home)
        for text in (b"", b"{", b"\xff\xfe", b"{}", b"[1, {}, null]", b'[{"path": 1, "used": 2}]',
                     b'[{"path": "rel", "used": 1}]', b'[{"path": "/x\\u0000", "used": NaN}]', b"[" * 100_000):
            with self.subTest(text=text[:40]):
                path.write_bytes(text)
                self.assertEqual(self.names(here), ["app"])
                projects.remember(here, self.home, NOW)
                self.assertEqual(json.loads(path.read_text(encoding="utf-8")), [{"path": str(here), "used": NOW}])

    def test_a_list_that_cannot_be_read_or_written_stops_nothing(self):
        here = self.make("dev/app")
        taken, gone = self.root / "taken", self.root / "gone"
        projects.list_file(taken).mkdir(parents=True)  # a folder has its name: neither read nor replaced
        for home in (taken, gone):
            with self.subTest(home=home.name):
                projects.remember(here, home, NOW)
                self.assertEqual(len(projects.rows(here, deployed, last_env, home=home)), 1)
                self.assertEqual(len(list(home.glob("*"))), int(home == taken))  # no temp file left

    def test_remember_keeps_the_last_ones(self):
        here, tree = self.make("dev/app"), self.make("dev/tree", worktree=True)
        self.keep(*((self.root / f"p{i}", i) for i in range(projects.KEEP + 5)), (here, 0))
        projects.remember(tree, self.home, NOW)  # a worktree: not a project of its own
        projects.remember(here, self.home, NOW)
        got = projects.listed(self.home)
        self.assertEqual((len(got), got[str(here)], str(tree) in got), (projects.KEEP, NOW, False))
        self.assertNotIn(str(self.root / "p5"), got)  # the oldest went
        self.assertEqual(self.rows(here)[0]["used"], NOW)

    def test_ago(self):
        for s, want in ((-5, "just now"), (59, "just now"), (60, "1 min ago"), (7200, "2 h ago"), (86400, "1 day ago"),
                        (30 * 86400, "30 days ago")):
            with self.subTest(s=s):
                self.assertEqual(projects.ago(NOW - s, NOW), want)
        self.assertEqual(projects.ago(None), "-")
        self.assertRegex(projects.ago(NOW - 40 * 86400, NOW), r"^\d{4}-\d\d-\d\d$")


if __name__ == "__main__":
    unittest.main()
