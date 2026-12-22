"""`main_hook.mjs` on real git: `pack-refs` and `gc`, which move `main` from its own file into `packed-refs`, pass; a real
deletion of `main` is refused however `main` is stored at that moment. A scratch repository in the temp folder."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import guard_run

PACK = (("pack-refs", "--all"), ("gc", "-q"), ("gc", "-q", "--prune=now"))
DELETE = (("branch", "-D", "main"), ("update-ref", "-d", "refs/heads/main"), ("update-ref", "--no-deref", "-d", "refs/heads/main"))


@unittest.skipIf(guard_run.NODE is None or shutil.which("git") is None, "no node or git")
class PackRefs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root, self.lane = self.tmp / "r", self.tmp / "lane"
        self.root.mkdir()
        self.ok("init", "-q", "-b", "main")
        self.ok("commit", "-q", "--allow-empty", "-m", "a")
        self.ok("branch", "side")
        self.ok("worktree", "add", "-q", "-b", "lane", str(self.lane))
        done = subprocess.run([guard_run.NODE, str(guard_run.GUARD / "main_hook.mjs"), "install", str(self.root)],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertTrue(done.stdout.startswith("installed: "), done.stdout + done.stderr)

    def git(self, *a, at=None):
        env = {k: v for k, v in os.environ.items() if k not in ("VIBECODE_MAIN", "GIT_DIR")}
        return subprocess.run(["git", "-C", str(at or self.root), "-c", "user.name=t", "-c", "user.email=t@t", *a], env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=60)

    def ok(self, *a, at=None):
        done = self.git(*a, at=at)
        self.assertEqual((done.returncode, "main-guard" in done.stderr), (0, False), f"{a}: {done.stderr}")
        return done.stdout.strip()

    def stored(self):  # (main in its own file, main in `packed-refs`)
        packed = self.root / ".git" / "packed-refs"
        return ((self.root / ".git" / "refs" / "heads" / "main").exists(),
                packed.exists() and " refs/heads/main\n" in packed.read_text(encoding="utf-8"))

    def refused(self, state):
        self.assertEqual(self.stored(), state)
        head = self.ok("rev-parse", "main")
        self.ok("switch", "-q", "side")  # git itself keeps a branch that is checked out
        for at in (self.root, self.lane):
            for call in DELETE:
                with self.subTest(state=state, at=at.name, call=call):
                    done = self.git(*call, at=at)
                    self.assertNotEqual(done.returncode, 0)
                    self.assertIn("main-guard (git hook): `main` moves to nothing: a deletion", done.stderr)
                    self.assertEqual((self.ok("rev-parse", "refs/heads/main"), self.stored()), (head, state))
        self.ok("switch", "-q", "main")

    def test_packing_passes_and_a_deletion_of_main_never_does(self):
        self.refused((True, False))
        for n, call in enumerate(PACK):
            for at in (self.root, self.lane):
                self.ok("commit", "-q", "--allow-empty", "-m", f"{n} {at.name}")
                head = self.ok("rev-parse", "main")
                with self.subTest(call=call, at=at.name):
                    self.ok(*call, at=at)
                    self.assertEqual((self.ok("rev-parse", "main"), self.stored()), (head, (False, True)))
        self.refused((False, True))
        self.ok("commit", "-q", "--allow-empty", "-m", "past the packed one")
        self.refused((True, True))
        self.ok("pack-refs", "--all", "--no-prune")  # in both places, at the same commit
        self.refused((True, True))

    def test_what_git_shows_for_a_prune_passes_only_with_main_packed_and_no_lock(self):
        lock, asked = self.root / ".git" / "packed-refs.lock", self.tmp / "asked"

        def hook(head):
            asked.write_bytes(f"{head} {'0' * 40} refs/heads/main\n".encode())
            return self.git("hook", "run", f"--to-stdin={asked}", "reference-transaction", "--", "prepared").returncode

        head = self.ok("rev-parse", "main")
        self.assertEqual(hook(head), 1, "only in its own file")
        self.ok("pack-refs", "--all", "--no-prune")
        self.assertEqual(hook(head), 0, "in both places")
        self.assertEqual(hook("0" * 40), 1, "no old value")
        lock.write_bytes(b"")
        self.assertEqual(hook(head), 1, "somebody holds the lock: a deletion")
        lock.unlink()
        self.ok("commit", "-q", "--allow-empty", "-m", "b")
        self.assertEqual((hook(self.ok("rev-parse", "main")), hook(head)), (1, 1), "packed at an older commit")


if __name__ == "__main__":
    unittest.main()