"""projects: which folders `vibecode` offers at its start, in which order, and the list file it keeps. Temp folders and
a scratch home; nothing of the machine's own is read."""
import errno
import importlib.util
import itertools
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("projects", Path(__file__).resolve().parents[1] / "projects.py")
projects = importlib.util.module_from_spec(spec)
spec.loader.exec_module(projects)

NOW = 1_800_000_000


def deployed(folder):
    return (folder / "kit").is_file()


def last_env(folder):
    return (folder / "kit").read_text(encoding="utf-8")


def git(at, *args):
    """git with no settings of the machine's and no repository of the caller's."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false",
                           "-c", "protocol.file.allow=always", *map(str, args)], cwd=at, env=env, capture_output=True)
    assert done.returncode == 0, done.stderr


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
        (web / "tools/kit").mkdir(parents=True)
        (web / "tools/kit/manifest.json").write_text("{}", encoding="utf-8")
        here = self.make("dev/app", "", NOW - 50, head="0123456789abcdef\n")
        self.assertEqual(self.rows(here), [
            {"name": "app", "path": str(here), "kit": "old vibecode", "branch": "0123456", "env": "", "used": NOW - 50,
             "here": True, "base": True, "reachable": True},
            {"name": "web", "path": str(web), "kit": "new vibecode", "branch": "feat/cart", "env": "pi", "used": NOW,
             "here": False, "base": True, "reachable": True}])

    def test_who_is_listed_and_in_which_order(self):
        self.make("dev/old", used=100)
        self.make("dev/new", used=900)
        self.make("dev/plain", kit=None)
        self.make("dev/tree", worktree=True)
        self.make("dev/.hidden")
        (self.dev / "old/src/deep").mkdir(parents=True)
        (self.dev / "tree/src/deep").mkdir(parents=True)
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
                          ("dev/tree", ["tree", "known", "new", *rest, "old"]),  # a worktree only when it is here
                          ("dev/tree/src/deep", ["tree", "known", "new", *rest, "old", "deep?"])):  # or holds it
            with self.subTest(cwd=cwd):
                self.assertEqual(self.names(self.root / cwd), want)

    def test_a_path_that_does_not_answer_hides_nothing(self):
        """A dead network host holds a file call for 20 s; two listed ones cost every local project (review 1)."""
        self.make("dev/plain", kit=None)
        for i in range(3):
            self.make(f"dev/app{i}", used=100 + i)
        slow = [self.root / f"nas{i}" / f"far{i}" for i in range(2)]
        self.keep(*((p, NOW + i) for i, p in enumerate(slow)))
        answer = threading.Event()
        self.addCleanup(answer.set)

        def deployed_slow(folder):
            return answer.wait(3) if any(folder == p or p.parent == folder for p in slow) else deployed(folder)
        for cwd, want in (("dev/plain", ["app2", "app1", "app0", "far1!", "far0!", "plain?"]),
                          ("dev/app0", ["app0", "app2", "app1", "far1!", "far0!"])):
            with self.subTest(cwd=cwd):
                start = time.monotonic()
                rows = projects.rows(self.root / cwd, deployed_slow, last_env, home=self.home)
                took = time.monotonic() - start
                self.assertEqual([r["name"] + ("" if r["base"] else "?") + ("" if r.get("reachable", True) else "!")
                                  for r in rows], want)
                self.assertLess(took, projects.LOOK_S + 0.5)
        with self.subTest("a slow look beside keeps what it found and says it was cut"):
            self.keep()
            rows = projects.rows(self.dev / "app0", lambda f: answer.wait(3) if f.name == "plain" else deployed(f),
                                 last_env, home=self.home)
            self.assertEqual([(r["name"], r["path"]) for r in rows if not r["reachable"]],
                             [("others in dev", str(self.dev))])
            self.assertIn("app0", [r["name"] for r in rows])

    def test_a_slow_look_at_this_folder_leaves_no_default(self):
        """Standing in app1, 1.5 s to read: it was `not reachable` and Enter took a sibling (review 2)."""
        for i in range(3):
            self.make(f"dev/app{i}", used=100 + i)
        sub = self.dev / "app1/sub"
        sub.mkdir()
        slow = lambda f: time.sleep(1.5 * (f == self.dev / "app1")) or deployed(f)
        real = projects.inside
        for (cwd, first), back in itertools.product(
                ((self.dev / "app1", ("app1", True, None, True)),  # here, its state unknown
                 (sub, ("others in app1", False, True, False))),  # maybe in a project: that look is late
                (False, True)):  # the order of a folder's entries, which no system promises
            ordered = lambda parent, home: sorted(real(parent, home), reverse=back)
            with self.subTest(cwd=cwd.name, back=back), mock.patch.object(projects, "inside", ordered):
                self.keep((self.dev / "app2", NOW))
                rows = projects.rows(cwd, slow, last_env, home=self.home)
                self.assertEqual(tuple(rows[0][k] for k in ("name", "here", "base", "reachable")), first)
                self.assertEqual([r["name"] for r in rows if r["base"] and r["reachable"]], ["app2", "app0"])
                self.assertEqual(sum(r["here"] for r in rows), 1)
                self.assertEqual(len({r["path"] for r in rows}), len(rows))  # each place said once

    def test_which_folder_is_on_the_new_core(self):
        """tools/kit/manifest.json, whole or not; a folder under it, up to its repository's top, lies in the project."""
        record = "tools/kit/manifest.json"
        for name, made, at, here, root in (
                ("whole", {record: '{"version": "0.1.0"}'}, "", True, ""),
                ("half-written", {record: '{"ver'}, "", True, ""),
                ("empty", {record: ""}, "", True, ""),
                ("a folder in its place", {record + "/x": ""}, "", True, ""),
                ("both kits", {record: "{}", "tools/work/kit.json": "{}"}, "", True, ""),
                ("the old kit", {"tools/work/kit.json": "{}"}, "", False, None),
                ("tools/kit of its own", {"tools/kit/kit.py": ""}, "", False, None),
                ("under it", {record: "{}", "src/deep/x": ""}, "src/deep", False, ""),
                ("in the hidden folder", {".vibecode/" + record: "{}"}, "", True, ""),
                ("asked there, where a git of its own is", {".vibecode/" + record: "{}", ".vibecode/.git/HEAD": ""}, ".vibecode", True, ""),
                ("a job there", {".vibecode/" + record: "{}", ".vibecode/jobs/a/.git": "gitdir: gone"}, ".vibecode/jobs/a", False, ""),
                ("a part of the old kit there", {".vibecode/app/tools/work/roles.json": "{}"}, ".vibecode/app", False, None),
                ("a repository of its own under it", {record: "{}", "vendor/.git/HEAD": "", "vendor/lib/x": ""},
                 "vendor/lib", False, None)):
            with self.subTest(name):
                project = self.make(f"cores/{name}", kit=None)
                for rel, text in made.items():
                    (project / rel).parent.mkdir(parents=True, exist_ok=True)
                    (project / rel).write_text(text, encoding="utf-8")
                folder = project / at
                self.assertEqual((projects.new_core(folder), projects.core_root(folder)),
                                 (here, None if root is None else project))
        with self.subTest("cannot be looked at: nothing may be installed"), \
                mock.patch.object(projects.os, "stat", side_effect=PermissionError):
            self.assertEqual(projects.core_root(self.root), self.root)

    def test_a_worktree_asks_the_main_checkout(self):
        """A lane whose branch is older than the core holds no manifest; a submodule is a repository of its own."""
        def commit(at):
            git(at, "add", "-A")
            git(at, "commit", "-q", "--allow-empty", "-m", "x")

        def repo(name, core, *init):
            at = self.root / name
            at.mkdir(parents=True)
            git(at, "init", "-q", "-b", "main", *init)
            commit(at)
            git(at, "branch", "old")
            if core:
                (at / "tools/kit").mkdir(parents=True)
                (at / "tools/kit/manifest.json").write_text("{}", encoding="utf-8")
                commit(at)
            return at

        def lane(of, name, branch="old"):
            at = self.root / "lanes" / name
            git(of, "worktree", "add", "-q", at, *([branch] if branch else []))
            return at

        app, plain = repo("core app", True), repo("plain", False)
        old, new = lane(app, "old"), lane(app, "new", "main~0")
        git(app, "worktree", "add", "-q", "-b", "in", app / ".work/lanes/in", "old")
        (old / "src/deep").mkdir(parents=True)
        for name, source in (("vendor", plain), ("vendored", app)):
            git(app, "submodule", "add", "-q", source, name)
        sub_lane, sub_core_lane = lane(app / "vendor", "sub"), lane(app / "vendored", "subcore")
        git(self.root, "clone", "-q", "--bare", app, "bare.git")
        bare_main, bare_old = lane(self.root / "bare.git", "bm", "main"), lane(self.root / "bare.git", "bo")
        git(self.root, "clone", "-q", "--bare", plain, "bare-plain.git")
        lane(self.root / "bare-plain.git", "pm", "main")
        moved = repo("moved on", True)  # the first checkout stands on the old branch, `main` in a lane
        git(moved, "checkout", "-q", "old")
        moved_main = lane(moved, "mm", "main")
        git(moved, "worktree", "add", "-q", "-b", "o2", self.root / "lanes/o2", "old")
        apart = repo("apart", True, "--separate-git-dir", self.root / "store")
        for name, text in (("nowhere", "gitdir: ../no/such/folder\\n"), ("garbled", "x\\n")):
            (self.root / name).mkdir()
            (self.root / name / ".git").write_text(text, encoding="utf-8")
        for name, folder, want in (
                ("a lane from before the core", old, app), ("a folder in it", old / "src/deep", app),
                ("a lane inside the project", app / ".work/lanes/in", app), ("a lane with the core", new, new),
                ("a folder that is not there yet", old / "later", app),
                ("a lane of the old kit's project", lane(plain, "plain"), None),
                ("a submodule of a core project", app / "vendor", None),
                ("a lane of that submodule", sub_lane, None),
                ("a lane of a submodule on the core", sub_core_lane, app / "vendored"),
                ("bare: a lane beside main's", bare_old, bare_main),
                ("bare, no core", lane(self.root / "bare-plain.git", "po"), None),
                ("main is in a lane", self.root / "lanes/o2", moved_main),
                ("the git folder is kept apart", apart, apart),
                ("its lane: no telling where the main checkout is", lane(apart, "apart"), self.root / "lanes/apart"),
                ("a .git that points nowhere", self.root / "nowhere", self.root / "nowhere"),
                ("a .git of no sense", self.root / "garbled", self.root / "garbled")):
            with self.subTest(name), mock.patch.object(subprocess, "Popen", side_effect=AssertionError("a process")):
                self.assertEqual(projects.core_root(folder), want)

    def test_the_refusal_names_a_command_that_is_there(self):
        root = self.root / "a b"
        (root / "tools/kit").mkdir(parents=True)
        for made, want in ((False, False), (True, True)):
            if made:
                (root / "tools/kit/kit.py").write_text("", encoding="utf-8")
            said = projects.core_says(root)
            with self.subTest(kit_py=made):
                self.assertEqual(("run: " in said, "runs the new core" in said), (want, True), said)

    def test_away_is_not_gone(self):
        path = str(self.root / "x")
        for error, want in ((OSError(errno.EHOSTDOWN, "down"), True),
                            (FileNotFoundError(errno.ENOENT, "none"), bool(os.path.splitdrive(path)[0]))):
            with self.subTest(error=error), mock.patch.object(projects.os, "stat", side_effect=error):
                self.assertEqual(projects.away(path), want)
        self.assertFalse(projects.away(path))  # its drive answers: the folder is gone

    def test_an_unreadable_seat_stops_nothing(self):
        here = self.make("dev/app")
        rows = projects.rows(here, deployed, mock.Mock(side_effect=PermissionError), home=self.home)
        self.assertEqual([(r["name"], r["env"]) for r in rows], [("app", "")])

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
                self.assertEqual([p.name for p in home.glob("*") if p.suffix != ".lock"],
                                 [projects.LIST] if home == taken else [])  # no temp file left

    def test_a_kit_copy_without_the_lock_stops_nothing(self):
        with mock.patch.object(projects, "locks", side_effect=FileNotFoundError):
            projects.remember(self.make("dev/app"), self.home, NOW)
        self.assertEqual(projects.listed(self.home), {})

    def test_remember_keeps_the_last_ones(self):
        here, tree = self.make("dev/app"), self.make("dev/tree", worktree=True)
        self.keep(*((self.root / f"p{i}", i) for i in range(projects.KEEP + 5)), (here, 0))
        projects.remember(tree, self.home, NOW)  # a worktree: not a project of its own
        projects.remember(here, self.home, NOW)
        got = projects.listed(self.home)
        self.assertEqual((len(got), got[str(here)], str(tree) in got), (projects.KEEP, NOW, False))
        self.assertNotIn(str(self.root / "p5"), got)  # the oldest went
        self.assertEqual(self.rows(here)[0]["used"], NOW)

    def test_starts_at_once_lose_no_entry(self):
        folders = [self.root / f"p{i}" for i in range(30)]
        starts = [threading.Thread(target=projects.remember, args=(f, self.home, NOW)) for f in folders]
        for t in starts:
            t.start()
        for t in starts:
            t.join()
        self.assertEqual(set(projects.listed(self.home)), set(map(str, folders)))

    def test_a_list_that_is_swapped_this_moment_is_read_again(self):
        """Some systems refuse the read then, and the start was not noted."""
        projects.remember(self.root / "a", self.home, NOW)
        read, busy = Path.read_text, [PermissionError] * 2

        def once_busy(path, *a, **k):
            if path == projects.list_file(self.home) and busy:
                raise busy.pop()
            return read(path, *a, **k)
        with mock.patch.object(Path, "read_text", once_busy):
            projects.remember(self.root / "b", self.home, NOW)
        self.assertEqual((set(projects.listed(self.home)), busy), ({str(self.root / "a"), str(self.root / "b")}, []))

    def test_ago(self):
        for s, want in ((-5, "just now"), (59, "just now"), (60, "1 min ago"), (7200, "2 h ago"), (86400, "1 day ago"),
                        (30 * 86400, "30 days ago")):
            with self.subTest(s=s):
                self.assertEqual(projects.ago(NOW - s, NOW), want)
        self.assertEqual(projects.ago(None), "-")
        self.assertRegex(projects.ago(NOW - 40 * 86400, NOW), r"^\d{4}-\d\d-\d\d$")


if __name__ == "__main__":
    unittest.main()
