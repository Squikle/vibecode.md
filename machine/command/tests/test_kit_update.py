"""kit_update: `vibecode update` on real git: a bare repository stands for GitHub, a clone for the owner's kit, a temp
folder for OpenCode's config. What moves (the clone, the installed copies) and what never does (a project)."""
import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("kit_update", Path(__file__).resolve().parents[1] / "kit_update.py")
ku = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ku)

G = ku.copies.GLOBAL
V1 = {"skills/vibecode/VERSION": "1\n", "skills/vibecode/scripts/a.py": "a1\n", "skills/vibecode/scripts/gone.py": "g\n",
      f"{G}/plugins/pacer/index.js": "q1\n", f"{G}/plugins/pacer/more.js": "w1\n",
      "skills/vibecode/scripts/mine.py": "m1\n", "skills/vibecode/scripts/dropped.py": "d1\n", "commands/vibecode.md": "c1\n",
      f"{G}/plugins/news/index.js": "n1\n", f"{G}/plugins/news/old.js": "o1\n", f"{G}/plugins/polish/index.js": "p1\n",
      "README.md": "r1\n"}
V2 = {"skills/vibecode/VERSION": "2\n", "skills/vibecode/scripts/a.py": "a2\n", "skills/vibecode/scripts/new.py": "n\n",
      "skills/vibecode/scripts/gone.py": None, "skills/vibecode/scripts/mine.py": "m2\n",
      "skills/vibecode/scripts/dropped.py": None,
      "machine/plugins/news/index.js": "n2\n", "machine/plugins/news/old.js": "o2\n", "machine/plugins/polish/index.js": "p2\n",
      "machine/plugins/pacer/index.js": "q2\n", "machine/command/vibecode.md": "c1\n", "skills/vibecode/SKILL.md": "s\n"}


def put(folder, files):
    for rel, text in files.items():
        p = Path(folder) / rel
        if text is None:
            p.unlink()
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        t = Path(tmp.name).resolve()
        cfg = t / "gitconfig"
        cfg.write_text("[user]\n\tname = t\n\temail = t@t\n[init]\n\tdefaultBranch = main\n[core]\n\tautocrlf = false\n",
                       encoding="utf-8")
        env = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(cfg), "GIT_CONFIG_NOSYSTEM": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.origin, self.clone, self.home, self.dev = t / "origin.git", t / "kit", t / "cfg" / "opencode", t / "dev"
        self.project = t / "project"
        self.git(t, "init", "-q", "--bare", str(self.origin))
        self.git(t, "clone", "-q", str(self.origin), str(self.dev))
        self.commit(V1, "v1")
        self.git(t, "clone", "-q", str(self.origin), str(self.clone))
        # installed from v1 (deploy.py --install, --global plugins/news): a CRLF copy of a.py, the owner's edit
        put(self.home, {"skills/vibecode/VERSION": "1\n", "skills/vibecode/scripts/a.py": "a1\r\n",
                        "skills/vibecode/scripts/gone.py": "g\n", "skills/vibecode/scripts/mine.py": "my own\n",
                        "skills/vibecode/scripts/dropped.py": "d edited\n",
                        "skills/vibecode/scripts/notes.txt": "the owner's\n", "commands/vibecode.md": "c1\n",
                        "plugins/news/index.js": "n1\n", "plugins/news/old.js": "o1\n",
                        "plugins/pacer/index.js": "q1\n", "plugins/pacer/more.js": "my own\n"})
        put(self.project, {"tools/work/kit.json": "{}", "docs/a.md": "mine\n"})

    def git(self, cwd, *args):
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def commit(self, files, msg):
        put(self.dev, files)
        self.git(self.dev, "add", "-A")
        self.git(self.dev, "commit", "-q", "-m", msg)
        self.git(self.dev, "push", "-q", "origin", "main")

    def go(self, fn, *args, **kw):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = fn(*args, **kw)
        return rc, out.getvalue()

    def read(self, rel):
        p = self.home / rel
        return p.read_bytes().decode("utf-8") if p.is_file() else None  # as written: CRLF stays

    def snapshot(self):
        return {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}


class Update(Base):
    def test_update_moves_the_clone_and_each_installed_copy_never_a_project(self):
        self.commit(V2, "v2 kit")
        self.git(self.dev, "tag", "v2.0.0")
        self.git(self.dev, "push", "-q", "origin", "v2.0.0")
        before = self.snapshot()
        rc, out = self.go(ku.update, self.clone, home=self.home, folder=self.project)
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.git(self.clone, "rev-parse", "HEAD"), self.git(self.dev, "rev-parse", "HEAD"))
        self.assertEqual(self.git(self.clone, "tag"), "v2.0.0")  # setup_new.py takes the newest version by its tag
        self.assertIn("1 commits", out)
        self.assertIn("v2 kit", out)
        for rel, want in (("skills/vibecode/VERSION", "2\n"), ("skills/vibecode/scripts/a.py", "a2\n"),
                          ("skills/vibecode/scripts/new.py", "n\n"), ("skills/vibecode/scripts/gone.py", None),
                          ("skills/vibecode/scripts/mine.py", "my own\n"), ("skills/vibecode/scripts/notes.txt",
                                                                             "the owner's\n"),
                          ("skills/vibecode/scripts/dropped.py", "d edited\n"),
                          ("plugins/news/index.js", "n2\n"), ("plugins/news/old.js", "o2\n"),
                          ("plugins/polish/index.js", None), ("commands/vibecode.md", "c1\n")):
            with self.subTest(rel):
                self.assertEqual(self.read(rel), want)
        for line in ("UPDATED skills/vibecode/scripts/a.py", "ADDED skills/vibecode/scripts/new.py",
                     "REMOVED skills/vibecode/scripts/gone.py", "EDITED skills/vibecode/scripts/mine.py: yours, kept",
                     "EDITED skills/vibecode/scripts/dropped.py: yours, kept; the kit dropped it",
                     "restart OpenCode", "Next: `vibecode` here", "/UPDATE.md first"):
            self.assertIn(line, out)
        self.assertEqual(self.snapshot(), before)  # the project: not one byte
        self.commit({"machine/plugins/pacer/more.js": "w2\n"}, "v3 kit: a better pacer")
        rc, out = self.go(ku.update, self.clone, home=self.home)
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.read("plugins/pacer/index.js"), self.read("plugins/pacer/more.js")), ("q2\n", "my own\n"))
        (self.home / ku.copies.SPARE / "old/plugins").mkdir(parents=True)  # the update after it was cut between its two renames
        os.rename(self.home / "plugins/news", self.home / ku.copies.SPARE / "old/plugins/news")
        self.assertIn("  HELD pacer: you changed more.js, so it gets nothing new\n  To take the kit's: `vibecode addons remove pacer`, then"
                      " `vibecode addons install pacer`; yours is moved aside, to ", out)
        rc, out = self.go(ku.update, self.clone, home=self.home)
        self.assertEqual(rc, 0, out)
        self.assertIn("kit: up to date", out)
        self.assertIn("plugins/news was cut off; the one before it is back", out)
        self.assertEqual(self.read("plugins/news/index.js"), "n2\n")
        self.assertIn("UPDATED 0", out.replace("EDITED 2", "UPDATED 0"))  # only the owner's two edits are left
        self.assertNotIn("UPDATED skills", out)

    def test_refused_and_offline_change_nothing(self):
        self.commit(V2, "v2 kit")
        head = self.git(self.clone, "rev-parse", "HEAD")
        cases = (("another branch", lambda: self.git(self.clone, "checkout", "-q", "-b", "dev"),
                  "on dev, not main", 2),
                 ("own commits", lambda: (put(self.clone, {"x.txt": "x"}), self.git(self.clone, "add", "x.txt"),
                                          self.git(self.clone, "commit", "-q", "-m", "mine")), "1 commits of its own", 2),
                 ("edited", lambda: put(self.clone, {"README.md": "edited\n"}), "edits to tracked files, first README.md",
                  2),
                 ("offline", lambda: self.git(self.clone, "remote", "set-url", "origin", str(self.origin) + "-gone"),
                  "offline: ", 3))
        for name, setup, said, code in cases:
            with self.subTest(name):
                self.git(self.clone, "checkout", "-q", "-f", "main")
                self.git(self.clone, "reset", "-q", "--hard", head)
                self.git(self.clone, "remote", "set-url", "origin", str(self.origin))
                setup()
                mark = self.git(self.clone, "rev-parse", "HEAD")
                rc, out = self.go(ku.update, self.clone, home=self.home)
                self.assertEqual(rc, code, out)
                self.assertIn(said, out)
                self.assertEqual(self.git(self.clone, "rev-parse", "HEAD"), mark)
        self.assertIn("the kit stays at", out)  # offline: the copies still synced from the clone as it is
        self.assertEqual(self.read("skills/vibecode/scripts/a.py"), "a1\r\n")  # same as the clone's v1: kept

    def test_copies_that_cannot_be_renewed_are_said_in_one_line(self):
        self.commit(V2, "v2 kit")
        with mock.patch.object(ku.copies, "alone", mock.Mock(side_effect=OSError("another vibecode is at work"))):
            rc, out = self.go(ku.update, self.clone, home=self.home)
        self.assertEqual((rc, out.splitlines()[-1]), (
            1, "the installed copies are not all renewed: another vibecode is at work; `vibecode update` again"))
        self.assertEqual((self.go(ku.update, self.clone, home=self.home)[0], self.read("plugins/news/index.js")), (0, "n2\n"))

    def test_a_rebase_of_his_goes_on(self):
        """The update runs while his `git rebase -i` waits for him to save its list: the branch is still `main`, the tree clean."""
        self.commit(V2, "v2 kit")
        head, t = self.git(self.clone, "rev-parse", "HEAD^{tree}"), self.clone.parent
        put(t, {"ask.py": "import contextlib, pathlib, runpy, sys\nm = runpy.run_path(sys.argv[1])\n"
                          "with open(sys.argv[4], 'w') as f, contextlib.redirect_stdout(f), contextlib.redirect_stderr(f):\n"
                          "    m['update'](pathlib.Path(sys.argv[2]), home=sys.argv[3])\n"})
        call = " ".join(f'"{Path(p).as_posix()}"' for p in (sys.executable, t / "ask.py", ku.__file__, self.clone, self.home, t / "said"))
        with mock.patch.dict(os.environ, {"GIT_SEQUENCE_EDITOR": call.replace(" ", " -I ", 1)}):
            self.git(self.clone, "rebase", "-q", "-i", "--root")
        self.assertIn("refused: a git rebase is at work in the clone", (t / "said").read_text())
        self.assertEqual((self.git(self.clone, "symbolic-ref", "--short", "HEAD"), self.git(self.clone, "rev-parse", "HEAD^{tree}")), ("main", head))

    def test_no_clone_and_no_copies(self):
        rc, out = self.go(ku.update, self.project, home=self.home)
        self.assertEqual(rc, 2)
        self.assertIn("no git clone of the kit", out)
        rc, out = self.go(ku.update, self.clone, home=self.home.parent / "empty")
        self.assertEqual(rc, 0, out)
        self.assertIn("copies: none installed", out)


class Check(Base):
    def test_check_says_and_changes_nothing(self):
        rc, out = self.go(ku.update, self.clone, check=True, home=self.home)
        self.assertEqual((rc, "up to date" in out), (0, True), out)
        self.commit(V2, "v2 kit")
        head = self.git(self.clone, "rev-parse", "HEAD")
        rc, out = self.go(ku.update, self.clone, check=True, home=self.home)
        self.assertEqual(rc, 1, out)
        self.assertIn("1 new commits on GitHub", out)
        self.assertEqual((self.git(self.clone, "rev-parse", "HEAD"), self.read("skills/vibecode/scripts/a.py")),
                         (head, "a1\r\n"))

    def test_the_daily_notice_says_once_a_day_and_auto_updates(self):
        self.commit(V2, "v2 kit")
        head = self.git(self.clone, "rev-parse", "HEAD")
        for now, said in ((1000.0, "1 new commits on GitHub"), (2000.0, ""), (1000.0 + ku.DAY, "1 new commits")):
            with self.subTest(now=now):
                rc, out = self.go(ku.notice, self.clone, now=now, home=self.home)
                self.assertIn(said, out)
                self.assertEqual(bool(out.strip()), bool(said))
        self.assertEqual(self.git(self.clone, "rev-parse", "HEAD"), head)
        ku.save(self.clone, {**ku.load(self.clone), "auto": True})
        rc, out = self.go(ku.notice, self.clone, now=1000.0 + 2 * ku.DAY, home=self.home)
        self.assertIn("the daily update", out)
        self.assertEqual(self.git(self.clone, "rev-parse", "HEAD"), self.git(self.dev, "rev-parse", "HEAD"))
        self.assertEqual(self.read("skills/vibecode/scripts/a.py"), "a2\n")

    def test_the_start_after_the_older_updater_looks_at_the_copies_once(self):
        """The updater before machine/ pulled, and did not know that place."""
        self.commit(V2, "v2 kit")
        self.git(self.clone, "pull", "-q", "--ff-only")
        ku.save(self.clone, {"checked": 1000.0})
        for said, news in (("UPDATED plugins/news/index.js", "n2\n"), ("", "n1\n")):
            _, out = self.go(ku.notice, self.clone, now=1001.0, home=self.home)
            self.assertEqual((said in out, bool(out), self.read("plugins/news/index.js")), (True, bool(said), news), out)
            put(self.home, {"plugins/news/index.js": "n1\n"})

    def test_local_branch_or_ahead_checkout_never_advises_vibecode_update(self):
        """Finding 4b: a local branch or a local checkout ahead of GitHub must not say 'N new commits on GitHub'."""
        self.commit(V2, "v2 kit")
        head = self.git(self.clone, "rev-parse", "HEAD")
        cases = (
            ("local branch", lambda: (self.git(self.clone, "checkout", "-q", "-b", "kit-pi-fix1"),
                                      put(self.clone, {"local.txt": "x"}), self.git(self.clone, "add", "local.txt"),
                                      self.git(self.clone, "commit", "-q", "-m", "local"))),
            ("local main ahead", lambda: (put(self.clone, {"ahead.txt": "y"}), self.git(self.clone, "add", "ahead.txt"),
                                          self.git(self.clone, "commit", "-q", "-m", "ahead"))),
        )
        for name, setup in cases:
            with self.subTest(name):
                self.git(self.clone, "checkout", "-q", "-f", "main")
                self.git(self.clone, "reset", "-q", "--hard", head)
                setup()
                rc, out = self.go(ku.update, self.clone, check=True, home=self.home)
                self.assertEqual(rc, 0, out)
                self.assertNotIn("new commits on GitHub", out)
                _, note = self.go(ku.notice, self.clone, now=900000.0, home=self.home)
                self.assertEqual(note.strip(), "", note)


if __name__ == "__main__":
    unittest.main()
